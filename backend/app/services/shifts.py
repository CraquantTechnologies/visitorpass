"""Guard shifts: one open shift per guard, at a gate of the guard's own site."""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Engine, Select, select
from sqlalchemy.orm import Session

from app.db import tenant_session
from app.errors import Refusal
from app.models import Gate, Shift, Site, User
from app.security import AccessClaims, utcnow
from app.services.guards import (
    SESSION_ENDED,
    Actor,
    audit,
    lock_signed_in_guard,
    signed_in_guard,
)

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


@dataclass(frozen=True)
class GateInfo:
    id: uuid.UUID
    name: str


@dataclass(frozen=True)
class OpenShift:
    id: uuid.UUID
    gate_id: uuid.UUID
    gate_name: str
    started_at: datetime


@dataclass(frozen=True)
class GuardStatus:
    name: str
    shift: OpenShift | None


def _info(shift: Shift) -> ShiftInfo:
    return ShiftInfo(
        id=shift.id,
        gate_id=shift.gate_id,
        started_at=shift.started_at,
        ended_at=shift.ended_at,
        ended_how=shift.ended_how,
    )


def _usable_gates(user: User) -> Select[Gate]:
    """The gates this guard may work at: active, and at the guard's own active site."""
    return (
        select(Gate)
        .join(Site, Site.id == Gate.site_id)
        .where(Gate.site_id == user.site_id, Gate.status == "active", Site.status == "active")
    )


def open_shift(session: Session, user: User) -> Shift | None:
    return session.scalars(
        select(Shift).where(Shift.user_id == user.id, Shift.ended_at.is_(None))
    ).one_or_none()


def close_open_shift(session: Session, user: User, how: str, now: datetime) -> Shift | None:
    """Close the guard's open shift, if any. The caller audits it with audit_shift_ended."""
    shift = open_shift(session, user)
    if shift is not None:
        shift.ended_at = now
        shift.ended_how = how
    return shift


def audit_shift_ended(
    session: Session, user: User, shift: Shift, *, actor: Actor | None = None
) -> None:
    """actor is the admin who ended it. Without one it was the guard."""
    audit(
        session,
        user,
        "shift.ended",
        actor=actor,
        entity=("shift", shift.id),
        gate_id=shift.gate_id,
        ended_how=shift.ended_how,
    )


def list_gates(engine: Engine, claims: AccessClaims) -> list[GateInfo] | Refusal:
    """The gates start_shift would accept from this guard, by name."""
    with tenant_session(claims.tenant_id, engine=engine) as session:
        user = signed_in_guard(session, claims)
        if user is None:
            return SESSION_ENDED
        gates = session.scalars(_usable_gates(user).order_by(Gate.name, Gate.id))
        return [GateInfo(id=gate.id, name=gate.name) for gate in gates]


def guard_status(engine: Engine, claims: AccessClaims) -> GuardStatus | Refusal:
    """The guard's name and open shift, so an app that was restarted can pick up again."""
    with tenant_session(claims.tenant_id, engine=engine) as session:
        user = signed_in_guard(session, claims)
        if user is None:
            return SESSION_ENDED
        shift = open_shift(session, user)
        if shift is None:
            return GuardStatus(name=user.name, shift=None)
        # The gate may have been disabled since; the shift is still open there.
        gate_name = session.scalars(select(Gate.name).where(Gate.id == shift.gate_id)).one()
        return GuardStatus(
            name=user.name,
            shift=OpenShift(
                id=shift.id,
                gate_id=shift.gate_id,
                gate_name=gate_name,
                started_at=shift.started_at,
            ),
        )


def start_shift(engine: Engine, claims: AccessClaims, gate_id: uuid.UUID) -> ShiftInfo | Refusal:
    """Start a shift. Repeating it for the same gate returns the shift already open."""
    now = utcnow()
    with tenant_session(claims.tenant_id, engine=engine) as session:
        user = lock_signed_in_guard(session, claims)
        if user is None:
            return SESSION_ENDED
        gate = session.scalars(_usable_gates(user).where(Gate.id == gate_id)).one_or_none()
        if gate is None:
            return GATE_NOT_FOUND
        current = open_shift(session, user)
        if current is not None:
            return _info(current) if current.gate_id == gate.id else SHIFT_ALREADY_OPEN
        shift = Shift(
            id=uuid.uuid4(),
            tenant_id=user.tenant_id,
            user_id=user.id,
            gate_id=gate.id,
            started_at=now,
        )
        session.add(shift)
        audit(session, user, "shift.started", entity=("shift", shift.id), gate_id=gate.id)
        return _info(shift)


def end_shift(engine: Engine, claims: AccessClaims) -> ShiftInfo | Refusal:
    now = utcnow()
    with tenant_session(claims.tenant_id, engine=engine) as session:
        user = lock_signed_in_guard(session, claims)
        if user is None:
            return SESSION_ENDED
        shift = close_open_shift(session, user, "guard", now)
        if shift is None:
            return NO_OPEN_SHIFT
        audit_shift_ended(session, user, shift)
        return _info(shift)
