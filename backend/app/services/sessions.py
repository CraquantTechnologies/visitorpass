"""Sessions: refresh tokens that rotate on every use (docs/decisions/0007 and 0013).

One row per refresh token, stored as a hash. All tokens from one sign-in share a family_id
and one fixed end time. Presenting a token that is no longer current revokes the family.
A guard's session is tied to a device. An admin's is not, but it also ends when it is not used.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from app.db import tenant_session
from app.errors import Refusal
from app.models import AuthSession, GuardDevice, User
from app.security import (
    AccessClaims,
    RefreshClaims,
    Scope,
    decode_token,
    encode_token,
    new_access_token,
    token_hash,
    utcnow,
)
from app.services.devices import register_device
from app.services.guards import (
    DEVICE_REVOKED,
    SESSION_ENDED,
    audit,
    lock_guard,
    tenant_is_active,
)
from app.settings import get_settings


@dataclass(frozen=True)
class TokenPair:
    access_token: str = field(repr=False)
    refresh_token: str = field(repr=False)
    session_ends_at: datetime
    must_change_pin: bool


def access_token_for(user: User, family_id: uuid.UUID, session_ends: datetime) -> str:
    scope: Scope = "pin_change" if user.must_change_pin else "full"
    claims = AccessClaims(
        tenant_id=user.tenant_id,
        user_id=user.id,
        role="admin" if user.role == "admin" else "guard",
        scope=scope,
        family_id=family_id,
    )
    return new_access_token(claims, session_ends=session_ends)


def _add_token(
    session: Session,
    user: User,
    device_id: uuid.UUID | None,
    family_id: uuid.UUID,
    ends_at: datetime,
    now: datetime,
) -> tuple[AuthSession, TokenPair]:
    claims = RefreshClaims(tenant_id=user.tenant_id, user_id=user.id, jti=uuid.uuid4())
    refresh_token = encode_token(claims, ends_at)
    row = AuthSession(
        id=uuid.uuid4(),
        tenant_id=user.tenant_id,
        family_id=family_id,
        user_id=user.id,
        device_id=device_id,
        token_hash=token_hash(refresh_token),
        expires_at=ends_at,
        last_used_at=now if device_id is None else None,
    )
    session.add(row)
    session.flush()
    return row, TokenPair(
        access_token=access_token_for(user, family_id, ends_at),
        refresh_token=refresh_token,
        session_ends_at=ends_at,
        must_change_pin=user.must_change_pin,
    )


def start_session(session: Session, user: User, device: GuardDevice, now: datetime) -> TokenPair:
    ends_at = now + timedelta(hours=get_settings().session_hours)
    return _add_token(session, user, device.id, uuid.uuid4(), ends_at, now)[1]


def start_admin_session(session: Session, user: User, now: datetime) -> TokenPair:
    ends_at = now + timedelta(hours=get_settings().admin_session_hours)
    return _add_token(session, user, None, uuid.uuid4(), ends_at, now)[1]


def revoke_user_sessions(session: Session, user_id: uuid.UUID, now: datetime) -> None:
    session.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )


def revoke_family(session: Session, family_id: uuid.UUID, now: datetime) -> None:
    session.execute(
        update(AuthSession)
        .where(AuthSession.family_id == family_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )


def family_end(
    session: Session, user_id: uuid.UUID, family_id: uuid.UUID | None, now: datetime
) -> datetime | None:
    """When the user's session ends, or None if it is revoked or already over."""
    return session.scalar(
        select(AuthSession.expires_at)
        .where(
            AuthSession.family_id == family_id,
            AuthSession.user_id == user_id,
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > now,
        )
        .limit(1)
    )


def session_device(
    session: Session, user_id: uuid.UUID, family_id: uuid.UUID | None, now: datetime
) -> uuid.UUID | None:
    """The device ID a guard signed in on, or None if that session is over."""
    return session.scalar(
        select(GuardDevice.device_uid)
        .join(AuthSession, AuthSession.device_id == GuardDevice.id)
        .where(
            AuthSession.family_id == family_id,
            AuthSession.user_id == user_id,
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > now,
        )
        .limit(1)
    )


def _successor_in_grace(session: Session, row: AuthSession, now: datetime) -> AuthSession | None:
    """The unused token that replaced this one moments ago, if this looks like a retry.

    On a weak connection the reply to a refresh can be lost, and the app sends the old token
    again. The window runs from the first rotation, so repeated retries do not extend it.
    """
    if row.revoked_at is not None or row.rotated_at is None:
        return None
    if now - row.rotated_at > timedelta(seconds=get_settings().refresh_grace_seconds):
        return None
    successor = session.scalars(select(AuthSession).where(AuthSession.id == row.replaced_by)).one()
    if successor.rotated_at is not None or successor.revoked_at is not None:
        return None
    return successor


def refresh_session(engine: Engine, refresh_token: str) -> TokenPair | Refusal:
    claims = decode_token(RefreshClaims, refresh_token)
    if claims is None:
        return SESSION_ENDED
    now = utcnow()
    with tenant_session(claims.tenant_id, engine=engine) as session:
        user = lock_guard(session, user_id=claims.user_id)
        row = session.scalars(
            select(AuthSession).where(AuthSession.token_hash == token_hash(refresh_token))
        ).one_or_none()
        if user is None or row is None or row.user_id != user.id:
            return SESSION_ENDED
        if family_end(session, user.id, row.family_id, now) is None:
            return SESSION_ENDED
        if not tenant_is_active(session, user.tenant_id):
            return SESSION_ENDED
        if user.status != "active":
            revoke_family(session, row.family_id, now)
            audit(session, user, "auth.logout", reason_code="user_disabled")
            return SESSION_ENDED

        device_uid = session.scalars(
            select(GuardDevice.device_uid).where(GuardDevice.id == row.device_id)
        ).one()
        device = register_device(session, user, device_uid, now)
        if device is None:
            revoke_family(session, row.family_id, now)
            return DEVICE_REVOKED

        return rotate(session, user, row, now)


def rotate(session: Session, user: User, row: AuthSession, now: datetime) -> TokenPair | Refusal:
    """Replace this refresh token, or end the session if it is no longer the current one."""
    # A token that was rotated, or replaced by a retry, is no longer the current one.
    if row.rotated_at is not None or row.revoked_at is not None:
        successor = _successor_in_grace(session, row, now)
        if successor is None:
            revoke_family(session, row.family_id, now)
            payload: dict[str, Any] = {"reason_code": "refresh_reuse"}
            if row.device_id is not None:
                payload["device_id"] = row.device_id
            audit(session, user, "auth.logout", **payload)
            return SESSION_ENDED
        successor.revoked_at = now

    new_row, pair = _add_token(session, user, row.device_id, row.family_id, row.expires_at, now)
    row.rotated_at = row.rotated_at or now
    row.replaced_by = new_row.id
    return pair
