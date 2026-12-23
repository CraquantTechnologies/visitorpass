"""Guard devices. Revoking one blocks its device ID for every guard of the tenant."""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Engine, select, tuple_, update
from sqlalchemy.orm import Session

from app.db import tenant_session
from app.errors import Refusal
from app.models import AuthSession, GuardDevice, User
from app.security import utcnow
from app.services.guards import Actor, audit

DEVICE_NOT_FOUND = Refusal(404, "device_not_found")


def device_is_revoked(session: Session, device_uid: uuid.UUID) -> bool:
    query = select(GuardDevice.id).where(
        GuardDevice.device_uid == device_uid, GuardDevice.revoked_at.is_not(None)
    )
    return session.execute(query.limit(1)).first() is not None


def lock_device(session: Session, device_uid: uuid.UUID) -> list[GuardDevice]:
    """Hold every guard's row for this device, so a revoke cannot slip in between."""
    query = (
        select(GuardDevice)
        .where(GuardDevice.device_uid == device_uid)
        .order_by(GuardDevice.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return list(session.scalars(query))


def register_device(
    session: Session, user: User, device_uid: uuid.UUID, now: datetime
) -> GuardDevice | None:
    """Return the guard's row for this device, adding it if new. None if it is revoked."""
    rows = lock_device(session, device_uid)
    if any(row.revoked_at for row in rows):
        return None
    device = next((row for row in rows if row.user_id == user.id), None)
    if device is None:
        device = GuardDevice(
            tenant_id=user.tenant_id, user_id=user.id, device_uid=device_uid, last_seen_at=now
        )
        session.add(device)
    device.last_seen_at = now
    session.flush()
    return device


@dataclass(frozen=True)
class DeviceInfo:
    id: uuid.UUID
    device_uid: uuid.UUID
    user_id: uuid.UUID
    user_code: str
    user_name: str
    created_at: datetime
    last_seen_at: datetime
    revoked_at: datetime | None


def list_devices(
    engine: Engine, tenant_id: uuid.UUID, *, limit: int, cursor: uuid.UUID | None
) -> tuple[list[DeviceInfo], uuid.UUID | None]:
    """Newest first. The cursor is the last device ID of the previous page."""
    position = tuple_(GuardDevice.created_at, GuardDevice.id)
    query = (
        select(GuardDevice, User.user_code, User.name)
        .join(User, User.id == GuardDevice.user_id)
        .order_by(GuardDevice.created_at.desc(), GuardDevice.id.desc())
        .limit(limit + 1)
    )
    with tenant_session(tenant_id, engine=engine) as session:
        if cursor is not None:
            created_at = session.scalar(
                select(GuardDevice.created_at).where(GuardDevice.id == cursor)
            )
            if created_at is None:
                return [], None
            query = query.where(position < (created_at, cursor))
        items = [
            DeviceInfo(
                id=device.id,
                device_uid=device.device_uid,
                user_id=device.user_id,
                user_code=user_code,
                user_name=name,
                created_at=device.created_at,
                last_seen_at=device.last_seen_at,
                revoked_at=device.revoked_at,
            )
            for device, user_code, name in session.execute(query)
        ]
    has_more = len(items) > limit
    items = items[:limit]
    return items, items[-1].id if has_more else None


def revoke_device(
    engine: Engine, tenant_id: uuid.UUID, device_id: uuid.UUID, actor: Actor
) -> Refusal | None:
    """Block the device for the whole tenant and end every session on it. Safe to repeat."""
    now = utcnow()
    with tenant_session(tenant_id, engine=engine) as session:
        device_uid = session.scalar(
            select(GuardDevice.device_uid).where(GuardDevice.id == device_id)
        )
        if device_uid is None:
            return DEVICE_NOT_FOUND
        rows = lock_device(session, device_uid)
        live = [row for row in rows if row.revoked_at is None]
        if not live:
            return None
        for row in live:
            row.revoked_at = now
            row.revoked_by = actor.id
        session.execute(
            update(AuthSession)
            .where(
                AuthSession.device_id.in_([row.id for row in rows]),
                AuthSession.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        owner_id = next(row.user_id for row in rows if row.id == device_id)
        user = session.scalars(select(User).where(User.id == owner_id)).one()
        audit(
            session,
            user,
            "device.revoked",
            actor=actor,
            entity=("guard_device", device_id),
            user_id=user.id,
            device_id=device_id,
        )
    return None
