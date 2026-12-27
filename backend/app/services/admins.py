"""Admin accounts, for app.cli: temporary passwords, resets, disabling and the list.

All of it runs as the owner role. The app role cannot add credentials (docs/decisions/0013).
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import Engine, and_, func, select, update
from sqlalchemy.orm import Session

from app.db import tenant_session
from app.models import AdminCredential, AdminRecoveryCode, User
from app.security import hash_password, new_temporary_password, utcnow
from app.services.guards import SYSTEM, audit, clear_failures, is_locked
from app.services.sessions import revoke_user_sessions
from app.settings import get_settings


def lock_admin(
    session: Session, *, user_id: uuid.UUID | None = None, user_code: str | None = None
) -> tuple[User, AdminCredential | None] | None:
    """Load an admin with their credentials and hold both rows until the transaction ends.

    An admin made before admin sign-in existed has no credentials until a password reset.
    """
    query = select(User).where(User.role == "admin").with_for_update()
    query = query.where(User.id == user_id if user_code is None else User.user_code == user_code)
    user = session.scalars(query).one_or_none()
    if user is None:
        return None
    credential = session.scalars(
        select(AdminCredential).where(AdminCredential.user_id == user.id).with_for_update()
    ).one_or_none()
    return user, credential


def revoke_recovery_codes(session: Session, user_id: uuid.UUID, now: datetime) -> None:
    session.execute(
        update(AdminRecoveryCode)
        .where(
            AdminRecoveryCode.user_id == user_id,
            AdminRecoveryCode.used_at.is_(None),
            AdminRecoveryCode.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )


def recovery_codes_left(session: Session, user_id: uuid.UUID) -> int:
    query = select(func.count()).where(
        AdminRecoveryCode.user_id == user_id,
        AdminRecoveryCode.used_at.is_(None),
        AdminRecoveryCode.revoked_at.is_(None),
    )
    return session.scalar(query) or 0


def _set_temporary_password(credential: AdminCredential, now: datetime) -> str:
    password = new_temporary_password()
    credential.password_hash = hash_password(password)
    credential.must_change_password = True
    credential.password_set_at = now
    credential.temporary_password_expires_at = now + timedelta(
        hours=get_settings().temporary_password_hours
    )
    credential.code_failures = 0
    return password


def add_credential(session: Session, tenant_id: uuid.UUID, user_id: uuid.UUID) -> str:
    """Give a new admin a temporary password and return it, to be shown once."""
    credential = AdminCredential(id=uuid.uuid4(), tenant_id=tenant_id, user_id=user_id)
    password = _set_temporary_password(credential, utcnow())
    session.add(credential)
    session.flush()
    return password


def reset_password(
    engine: Engine, tenant_id: uuid.UUID, user_code: str, *, reset_totp: bool = False
) -> str | None:
    """Give a new temporary password, clear every lock and end the session. None if unknown.

    reset_totp also removes the authenticator and the recovery codes. It never happens without a
    new password: whoever knows the old one could otherwise register their own phone.
    """
    now = utcnow()
    with tenant_session(tenant_id, engine=engine) as session:
        found = lock_admin(session, user_code=user_code)
        if found is None:
            return None
        user, credential = found
        if credential is None:
            password = add_credential(session, tenant_id, user.id)
        else:
            password = _set_temporary_password(credential, now)
            if reset_totp:
                credential.totp_setup_id = None
                credential.totp_enabled_at = None
                credential.totp_last_step = None
        if reset_totp:
            revoke_recovery_codes(session, user.id, now)
        clear_failures(user)
        revoke_user_sessions(session, user.id, now)
        if reset_totp:
            audit(session, user, "auth.totp_reset", actor=SYSTEM)
        audit(session, user, "auth.password_reset", actor=SYSTEM)
        return password


def set_active(engine: Engine, tenant_id: uuid.UUID, user_code: str, active: bool) -> bool | None:
    """Disable or enable an admin. True if that changed anything, None if there is no such admin."""
    with tenant_session(tenant_id, engine=engine) as session:
        found = lock_admin(session, user_code=user_code)
        if found is None:
            return None
        user = found[0]
        status = "active" if active else "disabled"
        if user.status == status:
            return False
        user.status = status
        if not active:
            revoke_user_sessions(session, user.id, utcnow())
        audit(session, user, "user.enabled" if active else "user.disabled", actor=SYSTEM)
        return True


@dataclass(frozen=True)
class AdminInfo:
    id: uuid.UUID
    user_code: str
    name: str
    active: bool
    password: str
    authenticator: bool
    recovery_codes_left: int
    locked_until: datetime | None
    blocked: bool


def _password_state(credential: AdminCredential | None, now: datetime) -> str:
    if credential is None:
        return "no password"
    if credential.temporary_password_expires_at is None:
        return "password set"
    expired = credential.temporary_password_expires_at <= now
    return "temporary password expired" if expired else "temporary password"


def list_admins(engine: Engine, tenant_id: uuid.UUID) -> list[AdminInfo]:
    now = utcnow()
    limit = get_settings().admin_max_code_failures
    query = (
        select(User, AdminCredential)
        .outerjoin(
            AdminCredential,
            and_(
                AdminCredential.tenant_id == User.tenant_id,
                AdminCredential.user_id == User.id,
            ),
        )
        .where(User.role == "admin")
        .order_by(User.user_code)
    )
    with tenant_session(tenant_id, engine=engine) as session:
        return [
            AdminInfo(
                id=user.id,
                user_code=user.user_code,
                name=user.name,
                active=user.status == "active",
                password=_password_state(credential, now),
                authenticator=credential is not None and credential.totp_enabled_at is not None,
                recovery_codes_left=recovery_codes_left(session, user.id),
                locked_until=user.locked_until if is_locked(user, now) else None,
                blocked=credential is not None and credential.code_failures >= limit,
            )
            for user, credential in session.execute(query).tuples().all()
        ]
