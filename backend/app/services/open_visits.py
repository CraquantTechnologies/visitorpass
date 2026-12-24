"""Who is inside a site: shared by check-in and check-out (docs/decisions/0011)."""

import uuid
from dataclasses import dataclass, field

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.errors import Refusal
from app.mobile import MobileError, last_digits, matches_mobile, normalise_mobile
from app.models import Gate, User, Visit, Visitor
from app.services.tenant_settings import MOBILE_INVALID, load_settings

NO_OPEN_VISIT = Refusal(404, "no_open_visit")
COUNTRY_CODE_NEEDED = Refusal(422, "country_code_needed")
ALREADY_CHECKED_IN = Refusal(409, "already_checked_in")

# Namespace for pg_advisory_xact_lock.
_VISITOR_LOCK = 0x56495354  # "VIST"


@dataclass(frozen=True)
class OpenVisit:
    visit: Visit = field(repr=False)
    gate_name: str  # where the visitor came in
    profile_name: str = field(repr=False)

    def is_for(self, visitor_id: uuid.UUID | None, *names: str) -> bool:
        """The same profile, or the same name on this mobile, ignoring capitals."""
        inside = {self.visit.visitor_name.lower(), self.profile_name.lower()}
        same_name = any(name.lower() in inside for name in names)
        return self.visit.visitor_id == visitor_id or same_name


def lock_visitor(session: Session, tenant_id: uuid.UUID, site_id: uuid.UUID, mobile: str) -> None:
    """Make check-ins and check-outs of one mobile at one site run one by one.

    The unique index cannot stop two guards who add the same new person at once: that makes two
    profiles. Take it after the guard's row and before any other row.
    """
    key = func.hashtext(f"{tenant_id}:{site_id}:{mobile}")
    session.execute(select(func.pg_advisory_xact_lock(_VISITOR_LOCK, key)))


def inside(site_id: uuid.UUID | None) -> Select[Visit, str, str]:
    """The open visits of a site, with the entry gate's and the profile's name."""
    return (
        select(Visit, Gate.name, Visitor.name)
        .join(Gate, Gate.id == Visit.gate_id)
        .join(Visitor, Visitor.id == Visit.visitor_id)
        .where(Visit.site_id == site_id, Visit.status == "checked_in")
        .order_by(Visit.check_in_at.desc(), Visit.id.desc())
    )


def open_visits(session: Session, site_id: uuid.UUID | None, mobile: str) -> list[OpenVisit]:
    """This mobile's open visits at the site, the newest first."""
    rows = session.execute(inside(site_id).where(Visitor.mobile == mobile))
    return [OpenVisit(visit, gate_name, name) for visit, gate_name, name in rows]


def already_checked_in(visit: OpenVisit | None) -> Refusal:
    """The refusal, with what the guard needs to go to check-out."""
    if visit is None:
        return ALREADY_CHECKED_IN
    return Refusal(
        ALREADY_CHECKED_IN.status,
        ALREADY_CHECKED_IN.code,
        details={
            "visit_id": visit.visit.id,
            "since": visit.visit.check_in_at,
            "gate_name": visit.gate_name,
        },
    )


def resolve_open_mobile(session: Session, user: User, typed: str) -> str | Refusal:
    """The number, as E.164, of someone inside the guard's site.

    It compares with the open visits and not with the client's allowed country codes, so that a
    visitor can still leave after their code was removed.
    """
    try:
        ending = last_digits(typed)
    except MobileError:
        return MOBILE_INVALID
    candidates = session.scalars(
        select(Visitor.mobile)
        .join(Visit, Visit.visitor_id == Visitor.id)
        .where(
            Visit.site_id == user.site_id,
            Visit.status == "checked_in",
            Visitor.mobile.endswith(ending),
        )
        .distinct()
    )
    found = {mobile for mobile in candidates if matches_mobile(typed, mobile)}
    if len(found) > 1:
        try:
            usual = normalise_mobile(
                typed, load_settings(session, user.tenant_id).allowed_country_codes
            )
        except MobileError:
            return COUNTRY_CODE_NEEDED
        return usual if usual in found else COUNTRY_CODE_NEEDED
    return found.pop() if found else NO_OPEN_VISIT
