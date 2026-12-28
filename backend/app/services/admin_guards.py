"""The guards, for the admin screens: list, look at, add, change, switch off and on.

Runs as the app role, which may add and change guards but never an admin (migration 0009).
Every query asks for the role, so an admin's ID is simply not found here.
Resetting a PIN and issuing a backup code are in app.services.provisioning.
"""

import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime

from sqlalchemy import Engine, func, insert, or_, select, tuple_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import tenant_session
from app.errors import Refusal
from app.models import Gate, User
from app.security import hash_pin, new_pin, utcnow
from app.services.guards import Actor, audit, lock_guard
from app.services.hosts import SITE_NOT_FOUND, site_is_active
from app.services.provisioning import USER_NOT_FOUND, revoke_backup_codes
from app.services.sessions import revoke_user_sessions
from app.services.shifts import OpenShift, audit_shift_ended, close_open_shift, open_shift
from app.services.tenant_settings import resolve_mobile

USER_CODE_IN_USE = Refusal(409, "user_code_in_use")
# These two are questions: the admin may go on anyway. The first also names the other guard.
GUARD_MOBILE_IN_USE = Refusal(409, "guard_mobile_in_use")
LAST_ACTIVE_GUARD = Refusal(409, "last_active_guard")

_USER_CODE_KEY = "users_tenant_id_user_code_key"


@dataclass(frozen=True)
class GuardInfo:
    id: uuid.UUID
    user_code: str
    name: str = field(repr=False)
    active: bool
    site_id: uuid.UUID
    # Never the full mobile.
    mobile_last4: str


@dataclass(frozen=True)
class GuardDetail(GuardInfo):
    # A temporary PIN that the guard has not replaced yet.
    must_change_pin: bool
    # After too many wrong PINs; empty if not locked now.
    locked_until: datetime | None
    shift: OpenShift | None
    # Nobody else could work at this site if this guard were switched off or moved.
    last_active_at_site: bool


@dataclass(frozen=True)
class GuardPage:
    guards: list[GuardInfo]
    next_cursor: uuid.UUID | None


@dataclass(frozen=True)
class NewGuard:
    id: uuid.UUID
    # Shown once and never stored.
    temporary_pin: str = field(repr=False)


@dataclass(frozen=True)
class GuardChanges:
    """New values; None leaves a field alone."""

    name: str | None = field(default=None, repr=False)
    mobile: str | None = field(default=None, repr=False)
    site_id: uuid.UUID | None = None


def _info(user: User) -> GuardInfo:
    # users_guard_fields_check in the database.
    assert user.site_id is not None and user.mobile is not None  # noqa: S101
    return GuardInfo(
        id=user.id,
        user_code=user.user_code,
        name=user.name,
        active=user.status == "active",
        site_id=user.site_id,
        mobile_last4=user.mobile[-4:],
    )


def search_guards(
    engine: Engine,
    tenant_id: uuid.UUID,
    *,
    search: str | None,
    site_id: uuid.UUID | None,
    active: bool | None,
    cursor: uuid.UUID | None,
    limit: int,
) -> GuardPage:
    """The client's guards by name, also those switched off. Searches the name and user code."""
    by_name = func.lower(User.name)
    query = select(User).where(User.role == "guard")
    if search:
        query = query.where(
            or_(
                User.name.icontains(search, autoescape=True),
                User.user_code.icontains(search, autoescape=True),
            )
        )
    if site_id is not None:
        query = query.where(User.site_id == site_id)
    if active is not None:
        query = query.where(User.status == ("active" if active else "disabled"))
    if cursor is not None:
        # The last guard of the previous page.
        last = select(by_name).where(User.id == cursor).scalar_subquery()
        query = query.where(tuple_(by_name, User.id) > tuple_(last, cursor))
    with tenant_session(tenant_id, engine=engine) as session:
        found = session.scalars(query.order_by(by_name, User.id).limit(limit + 1)).all()
        return GuardPage(
            guards=[_info(user) for user in found[:limit]],
            next_cursor=found[limit - 1].id if len(found) > limit else None,
        )


def _is_last_active(session: Session, user: User) -> bool:
    """True if no other guard of this site is active."""
    if user.status != "active":
        return False
    query = select(User.id).where(
        User.role == "guard",
        User.status == "active",
        User.site_id == user.site_id,
        User.id != user.id,
    )
    return session.execute(query.limit(1)).first() is None


def view_guard(engine: Engine, tenant_id: uuid.UUID, user_id: uuid.UUID) -> GuardDetail | Refusal:
    now = utcnow()
    with tenant_session(tenant_id, engine=engine) as session:
        user = session.scalars(
            select(User).where(User.role == "guard", User.id == user_id)
        ).one_or_none()
        if user is None:
            return USER_NOT_FOUND
        shift = open_shift(session, user)
        current = None
        if shift is not None:
            gate_name = session.scalars(select(Gate.name).where(Gate.id == shift.gate_id)).one()
            current = OpenShift(shift.id, shift.gate_id, gate_name, shift.started_at)
        info = _info(user)
        return GuardDetail(
            **vars(info),
            must_change_pin=user.must_change_pin,
            locked_until=user.locked_until
            if user.locked_until is not None and user.locked_until > now
            else None,
            shift=current,
            last_active_at_site=_is_last_active(session, user),
        )


def _mobile_in_use(session: Session, mobile: str, user_id: uuid.UUID | None) -> Refusal | None:
    """Also guards who are switched off: the admin may only need to switch that one on again."""
    query = select(User).where(User.role == "guard", User.mobile == mobile)
    if user_id is not None:
        query = query.where(User.id != user_id)
    other = session.scalars(
        # "active" comes before "disabled".
        query.order_by(User.status, func.lower(User.name), User.id).limit(1)
    ).one_or_none()
    if other is None:
        return None
    details = {
        "user_id": other.id,
        "user_name": other.name,
        "user_active": other.status == "active",
    }
    return replace(GUARD_MOBILE_IN_USE, details=details)


def create_guard(
    engine: Engine,
    tenant_id: uuid.UUID,
    *,
    user_code: str,
    name: str,
    mobile: str,
    site_id: uuid.UUID,
    allow_duplicate: bool,
    actor: Actor,
) -> NewGuard | Refusal:
    """Add a guard with a temporary PIN. Every check comes before the write."""
    pin = new_pin()
    pin_hash = hash_pin(pin)
    user_id = uuid.uuid4()
    try:
        with tenant_session(tenant_id, engine=engine) as session:
            # Admins and guards share the codes, and a code is never free again.
            taken = select(User.id).where(User.user_code == user_code)
            if session.scalar(taken) is not None:
                return USER_CODE_IN_USE
            if not site_is_active(session, site_id):
                return SITE_NOT_FOUND
            number = resolve_mobile(session, tenant_id, mobile)
            if isinstance(number, Refusal):
                return number
            if not allow_duplicate:
                refusal = _mobile_in_use(session, number, None)
                if refusal is not None:
                    return refusal
            # Not session.add: that also names locked_until, which the app role may not insert.
            session.execute(
                insert(User).values(
                    id=user_id,
                    tenant_id=tenant_id,
                    site_id=site_id,
                    role="guard",
                    user_code=user_code,
                    name=name,
                    mobile=number,
                    pin_hash=pin_hash,
                    must_change_pin=True,
                )
            )
            user = session.scalars(select(User).where(User.id == user_id)).one()
            audit(session, user, "user.created", actor=actor)
    except IntegrityError as error:
        # Two admins took the same code at the same moment.
        if getattr(getattr(error.orig, "diag", None), "constraint_name", None) != _USER_CODE_KEY:
            raise
        return USER_CODE_IN_USE
    return NewGuard(user_id, pin)


def _end_work(session: Session, user: User, actor: Actor, now: datetime) -> None:
    """End the guard's sessions and open shift. Call it before moving them: the shift belongs to
    the old site, and so does its event."""
    revoke_user_sessions(session, user.id, now)
    shift = close_open_shift(session, user, "admin", now)
    if shift is not None:
        audit_shift_ended(session, user, shift, actor=actor)


def update_guard(
    engine: Engine,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    changes: GuardChanges,
    *,
    allow_duplicate: bool,
    confirm_last_guard: bool,
    actor: Actor,
) -> list[str] | Refusal:
    """Change a guard and return the changed fields. Every check comes before the first write.

    Another site ends the guard's sessions and shift. Another mobile does not, but an OTP sent
    to the old one stops working (app.services.otp).
    """
    now = utcnow()
    with tenant_session(tenant_id, engine=engine) as session:
        user = lock_guard(session, user_id=user_id)
        if user is None:
            return USER_NOT_FOUND
        new: dict[str, object] = {}
        if changes.name is not None and changes.name != user.name:
            new["name"] = changes.name
        if changes.mobile is not None:
            number = resolve_mobile(session, tenant_id, changes.mobile)
            if isinstance(number, Refusal):
                return number
            if number != user.mobile:
                new["mobile"] = number
        if changes.site_id is not None and changes.site_id != user.site_id:
            if not site_is_active(session, changes.site_id):
                return SITE_NOT_FOUND
            # The old site is left without a guard, as when this one is switched off.
            if not confirm_last_guard and _is_last_active(session, user):
                return LAST_ACTIVE_GUARD
            new["site_id"] = changes.site_id
        if "mobile" in new and not allow_duplicate:
            refusal = _mobile_in_use(session, str(new["mobile"]), user_id)
            if refusal is not None:
                return refusal

        old_site_id = user.site_id
        if "site_id" in new:
            _end_work(session, user, actor, now)
        for name, value in new.items():
            setattr(user, name, value)
        for name in new:
            # Names and mobiles never go into the audit trail, only that they changed.
            if name == "site_id":
                audit(
                    session,
                    user,
                    "user.updated",
                    actor=actor,
                    field="site",
                    old_site_id=old_site_id,
                    new_site_id=user.site_id,
                )
            else:
                audit(session, user, "user.updated", actor=actor, field=name)
        return list(new)


def disable_guard(
    engine: Engine,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    confirm_last_guard: bool,
    actor: Actor,
) -> Refusal | None:
    """Switch a guard off. Counts at once: sessions, shift and backup code end. Safe to repeat."""
    now = utcnow()
    with tenant_session(tenant_id, engine=engine) as session:
        user = lock_guard(session, user_id=user_id)
        if user is None:
            return USER_NOT_FOUND
        if user.status == "disabled":
            return None
        if not confirm_last_guard and _is_last_active(session, user):
            return LAST_ACTIVE_GUARD
        user.status = "disabled"
        revoke_backup_codes(session, user.id, now)
        _end_work(session, user, actor, now)
        audit(session, user, "user.disabled", actor=actor)
    return None


def enable_guard(
    engine: Engine, tenant_id: uuid.UUID, user_id: uuid.UUID, *, actor: Actor
) -> Refusal | None:
    """Switch a guard on again, with the PIN they had. Safe to repeat."""
    with tenant_session(tenant_id, engine=engine) as session:
        user = lock_guard(session, user_id=user_id)
        if user is None:
            return USER_NOT_FOUND
        if user.status == "active":
            return None
        user.status = "active"
        audit(session, user, "user.enabled", actor=actor)
    return None
