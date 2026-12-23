"""Guard shifts: one open shift per guard, at a gate of the guard's own site."""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.db import tenant_session
from app.errors import Refusal
from app.models import Gate, Shift, Site, User
from app.security import utcnow
from app.services.guards import SESSION_ENDED, audit, lock_guard

GATE_NOT_FOUND = Refusal(404, "gate_not_found")
SHIFT_ALREADY_OPEN = Refusal(409, "shift_already_open")
NO_OPEN_SHIFT = Refusal(409, "no_open_shift")


@dataclass(frozen=True)
class ShiftInfo:
    id: uuid.UUID
    gate_id: uuid.UUID
    started_at: datetime
    ended_at: datetime | None
    ended_how: str | None


def _info(shift: Shift) -> ShiftInfo:
    return ShiftInfo(
        id=shift.id,
        gate_id=shift.gate_id,
        started_at=shift.started_at,
        ended_at=shift.ended_at,
        ended_how=shift.ended_how,
    )


def _open_shift(session: Session, user: User) -> Shift | None:
    return session.scalars(
        select(Shift).where(Shift.user_id == user.id, Shift.ended_at.is_(None))
    ).one_or_none()


def close_open_shift(session: Session, user: User, how: str, now: datetime) -> Shift | None:
    """Close the guard's open shift, if any. The caller audits it with audit_shift_ended."""
    shift = _open_shift(session, user)
    if shift is not None:
        shift.ended_at = now
        shift.ended_how = how
    return shift


def audit_shift_ended(session: Session, user: User, shift: Shift) -> None:
    audit(
        session,
        user,
        "shift.ended",
        entity=("shift", shift.id),
        gate_id=shift.gate_id,
        ended_how=shift.ended_how,
    )


def start_shift(
    engine: Engine, tenant_id: uuid.UUID, user_id: uuid.UUID, gate_id: uuid.UUID
) -> ShiftInfo | Refusal:
    """Start a shift. Repeating it for the same gate returns the shift already open."""
    now = utcnow()
    with tenant_session(tenant_id, engine=engine) as session:
        user = lock_guard(session, user_id=user_id)
        if user is None:
            return SESSION_ENDED
        gate = session.scalars(
            select(Gate)
            .join(Site, Site.id == Gate.site_id)
            .where(
                Gate.id == gate_id,
                Gate.site_id == user.site_id,
                Gate.status == "active",
                Site.status == "active",
            )
        ).one_or_none()
        if gate is None:
            return GATE_NOT_FOUND
        current = _open_shift(session, user)
        if current is not None:
            return _info(current) if current.gate_id == gate.id else SHIFT_ALREADY_OPEN
        shift = Shift(
            id=uuid.uuid4(), tenant_id=tenant_id, user_id=user.id, gate_id=gate.id, started_at=now
        )
        session.add(shift)
        audit(session, user, "shift.started", entity=("shift", shift.id), gate_id=gate.id)
        return _info(shift)


def end_shift(engine: Engine, tenant_id: uuid.UUID, user_id: uuid.UUID) -> ShiftInfo | Refusal:
    now = utcnow()
    with tenant_session(tenant_id, engine=engine) as session:
        user = lock_guard(session, user_id=user_id)
        if user is None:
            return SESSION_ENDED
        shift = close_open_shift(session, user, "guard", now)
        if shift is None:
            return NO_OPEN_SHIFT
        audit_shift_ended(session, user, shift)
        return _info(shift)
