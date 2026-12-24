"""Visitor profiles and visit creation (docs/decisions/0009)."""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from pydantic import TypeAdapter
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.db import tenant_session
from app.errors import Refusal
from app.models import Gate, Host, Visit, Visitor
from app.security import AccessClaims, utcnow
from app.services.guards import SESSION_ENDED, audit, find_guard, lock_guard
from app.services.idempotency import find_response, store_response
from app.services.photos import usable_photo
from app.services.shifts import NO_OPEN_SHIFT, open_shift
from app.services.tenant_settings import load_settings, resolve_mobile
from app.services.visitor_otp import challenge_for_token

OTP_REQUIRED = Refusal(403, "otp_required")
OTP_TOKEN_INVALID = Refusal(403, "otp_token_invalid")
PHOTO_INVALID = Refusal(409, "photo_invalid")
HOST_NOT_FOUND = Refusal(404, "host_not_found")
VISITOR_NOT_FOUND = Refusal(404, "visitor_not_found")


@dataclass(frozen=True)
class VisitorProfile:
    id: uuid.UUID
    name: str
    # Only shown after a verified OTP: an override does not prove whose mobile it is.
    company: str | None


@dataclass(frozen=True)
class NewVisit:
    """What the guard typed. Personal data stays out of the repr."""

    mobile: str = field(repr=False)
    visitor_id: uuid.UUID | None
    visitor_name: str = field(repr=False)
    visitor_company: str | None = field(repr=False)
    visitor_type: str
    purpose: str = field(repr=False)
    host_id: uuid.UUID | None
    id_type: str | None
    id_last4: str | None = field(repr=False)
    photo_token: uuid.UUID = field(repr=False)
    otp_token: str | None = field(repr=False)
    consent_version: str


@dataclass(frozen=True)
class CreatedVisit:
    """Also stored for retries, so it holds ids, codes and times only."""

    id: uuid.UUID
    status: str
    visitor_id: uuid.UUID
    site_id: uuid.UUID
    gate_id: uuid.UUID
    shift_id: uuid.UUID
    host_id: uuid.UUID | None
    otp_status_in: str
    check_in_at: datetime


_created_visit = TypeAdapter(CreatedVisit)


def lookup_visitors(
    engine: Engine, claims: AccessClaims, typed: str, otp_token: str | None
) -> list[VisitorProfile] | Refusal:
    """The profiles stored for a mobile, the most recent visitor first."""
    with tenant_session(claims.tenant_id, engine=engine) as session:
        if find_guard(session, claims.user_id) is None:
            return SESSION_ENDED
        mobile = resolve_mobile(session, claims.tenant_id, typed)
        if isinstance(mobile, Refusal):
            return mobile
        verified = False
        if load_settings(session, claims.tenant_id).otp_at_check_in:
            if otp_token is None:
                return OTP_REQUIRED
            challenge = challenge_for_token(session, claims, otp_token, mobile)
            if challenge is None:
                return OTP_TOKEN_INVALID
            verified = challenge.verified_at is not None
        visitors = session.scalars(
            select(Visitor)
            .where(Visitor.mobile == mobile)
            .order_by(Visitor.last_visit_at.desc().nulls_last(), Visitor.name, Visitor.id)
        )
        return [
            VisitorProfile(id=v.id, name=v.name, company=v.company if verified else None)
            for v in visitors
        ]


def _profile(
    session: Session, claims: AccessClaims, new: NewVisit, mobile: str
) -> Visitor | Refusal:
    """The chosen profile, the one with this mobile and name, or a new one (not yet added)."""
    query = select(Visitor).where(Visitor.mobile == mobile)
    if new.visitor_id is not None:
        chosen = session.scalars(query.where(Visitor.id == new.visitor_id)).one_or_none()
        return chosen or VISITOR_NOT_FOUND
    same = session.scalars(
        query.where(func.lower(Visitor.name) == func.lower(new.visitor_name))
        .order_by(Visitor.last_visit_at.desc().nulls_last(), Visitor.id)
        .limit(1)
    ).first()
    return same or Visitor(
        id=uuid.uuid4(), tenant_id=claims.tenant_id, mobile=mobile, name=new.visitor_name
    )


def create_visit(
    engine: Engine, claims: AccessClaims, *, key: str, request_hash: bytes, new: NewVisit
) -> CreatedVisit | Refusal:
    """Check a visitor in. Every check comes before the first write, because a refusal commits."""
    now = utcnow()
    with tenant_session(claims.tenant_id, engine=engine) as session:
        user = lock_guard(session, user_id=claims.user_id)
        if user is None:
            return SESSION_ENDED
        # First, because a retry finds its photo and OTP token already used.
        stored = find_response(session, user, key, request_hash, now)
        if isinstance(stored, Refusal):
            return stored
        if stored is not None:
            return _created_visit.validate_python(stored)

        shift = open_shift(session, user)
        if shift is None:
            return NO_OPEN_SHIFT
        mobile = resolve_mobile(session, claims.tenant_id, new.mobile)
        if isinstance(mobile, Refusal):
            return mobile
        # The policy now, not when the OTP was sent. With OTP off, any token is ignored.
        challenge = None
        if load_settings(session, claims.tenant_id).otp_at_check_in:
            if new.otp_token is None:
                return OTP_REQUIRED
            challenge = challenge_for_token(session, claims, new.otp_token, mobile)
            if challenge is None:
                return OTP_TOKEN_INVALID
        if new.host_id is not None:
            host = select(Host.id).where(Host.id == new.host_id, Host.active)
            if session.scalar(host) is None:
                return HOST_NOT_FOUND
        visitor = _profile(session, claims, new, mobile)
        if isinstance(visitor, Refusal):
            return visitor
        photo = usable_photo(session, claims, new.photo_token, now)
        if photo is None:
            return PHOTO_INVALID

        photo.used_at = now
        overridden = False
        if challenge is not None:
            challenge.used_at = now
            overridden = challenge.overridden_at is not None
        otp_status = (
            "not_required" if challenge is None else "overridden" if overridden else "verified"
        )
        visitor.last_visit_at = now
        if new.visitor_company is not None:
            visitor.company = new.visitor_company
        session.add(visitor)
        session.flush()

        visit = Visit(
            id=uuid.uuid4(),
            tenant_id=claims.tenant_id,
            created_at=now,
            visitor_id=visitor.id,
            visitor_name=new.visitor_name,
            visitor_company=new.visitor_company,
            site_id=session.scalars(select(Gate.site_id).where(Gate.id == shift.gate_id)).one(),
            gate_id=shift.gate_id,
            shift_id=shift.id,
            visitor_type=new.visitor_type,
            purpose=new.purpose,
            host_id=new.host_id,
            status="checked_in",
            approval_method="none",
            otp_status_in=otp_status,
            otp_verified_at=challenge.verified_at if challenge else None,
            otp_override_reason=challenge.override_reason if challenge else None,
            otp_override_note=challenge.override_note if challenge else None,
            photo_path=photo.storage_path,
            id_type=new.id_type,
            id_last4=new.id_last4,
            consent_version=new.consent_version,
            consent_at=now,
            check_in_at=now,
        )
        session.add(visit)
        created = CreatedVisit(
            id=visit.id,
            status=visit.status,
            visitor_id=visit.visitor_id,
            site_id=visit.site_id,
            gate_id=visit.gate_id,
            shift_id=visit.shift_id,
            host_id=visit.host_id,
            otp_status_in=visit.otp_status_in,
            check_in_at=now,
        )
        response = _created_visit.dump_python(created, mode="json")
        store_response(session, user, key, request_hash, response, now)

        entity = ("visit", visit.id)
        where: dict[str, Any] = {"gate_id": visit.gate_id, "shift_id": visit.shift_id}
        who: dict[str, Any] = {"visitor_id": visit.visitor_id}
        if visit.host_id is not None:
            who["host_id"] = visit.host_id
        audit(session, user, "visit.created", entity=entity, otp_status=otp_status, **where, **who)
        audit(session, user, "visit.checked_in", entity=entity, status_to=visit.status, **where)
        return created
