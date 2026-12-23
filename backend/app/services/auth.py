"""Guard sign-in: PIN, then OTP or backup code, then a session (docs/decisions/0007).

Each function runs one transaction and returns either its result or a Refusal, so a failed
attempt still commits its counter and its audit row.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.db import resolve_tenant_code, tenant_session
from app.errors import Refusal
from app.models import BackupCode, User
from app.security import (
    AccessClaims,
    PendingClaims,
    backup_code_digest,
    decode_token,
    digests_match,
    hash_pin,
    new_pending_token,
    utcnow,
    verify_pin,
)
from app.services.audit import append_event
from app.services.devices import device_is_revoked, register_device
from app.services.guards import (
    ACCOUNT_LOCKED,
    DEVICE_REVOKED,
    INVALID_CREDENTIALS,
    SESSION_ENDED,
    audit,
    clear_failures,
    count_failure,
    is_locked,
    lock_guard,
    tenant_is_active,
)
from app.services.otp import OtpMessage, check_otp, issue_otp
from app.services.sessions import (
    TokenPair,
    access_token_for,
    family_end,
    revoke_family,
    revoke_user_sessions,
    start_session,
)
from app.services.shifts import audit_shift_ended, close_open_shift

PENDING_EXPIRED = Refusal(401, "pending_token_expired")
OTP_RATE_LIMITED = Refusal(429, "otp_rate_limited")
BACKUP_CODE_INVALID = Refusal(401, "backup_code_invalid")
PIN_UNCHANGED = Refusal(400, "pin_unchanged")

OTP_REFUSALS = {
    "wrong_code": Refusal(401, "otp_invalid"),
    "expired": Refusal(401, "otp_expired"),
    "too_many_attempts": Refusal(401, "otp_too_many_attempts"),
}


@dataclass(frozen=True)
class PendingLogin:
    pending_token: str = field(repr=False)
    # None when a send limit is reached; the guard can still use a backup code.
    message: OtpMessage | None


def _audit_otp_sent(session: Session, user: User, message: OtpMessage) -> None:
    # Written with the challenge, before the SMS goes out: it means issued, not delivered.
    audit(session, user, "otp.sent", entity=("otp_challenge", message.challenge_id))


def _fail_attempt(
    session: Session, user: User, action: str, now: datetime, refusal: Refusal, **payload: Any
) -> Refusal:
    """Count a wrong PIN or backup code, audit it, and lock the account at the limit."""
    locked = count_failure(user, now)
    audit(session, user, action, attempt=user.failed_attempts, **payload)
    if locked:
        audit(session, user, "auth.lockout")
        return ACCOUNT_LOCKED
    return refusal


def login(
    engine: Engine, *, tenant_code: str, user_code: str, pin: str, device_uid: uuid.UUID
) -> PendingLogin | Refusal:
    """Step 1: check the PIN and issue an OTP."""
    tenant_id = resolve_tenant_code(tenant_code, engine=engine)
    if tenant_id is None:
        # No tenant, so there is no audit chain to write to.
        verify_pin(None, pin)
        return INVALID_CREDENTIALS

    now = utcnow()
    with tenant_session(tenant_id, engine=engine) as session:
        user = lock_guard(session, user_code=user_code)
        if user is None:
            verify_pin(None, pin)
            append_event(
                session,
                tenant_id=tenant_id,
                actor_type="guard",
                actor_id=None,
                action="auth.login_failed",
                entity_type="user",
                entity_id=None,
                payload={"reason_code": "unknown_user"},
            )
            return INVALID_CREDENTIALS
        if user.status != "active":
            verify_pin(None, pin)
            audit(session, user, "auth.login_failed", reason_code="user_disabled")
            return INVALID_CREDENTIALS
        if is_locked(user, now):
            audit(session, user, "auth.login_failed", reason_code="account_locked")
            return ACCOUNT_LOCKED
        if not verify_pin(user.pin_hash, pin):
            return _fail_attempt(
                session,
                user,
                "auth.login_failed",
                now,
                INVALID_CREDENTIALS,
                reason_code="wrong_pin",
            )
        # Checked after the PIN, so only the guard learns that the device is revoked.
        if device_is_revoked(session, device_uid):
            audit(session, user, "auth.login_failed", reason_code="device_revoked")
            return DEVICE_REVOKED

        claims = PendingClaims(tenant_id=tenant_id, user_id=user.id, device_uid=device_uid)
        message = issue_otp(session, user, device_uid, now)
        if message is not None:
            _audit_otp_sent(session, user, message)
        return PendingLogin(pending_token=new_pending_token(claims), message=message)


def _lock_pending_guard(session: Session, claims: PendingClaims, now: datetime) -> User | Refusal:
    """The guard behind a pending token, if sign-in may still go on."""
    user = lock_guard(session, user_id=claims.user_id)
    if user is None or not tenant_is_active(session, claims.tenant_id):
        return INVALID_CREDENTIALS
    if user.status != "active":
        reason, refusal = "user_disabled", INVALID_CREDENTIALS
    elif is_locked(user, now):
        reason, refusal = "account_locked", ACCOUNT_LOCKED
    elif device_is_revoked(session, claims.device_uid):
        reason, refusal = "device_revoked", DEVICE_REVOKED
    else:
        return user
    audit(session, user, "auth.login_failed", reason_code=reason)
    return refusal


def resend_otp(engine: Engine, pending_token: str) -> OtpMessage | Refusal:
    claims = decode_token(PendingClaims, pending_token)
    if claims is None:
        return PENDING_EXPIRED
    now = utcnow()
    with tenant_session(claims.tenant_id, engine=engine) as session:
        user = _lock_pending_guard(session, claims, now)
        if isinstance(user, Refusal):
            return user
        message = issue_otp(session, user, claims.device_uid, now)
        if message is None:
            return OTP_RATE_LIMITED
        _audit_otp_sent(session, user, message)
        return message


def _use_backup_code(session: Session, user: User, code: str, now: datetime) -> bool:
    row = session.scalars(
        select(BackupCode).where(
            BackupCode.user_id == user.id,
            BackupCode.used_at.is_(None),
            BackupCode.revoked_at.is_(None),
            BackupCode.expires_at > now,
        )
    ).one_or_none()
    digest = backup_code_digest(user.tenant_id, user.id, code)
    if row is None or not digests_match(row.code_hash, digest):
        return False
    row.used_at = now
    return True


def verify_login(
    engine: Engine, pending_token: str, *, otp: str | None = None, backup_code: str | None = None
) -> TokenPair | Refusal:
    """Step 2: check the OTP or the backup code, then open the session."""
    claims = decode_token(PendingClaims, pending_token)
    if claims is None:
        return PENDING_EXPIRED
    now = utcnow()
    with tenant_session(claims.tenant_id, engine=engine) as session:
        user = _lock_pending_guard(session, claims, now)
        if isinstance(user, Refusal):
            return user

        if backup_code is not None:
            method = "backup_code"
            if not _use_backup_code(session, user, backup_code, now):
                return _fail_attempt(
                    session, user, "otp.failed", now, BACKUP_CODE_INVALID, method=method
                )
        else:
            method = "sms"
            failure = check_otp(session, user, claims.device_uid, otp or "", now)
            if failure is not None:
                audit(
                    session,
                    user,
                    "otp.failed",
                    entity=("otp_challenge", failure.challenge_id)
                    if failure.challenge_id
                    else None,
                    method=method,
                    reason_code=failure.reason,
                    attempt=failure.attempt,
                )
                return OTP_REFUSALS[failure.reason]

        device = register_device(session, user, claims.device_uid, now)
        if device is None:
            # Revoked since the check above; the code just used stays used.
            audit(session, user, "auth.login_failed", reason_code="device_revoked")
            return DEVICE_REVOKED
        clear_failures(user)
        # One session per guard, to match one open shift per guard.
        revoke_user_sessions(session, user.id, now)
        old_shift = close_open_shift(session, user, "expired", now)
        pair = start_session(session, user, device, now)

        audit(session, user, "otp.verified", method=method)
        if old_shift is not None:
            audit_shift_ended(session, user, old_shift)
        audit(session, user, "auth.login", method=method, device_id=device.id)
        return pair


def logout(engine: Engine, claims: AccessClaims) -> None:
    """End the session and the open shift. Safe to repeat."""
    now = utcnow()
    with tenant_session(claims.tenant_id, engine=engine) as session:
        user = lock_guard(session, user_id=claims.user_id)
        # A session that is already over must not close a shift opened by a newer one.
        if user is None or family_end(session, user.id, claims.family_id, now) is None:
            return
        assert claims.family_id is not None  # noqa: S101 - family_end found it
        revoke_family(session, claims.family_id, now)
        shift = close_open_shift(session, user, "logout", now)
        if shift is not None:
            audit_shift_ended(session, user, shift)
        audit(session, user, "auth.logout")


def change_pin(
    engine: Engine, claims: AccessClaims, *, current_pin: str, new_pin: str
) -> str | Refusal:
    """Replace the PIN and return an access token without the pin_change restriction."""
    now = utcnow()
    with tenant_session(claims.tenant_id, engine=engine) as session:
        user = lock_guard(session, user_id=claims.user_id)
        if user is None or user.status != "active":
            return SESSION_ENDED
        # This hands out a new access token, so unlike other calls it needs a live session.
        ends_at = family_end(session, user.id, claims.family_id, now)
        if ends_at is None or claims.family_id is None:
            return SESSION_ENDED
        if is_locked(user, now):
            return ACCOUNT_LOCKED
        if not verify_pin(user.pin_hash, current_pin):
            return _fail_attempt(
                session,
                user,
                "auth.login_failed",
                now,
                INVALID_CREDENTIALS,
                method="change_pin",
                reason_code="wrong_pin",
            )
        if new_pin == current_pin:
            return PIN_UNCHANGED
        user.pin_hash = hash_pin(new_pin)
        user.must_change_pin = False
        clear_failures(user)
        audit(session, user, "auth.pin_changed")
        return access_token_for(user, claims.family_id, ends_at)
