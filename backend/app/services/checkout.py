"""Leaving a site: lookup, photo, check-out, force-out and the on-site list (decision 0011).

All of it is for guards, but for force_out_by_admin.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from pydantic import TypeAdapter
from sqlalchemy import Engine, func, select, tuple_, update
from sqlalchemy.orm import Session

from app.db import tenant_session
from app.errors import Refusal
from app.mobile import MobileError, matches_mobile
from app.models import Host, Shift, User, Visit, Visitor
from app.providers.photos import PhotoStore
from app.security import AccessClaims, utcnow
from app.services.admin_audit import audit_by_admin
from app.services.guards import SESSION_ENDED, audit, lock_signed_in_guard, signed_in_guard
from app.services.idempotency import find_response, store_response
from app.services.open_visits import inside, lock_visitor, open_visits, resolve_open_mobile
from app.services.photos import PHOTO_INVALID, usable_photo
from app.services.shifts import NO_OPEN_SHIFT, open_shift
from app.services.tenant_settings import MOBILE_INVALID, load_settings
from app.services.visitor_otp import OTP_REQUIRED, OTP_TOKEN_INVALID, challenge_for_token

ForceOutReason = Literal["left_unseen", "otp_not_possible", "duplicate_entry", "other"]

VISIT_NOT_FOUND = Refusal(404, "visit_not_found")
PHOTO_NOT_FOUND = Refusal(404, "photo_not_found")
VISIT_NOT_OPEN = Refusal(409, "visit_not_open")
PHOTO_REQUIRED = Refusal(409, "photo_required")
NOTE_REQUIRED = Refusal(422, "note_required")


@dataclass(frozen=True)
class InsideVisit:
    """One line of the on-site list. The mobile is never shown."""

    visit_id: uuid.UUID
    visitor_name: str = field(repr=False)
    visitor_company: str | None = field(repr=False)
    visitor_type: str
    gate_name: str  # the entry gate
    check_in_at: datetime


@dataclass(frozen=True)
class ConfirmCard(InsideVisit):
    host_name: str | None = field(repr=False)


@dataclass(frozen=True)
class OnSitePage:
    visits: list[InsideVisit]
    total: int
    # Where the next page starts, or None on the last one.
    next_from: tuple[datetime, uuid.UUID] | None


@dataclass(frozen=True)
class ClosedVisit:
    """Also stored for retries, so it holds ids, codes and times only."""

    id: uuid.UUID
    status: str
    check_out_at: datetime
    # Empty after an admin's force-out: nobody stood at a gate.
    check_out_gate_id: uuid.UUID | None
    check_out_shift_id: uuid.UUID | None
    check_out_method: str
    otp_status_out: str | None


_closed_visit = TypeAdapter(ClosedVisit)


def _line(visit: Visit, gate_name: str) -> dict[str, Any]:
    return {
        "visit_id": visit.id,
        "visitor_name": visit.visitor_name,
        "visitor_company": visit.visitor_company,
        "visitor_type": visit.visitor_type,
        "gate_name": gate_name,
        "check_in_at": visit.check_in_at,
    }


def lookup(
    engine: Engine, claims: AccessClaims, typed: str, otp_token: str | None
) -> list[ConfirmCard] | Refusal:
    """The open visits of a mobile at the guard's site, the newest first."""
    with tenant_session(claims.tenant_id, engine=engine) as session:
        user = signed_in_guard(session, claims)
        if user is None:
            return SESSION_ENDED
        # Before the OTP question, so nobody is asked for an OTP when there is nothing to close.
        mobile = resolve_open_mobile(session, user, typed)
        if isinstance(mobile, Refusal):
            return mobile
        if load_settings(session, claims.tenant_id).otp_at_check_out:
            if otp_token is None:
                return OTP_REQUIRED
            if challenge_for_token(session, claims, otp_token, mobile, "check_out") is None:
                return OTP_TOKEN_INVALID
        found = open_visits(session, user.site_id, mobile)
        host_ids = [v.visit.host_id for v in found if v.visit.host_id is not None]
        hosts = {
            host.id: host.name
            for host in session.scalars(select(Host).where(Host.id.in_(host_ids)))
        }
        return [
            ConfirmCard(
                **_line(v.visit, v.gate_name),
                host_name=hosts[v.visit.host_id] if v.visit.host_id is not None else None,
            )
            for v in found
        ]


def view_photo(
    engine: Engine, store: PhotoStore, claims: AccessClaims, visit_id: uuid.UUID
) -> bytes | Refusal:
    """The entry photo of an open visit at the guard's site. Every view is audited."""
    with tenant_session(claims.tenant_id, engine=engine) as session:
        user = signed_in_guard(session, claims)
        if user is None:
            return SESSION_ENDED
        path = session.scalar(
            select(Visit.photo_path).where(
                Visit.id == visit_id, Visit.site_id == user.site_id, Visit.status == "checked_in"
            )
        )
        if path is None:
            return VISIT_NOT_FOUND
        data = store.read(path)
        if data is None:
            return PHOTO_NOT_FOUND
        audit(session, user, "photo.viewed", entity=("visit", visit_id))
        return data


def on_site(
    engine: Engine,
    claims: AccessClaims,
    *,
    start: tuple[datetime, uuid.UUID] | None,
    limit: int,
) -> OnSitePage | Refusal:
    """Who is inside the guard's site, the newest first."""
    with tenant_session(claims.tenant_id, engine=engine) as session:
        user = signed_in_guard(session, claims)
        if user is None:
            return SESSION_ENDED
        total = session.scalar(
            select(func.count()).where(Visit.site_id == user.site_id, Visit.status == "checked_in")
        )
        query = inside(user.site_id)
        if start is not None:
            query = query.where(tuple_(Visit.check_in_at, Visit.id) <= tuple_(*start))
        # One more than asked for, to know where the next page starts.
        rows = session.execute(query.limit(limit + 1)).all()
        visits = [InsideVisit(**_line(visit, gate_name)) for visit, gate_name, _ in rows]
        after = visits[limit] if len(visits) > limit else None
        return OnSitePage(
            visits=visits[:limit],
            total=total or 0,
            next_from=(after.check_in_at, after.visit_id) if after else None,
        )


def _close(
    session: Session,
    user: User,
    shift: Shift | None,
    visit_id: uuid.UUID,
    now: datetime,
    *,
    method: str,
    **values: Any,
) -> ClosedVisit | Refusal:
    """The one way a visit ends: only if it is still open, so only one request can do it.

    A guard closes visits of their own site, on their shift. An admin has neither.
    """
    here = [] if user.role == "admin" else [Visit.site_id == user.site_id]
    gate_id, shift_id = (None, None) if shift is None else (shift.gate_id, shift.id)
    closed = session.execute(
        update(Visit)
        .where(Visit.id == visit_id, Visit.status == "checked_in", *here)
        .values(
            status="checked_out",
            check_out_at=now,
            check_out_by=user.id,
            check_out_gate_id=gate_id,
            check_out_shift_id=shift_id,
            check_out_method=method,
            **values,
        )
        .returning(Visit.id)
        .execution_options(synchronize_session=False)
    ).one_or_none()
    if closed is None:
        return VISIT_NOT_OPEN
    return ClosedVisit(
        id=visit_id,
        status="checked_out",
        check_out_at=now,
        check_out_gate_id=gate_id,
        check_out_shift_id=shift_id,
        check_out_method=method,
        otp_status_out=values.get("otp_status_out"),
    )


def _finish(
    session: Session,
    user: User,
    closed: ClosedVisit,
    action: str,
    key: str,
    request_hash: bytes,
    **codes: Any,
) -> None:
    response = _closed_visit.dump_python(closed, mode="json")
    store_response(session, user, key, request_hash, response, closed.check_out_at)
    audit(
        session,
        user,
        action,
        entity=("visit", closed.id),
        gate_id=closed.check_out_gate_id,
        shift_id=closed.check_out_shift_id,
        status_from="checked_in",
        status_to=closed.status,
        check_out_method=closed.check_out_method,
        **codes,
    )


def _begin(
    session: Session, claims: AccessClaims, key: str, request_hash: bytes, now: datetime
) -> tuple[User, Shift] | ClosedVisit | Refusal:
    """The guard and shift, or the answer already given for this key."""
    user = lock_signed_in_guard(session, claims)
    if user is None:
        return SESSION_ENDED
    stored = find_response(session, user, key, request_hash, now)
    if isinstance(stored, Refusal):
        return stored
    if stored is not None:
        return _closed_visit.validate_python(stored)
    shift = open_shift(session, user)
    return NO_OPEN_SHIFT if shift is None else (user, shift)


def check_out(
    engine: Engine,
    claims: AccessClaims,
    visit_id: uuid.UUID,
    *,
    key: str,
    request_hash: bytes,
    typed: str,
    otp_token: str | None,
    photo_token: uuid.UUID | None,
) -> ClosedVisit | Refusal:
    """Check a visitor out by their mobile. Every check comes before the first write."""
    now = utcnow()
    with tenant_session(claims.tenant_id, engine=engine) as session:
        begun = _begin(session, claims, key, request_hash, now)
        if not isinstance(begun, tuple):
            return begun
        user, shift = begun
        found = session.execute(
            select(Visitor.mobile, Visit.site_id)
            .join(Visit, Visit.visitor_id == Visitor.id)
            .where(Visit.id == visit_id, Visit.site_id == user.site_id)
        ).one_or_none()
        try:
            if found is None or not matches_mobile(typed, found.mobile):
                return VISIT_NOT_FOUND
        except MobileError:
            return MOBILE_INVALID
        mobile = found.mobile
        lock_visitor(session, claims.tenant_id, found.site_id, mobile)
        status = session.scalar(select(Visit.status).where(Visit.id == visit_id))
        if status != "checked_in":
            return VISIT_NOT_OPEN

        # The policy now, also for a visitor who came in under another one.
        challenge = photo = None
        if load_settings(session, claims.tenant_id).otp_at_check_out:
            if otp_token is None:
                return OTP_REQUIRED
            challenge = challenge_for_token(session, claims, otp_token, mobile, "check_out")
            if challenge is None:
                return OTP_TOKEN_INVALID
        overridden = challenge is not None and challenge.overridden_at is not None
        if overridden:
            if photo_token is None:
                return PHOTO_REQUIRED
            photo = usable_photo(session, claims, photo_token, now)
            if photo is None:
                return PHOTO_INVALID

        otp_status = (
            "not_required" if challenge is None else "overridden" if overridden else "verified"
        )
        closed = _close(
            session,
            user,
            shift,
            visit_id,
            now,
            method="mobile_lookup",
            otp_status_out=otp_status,
            otp_out_verified_at=challenge.verified_at if challenge else None,
            otp_out_override_reason=challenge.override_reason if challenge else None,
            otp_out_override_note=challenge.override_note if challenge else None,
            photo_out_path=photo.storage_path if photo else None,
        )
        # A force-out does not take the visitor's lock, so it can still have come first.
        if isinstance(closed, Refusal):
            return closed
        if challenge is not None:
            challenge.used_at = now
        if photo is not None:
            photo.used_at = now
        _finish(
            session, user, closed, "visit.checked_out", key, request_hash, otp_status=otp_status
        )
        return closed


def force_out(
    engine: Engine,
    claims: AccessClaims,
    visit_id: uuid.UUID,
    *,
    key: str,
    request_hash: bytes,
    reason: ForceOutReason,
    note: str | None,
) -> ClosedVisit | Refusal:
    """Close a visit without the visitor. It needs no OTP and always has a reason."""
    now = utcnow()
    with tenant_session(claims.tenant_id, engine=engine) as session:
        begun = _begin(session, claims, key, request_hash, now)
        if not isinstance(begun, tuple):
            return begun
        user, shift = begun
        known = select(Visit.id).where(Visit.id == visit_id, Visit.site_id == user.site_id)
        if session.scalar(known) is None:
            return VISIT_NOT_FOUND
        closed = _close(
            session,
            user,
            shift,
            visit_id,
            now,
            method="force_out",
            force_out_reason=reason,
            force_out_note=note,
        )
        if isinstance(closed, Refusal):
            return closed
        _finish(session, user, closed, "visit.force_out", key, request_hash, reason_code=reason)
        return closed


def force_out_by_admin(
    engine: Engine,
    claims: AccessClaims,
    visit_id: uuid.UUID,
    *,
    key: str,
    request_hash: bytes,
    reason: ForceOutReason,
    note: str | None,
) -> ClosedVisit | Refusal:
    """Close a visit at any site of the client, also one that is switched off.

    It always needs a note: the admin was not at the gate.
    """
    if not note:
        return NOTE_REQUIRED
    now = utcnow()
    with tenant_session(claims.tenant_id, engine=engine) as session:
        # Held until the end, so the same request sent twice runs one after the other.
        user = session.scalars(
            select(User).where(User.id == claims.user_id, User.role == "admin").with_for_update()
        ).one()
        stored = find_response(session, user, key, request_hash, now)
        if isinstance(stored, Refusal):
            return stored
        if stored is not None:
            return _closed_visit.validate_python(stored)
        site_id = session.scalar(select(Visit.site_id).where(Visit.id == visit_id))
        if site_id is None:
            return VISIT_NOT_FOUND
        closed = _close(
            session,
            user,
            None,
            visit_id,
            now,
            method="force_out",
            force_out_reason=reason,
            force_out_note=note,
        )
        if isinstance(closed, Refusal):
            return closed
        response = _closed_visit.dump_python(closed, mode="json")
        store_response(session, user, key, request_hash, response, now)
        session.flush()
        audit_by_admin(
            session,
            claims,
            "visit.force_out",
            ("visit", visit_id),
            site_id,
            status_from="checked_in",
            status_to=closed.status,
            check_out_method=closed.check_out_method,
            reason_code=reason,
        )
        return closed
