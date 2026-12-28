"""Admin sign-in: password, then an authenticator code or a recovery code (docs/decisions/0013).

As in app.services.auth, each function runs one transaction and returns either its result or a
Refusal, so a failed attempt still commits its counters and its audit row.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal

from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from app.db import resolve_tenant_code, tenant_session
from app.errors import Refusal
from app.models import AdminCredential, AdminRecoveryCode, AuthSession, Tenant, User
from app.passwords import password_problem
from app.security import (
    AccessClaims,
    AdminPendingClaims,
    RefreshClaims,
    decode_token,
    hash_password,
    new_admin_pending_token,
    new_recovery_code,
    recovery_code_digest,
    token_hash,
    totp_secret,
    utcnow,
    verify_password,
)
from app.services.admins import lock_admin, recovery_codes_left, revoke_recovery_codes
from app.services.audit import append_event
from app.services.auth import PENDING_EXPIRED
from app.services.guards import (
    ACCOUNT_LOCKED,
    INVALID_CREDENTIALS,
    SESSION_ENDED,
    audit,
    clear_failures,
    count_failure,
    family_end,
    is_locked,
    tenant_is_active,
)
from app.services.sessions import (
    TokenPair,
    revoke_family,
    revoke_user_sessions,
    rotate,
    start_admin_session,
)
from app.settings import get_settings
from app.totp import matching_step, otpauth_uri, secret_text

TEMPORARY_PASSWORD_EXPIRED = Refusal(401, "temporary_password_expired")
PASSWORD_UNCHANGED = Refusal(400, "password_unchanged")
TOTP_INVALID = Refusal(401, "totp_invalid")
RECOVERY_CODE_INVALID = Refusal(401, "recovery_code_invalid")
# Too many wrong codes: only the operator can open the account again.
ACCOUNT_BLOCKED = Refusal(401, "account_blocked")
WRONG_STEP = Refusal(409, "wrong_step")

RECOVERY_CODES = 10
# How stale last_used_at may get, to save a write on every request.
_TOUCH_SECONDS = 60

NextStep = Literal["set_password", "set_up_totp", "code"]


@dataclass(frozen=True)
class Pending:
    pending_token: str = field(repr=False)
    next: NextStep


@dataclass(frozen=True)
class TotpSetup:
    pending_token: str = field(repr=False)
    secret: str = field(repr=False)
    otpauth_uri: str = field(repr=False)


@dataclass(frozen=True)
class RecoveryCodes:
    pending_token: str = field(repr=False)
    recovery_codes: list[str] = field(repr=False)


@dataclass(frozen=True)
class AdminStatus:
    name: str
    user_code: str
    tenant_name: str
    session_ends_at: datetime
    recovery_codes_left: int


def _tenant(session: Session, user: User) -> Tenant:
    return session.scalars(select(Tenant).where(Tenant.id == user.tenant_id)).one()


def _next_step(credential: AdminCredential) -> NextStep:
    if credential.must_change_password:
        return "set_password"
    return "set_up_totp" if credential.totp_enabled_at is None else "code"


def _pending_token(
    user: User,
    credential: AdminCredential,
    setup_id: uuid.UUID | None = None,
    *,
    checked: bool = False,
) -> str:
    return new_admin_pending_token(
        AdminPendingClaims(
            tenant_id=user.tenant_id,
            user_id=user.id,
            password_set_at=credential.password_set_at,
            setup_id=setup_id,
            setup_checked=checked,
        )
    )


def _is_blocked(credential: AdminCredential) -> bool:
    return credential.code_failures >= get_settings().admin_max_code_failures


def _temporary_password_expired(credential: AdminCredential, now: datetime) -> bool:
    expires_at = credential.temporary_password_expires_at
    return expires_at is not None and expires_at <= now


def login(engine: Engine, *, tenant_code: str, user_code: str, password: str) -> Pending | Refusal:
    """Step 1: check the password.

    Every path checks exactly one hash, and every failure without the right password gives the
    same reply. So neither the reply nor its time tells whether a login exists or is locked.
    """
    tenant_id = resolve_tenant_code(tenant_code, engine=engine)
    if tenant_id is None:
        # No tenant, so there is no audit chain to write to.
        verify_password(None, password)
        return INVALID_CREDENTIALS

    now = utcnow()
    with tenant_session(tenant_id, engine=engine) as session:
        found = lock_admin(session, user_code=user_code)
        if found is None:
            verify_password(None, password)
            append_event(
                session,
                tenant_id=tenant_id,
                actor_type="admin",
                actor_id=None,
                action="auth.login_failed",
                entity_type="user",
                entity_id=None,
                payload={"reason_code": "unknown_user"},
            )
            return INVALID_CREDENTIALS

        user, credential = found
        reason = None
        if user.status != "active":
            reason = "user_disabled"
        elif is_locked(user, now):
            # Even the right password gets no answer, or a lock would not stop the guessing.
            reason = "account_locked"
        elif credential is None:
            reason = "no_password"
        if reason is not None or credential is None:
            verify_password(None, password)
            audit(session, user, "auth.login_failed", reason_code=reason)
            return INVALID_CREDENTIALS
        if not verify_password(credential.password_hash, password):
            _count_failure(session, user, "wrong_password", now)
            return INVALID_CREDENTIALS

        # From here on the caller knows the password, so the reply may say what is wrong.
        if _is_blocked(credential):
            audit(session, user, "auth.login_failed", reason_code="account_blocked")
            return ACCOUNT_BLOCKED
        if _temporary_password_expired(credential, now):
            audit(session, user, "auth.login_failed", reason_code="temporary_password_expired")
            return TEMPORARY_PASSWORD_EXPIRED
        return Pending(_pending_token(user, credential), _next_step(credential))


def _count_failure(session: Session, user: User, reason: str, now: datetime) -> bool:
    """Count and audit one wrong password or code. True if it locked the account."""
    locked = count_failure(user, now)
    audit(session, user, "auth.login_failed", reason_code=reason, attempt=user.failed_attempts)
    if locked:
        audit(session, user, "auth.lockout")
    return locked


def _lock_pending(
    session: Session, claims: AdminPendingClaims, step: NextStep, now: datetime
) -> tuple[User, AdminCredential] | Refusal:
    """The admin behind a pending token, if this is the step they are at."""
    found = lock_admin(session, user_id=claims.user_id)
    if found is None or not tenant_is_active(session, claims.tenant_id):
        return PENDING_EXPIRED
    user, credential = found
    if user.status != "active" or credential is None:
        return PENDING_EXPIRED
    # The password was changed or reset since: this token belongs to the old one.
    if credential.password_set_at != claims.password_set_at:
        return PENDING_EXPIRED
    if _is_blocked(credential):
        return ACCOUNT_BLOCKED
    if is_locked(user, now):
        return ACCOUNT_LOCKED
    if _temporary_password_expired(credential, now):
        return TEMPORARY_PASSWORD_EXPIRED
    if _next_step(credential) != step:
        return WRONG_STEP
    return user, credential


def set_password(engine: Engine, pending_token: str, new_password: str) -> Pending | Refusal:
    """Replace a temporary password."""
    claims = decode_token(AdminPendingClaims, pending_token)
    if claims is None:
        return PENDING_EXPIRED
    now = utcnow()
    with tenant_session(claims.tenant_id, engine=engine) as session:
        found = _lock_pending(session, claims, "set_password", now)
        if isinstance(found, Refusal):
            return found
        user, credential = found
        tenant_code = _tenant(session, user).code
        problem = password_problem(new_password, tenant_code=tenant_code, user_code=user.user_code)
        if problem is not None:
            return Refusal(400, "password_too_weak", {"reason": problem})
        if verify_password(credential.password_hash, new_password):
            return PASSWORD_UNCHANGED
        credential.password_hash = hash_password(new_password)
        credential.must_change_password = False
        credential.password_set_at = now
        credential.temporary_password_expires_at = None
        audit(session, user, "auth.password_changed")
        return Pending(_pending_token(user, credential), _next_step(credential))


def start_totp(engine: Engine, pending_token: str) -> TotpSetup | Refusal:
    """Begin a new authenticator set-up. An earlier one that was not finished stops working.

    Refused once an authenticator is on: otherwise the password alone would be enough.
    """
    claims = decode_token(AdminPendingClaims, pending_token)
    if claims is None:
        return PENDING_EXPIRED
    with tenant_session(claims.tenant_id, engine=engine) as session:
        found = _lock_pending(session, claims, "set_up_totp", utcnow())
        if isinstance(found, Refusal):
            return found
        user, credential = found
        setup_id = uuid.uuid4()
        credential.totp_setup_id = setup_id
        credential.totp_last_step = None
        tenant_code = _tenant(session, user).code
        secret = totp_secret(user.tenant_id, user.id, setup_id)
        return TotpSetup(
            pending_token=_pending_token(user, credential, setup_id),
            secret=secret_text(secret),
            otpauth_uri=otpauth_uri(secret, tenant_code=tenant_code, user_code=user.user_code),
        )


def _use_totp(user: User, credential: AdminCredential, code: str, now: datetime) -> bool:
    assert credential.totp_setup_id is not None  # noqa: S101 - the callers checked the step
    secret = totp_secret(user.tenant_id, user.id, credential.totp_setup_id)
    step = matching_step(secret, code, now, credential.totp_last_step)
    if step is None:
        return False
    credential.totp_last_step = step
    return True


def confirm_totp(engine: Engine, pending_token: str, code: str) -> RecoveryCodes | Refusal:
    """Check the new authenticator's first code and give out the recovery codes.

    The authenticator is still off. If the reply is lost, the admin sets up again.
    """
    claims = decode_token(AdminPendingClaims, pending_token)
    if claims is None:
        return PENDING_EXPIRED
    now = utcnow()
    with tenant_session(claims.tenant_id, engine=engine) as session:
        found = _lock_pending(session, claims, "set_up_totp", now)
        if isinstance(found, Refusal):
            return found
        user, credential = found
        if claims.setup_id is None or claims.setup_id != credential.totp_setup_id:
            return WRONG_STEP
        if not _use_totp(user, credential, code, now):
            locked = _count_failure(session, user, "wrong_code", now)
            return ACCOUNT_LOCKED if locked else TOTP_INVALID

        revoke_recovery_codes(session, user.id, now)
        codes = [new_recovery_code() for _ in range(RECOVERY_CODES)]
        session.add_all(
            AdminRecoveryCode(
                id=uuid.uuid4(),
                tenant_id=user.tenant_id,
                user_id=user.id,
                code_hash=recovery_code_digest(user.tenant_id, user.id, recovery_code),
            )
            for recovery_code in codes
        )
        return RecoveryCodes(
            pending_token=_pending_token(user, credential, claims.setup_id, checked=True),
            recovery_codes=codes,
        )


def finish_totp(engine: Engine, pending_token: str) -> TokenPair | Refusal:
    """The admin has saved the recovery codes: turn the authenticator on and sign in."""
    claims = decode_token(AdminPendingClaims, pending_token)
    if claims is None:
        return PENDING_EXPIRED
    now = utcnow()
    with tenant_session(claims.tenant_id, engine=engine) as session:
        found = _lock_pending(session, claims, "set_up_totp", now)
        if isinstance(found, Refusal):
            return found
        user, credential = found
        if not claims.setup_checked or claims.setup_id != credential.totp_setup_id:
            return WRONG_STEP
        credential.totp_enabled_at = now
        pair = _open_session(session, user, credential, now)
        audit(session, user, "auth.totp_enrolled")
        audit(session, user, "auth.login", method="totp")
        return pair


def _open_session(
    session: Session, user: User, credential: AdminCredential, now: datetime
) -> TokenPair:
    clear_failures(user)
    credential.code_failures = 0
    # One session per admin, as for guards.
    revoke_user_sessions(session, user.id, now)
    return start_admin_session(session, user, now)


def _use_recovery_code(session: Session, user: User, code: str, now: datetime) -> bool:
    row = session.scalars(
        select(AdminRecoveryCode).where(
            AdminRecoveryCode.user_id == user.id,
            AdminRecoveryCode.code_hash == recovery_code_digest(user.tenant_id, user.id, code),
            AdminRecoveryCode.used_at.is_(None),
            AdminRecoveryCode.revoked_at.is_(None),
        )
    ).one_or_none()
    if row is None:
        return False
    row.used_at = now
    return True


def verify(
    engine: Engine, pending_token: str, *, code: str | None = None, recovery_code: str | None = None
) -> TokenPair | Refusal:
    """Step 2: check the authenticator's code or a recovery code, then open the session."""
    claims = decode_token(AdminPendingClaims, pending_token)
    if claims is None:
        return PENDING_EXPIRED
    now = utcnow()
    with tenant_session(claims.tenant_id, engine=engine) as session:
        found = _lock_pending(session, claims, "code", now)
        if isinstance(found, Refusal):
            return found
        user, credential = found
        if recovery_code is not None:
            method, reason, refusal = "recovery_code", "wrong_recovery_code", RECOVERY_CODE_INVALID
            accepted = _use_recovery_code(session, user, recovery_code, now)
        else:
            method, reason, refusal = "totp", "wrong_code", TOTP_INVALID
            accepted = _use_totp(user, credential, code or "", now)
        if not accepted:
            credential.code_failures += 1
            locked = _count_failure(session, user, reason, now)
            if _is_blocked(credential):
                audit(session, user, "auth.lockout", reason_code="account_blocked")
                return ACCOUNT_BLOCKED
            return ACCOUNT_LOCKED if locked else refusal

        pair = _open_session(session, user, credential, now)
        if recovery_code is not None:
            audit(session, user, "auth.recovery_code_used")
        audit(session, user, "auth.login", method=method)
        return pair


def _in_use(session: Session, family_id: uuid.UUID | None, now: datetime) -> AuthSession | None:
    """The current token row of a session that was used recently enough."""
    row = session.scalars(
        select(AuthSession).where(
            AuthSession.family_id == family_id,
            AuthSession.rotated_at.is_(None),
            AuthSession.revoked_at.is_(None),
        )
    ).one_or_none()
    idle = timedelta(minutes=get_settings().admin_idle_minutes)
    if row is None or row.last_used_at is None or now - row.last_used_at > idle:
        return None
    return row


def check_session(engine: Engine, claims: AccessClaims) -> Refusal | None:
    """Refuse an access token whose session is over, and note that the session is in use.

    Runs before every admin request, so signing out, a reset or a disabled account count at once.
    """
    now = utcnow()
    with tenant_session(claims.tenant_id, engine=engine) as session:
        if family_end(session, claims.user_id, claims.family_id, now) is None:
            return SESSION_ENDED
        row = _in_use(session, claims.family_id, now)
        status = session.scalar(select(User.status).where(User.id == claims.user_id))
        if row is None or status != "active" or not tenant_is_active(session, claims.tenant_id):
            return SESSION_ENDED
        assert row.last_used_at is not None  # noqa: S101 - _in_use checked it
        if now - row.last_used_at > timedelta(seconds=_TOUCH_SECONDS):
            session.execute(
                update(AuthSession).where(AuthSession.id == row.id).values(last_used_at=now)
            )
    return None


def refresh(engine: Engine, refresh_token: str) -> TokenPair | Refusal:
    claims = decode_token(RefreshClaims, refresh_token)
    if claims is None:
        return SESSION_ENDED
    now = utcnow()
    with tenant_session(claims.tenant_id, engine=engine) as session:
        found = lock_admin(session, user_id=claims.user_id)
        row = session.scalars(
            select(AuthSession).where(AuthSession.token_hash == token_hash(refresh_token))
        ).one_or_none()
        if found is None or row is None or row.user_id != found[0].id:
            return SESSION_ENDED
        user = found[0]
        if family_end(session, user.id, row.family_id, now) is None:
            return SESSION_ENDED
        if not tenant_is_active(session, user.tenant_id):
            return SESSION_ENDED
        if user.status != "active" or _in_use(session, row.family_id, now) is None:
            revoke_family(session, row.family_id, now)
            return SESSION_ENDED
        return rotate(session, user, row, now)


def logout(engine: Engine, claims: AccessClaims) -> None:
    now = utcnow()
    with tenant_session(claims.tenant_id, engine=engine) as session:
        found = lock_admin(session, user_id=claims.user_id)
        if found is None or family_end(session, claims.user_id, claims.family_id, now) is None:
            return
        assert claims.family_id is not None  # noqa: S101 - family_end found it
        revoke_family(session, claims.family_id, now)
        audit(session, found[0], "auth.logout")


def status(engine: Engine, claims: AccessClaims) -> AdminStatus | Refusal:
    with tenant_session(claims.tenant_id, engine=engine) as session:
        ends_at = family_end(session, claims.user_id, claims.family_id, utcnow())
        if ends_at is None:
            return SESSION_ENDED
        user = session.scalars(select(User).where(User.id == claims.user_id)).one()
        return AdminStatus(
            name=user.name,
            user_code=user.user_code,
            tenant_name=_tenant(session, user).name,
            session_ends_at=ends_at,
            recovery_codes_left=recovery_codes_left(session, user.id),
        )
