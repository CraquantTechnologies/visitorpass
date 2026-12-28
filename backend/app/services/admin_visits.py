"""The admin's visitor register: list, one visit, its photos and the CSV (docs/decisions/0014).

The full mobile leaves the database only for one visit's detail and for the CSV. Both are
audited, as is every look at a photo.
"""

import re
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Literal

from sqlalchemy import ColumnElement, Engine, Row, Select, and_, case, func, or_, select, tuple_
from sqlalchemy.orm import Session, aliased

from app.csv_export import EXPORT_BUSY, EXPORT_TOO_LARGE, MAX_ROWS, csv_file, export_slot
from app.db import tenant_session
from app.errors import Refusal
from app.india_time import day_range, local_text, zone_label
from app.mobile import possible_numbers
from app.models import (
    ApprovalLink,
    AuditEvent,
    Gate,
    Host,
    Shift,
    Site,
    User,
    Visit,
    VisitApproval,
    Visitor,
)
from app.providers.photos import PhotoStore
from app.security import AccessClaims, utcnow
from app.services.approvals import audit_expired, expire, overdue
from app.services.audit import append_event
from app.services.checkout import PHOTO_NOT_FOUND, VISIT_NOT_FOUND
from app.services.tenant_settings import MOBILE_INVALID, load_settings

Status = Literal["inside", "left", "forced_out"]
ApprovalFilter = Literal["none", "pending", "approved", "approved_from", "rejected", "expired"]
Which = Literal["entry", "exit"]

# Events that somebody looked, not that something happened. A visit can have any number.
_LOOKS = ("visit.viewed", "photo.viewed")
_LOOKS_SHOWN = 20

_EntryGate = aliased(Gate)
_ExitGate = aliased(Gate)
_EntryGuard = aliased(User)
_ExitGuard = aliased(User)


@dataclass(frozen=True)
class RegisterFilter:
    """Which visits. Without days it must search for a full mobile."""

    date_from: date | None = None
    date_to: date | None = None
    site_id: uuid.UUID | None = None
    gate_id: uuid.UUID | None = None
    status: Status | None = None
    visitor_type: str | None = None
    host_id: uuid.UUID | None = None
    approval: ApprovalFilter | None = None
    # A name, a company or a mobile: never log or audit it.
    search: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class RegisterLine:
    visit_id: uuid.UUID
    visitor_name: str = field(repr=False)
    visitor_company: str | None = field(repr=False)
    mobile_last4: str = field(repr=False)
    visitor_type: str
    site_name: str
    gate_name: str
    host_name: str | None = field(repr=False)
    approval_state: str
    status: str
    check_in_at: datetime
    check_out_at: datetime | None
    # An OTP was overridden, at the entry or at the exit.
    overridden: bool


@dataclass(frozen=True)
class RegisterPage:
    visits: list[RegisterLine]
    next_from: tuple[datetime, uuid.UUID] | None


@dataclass(frozen=True)
class OtpStep:
    status: str | None
    verified_at: datetime | None
    override_reason: str | None
    override_note: str | None = field(repr=False)


@dataclass(frozen=True)
class SentLink:
    sent_at: datetime
    sent_by: str = field(repr=False)
    sms_status: str
    used_at: datetime | None
    replaced_at: datetime | None


@dataclass(frozen=True)
class ApprovalDetail:
    state: str
    host_name: str = field(repr=False)
    requested_at: datetime
    expires_at: datetime
    decided_at: datetime | None
    approve_from: datetime | None
    note: str | None = field(repr=False)
    links: list[SentLink]


@dataclass(frozen=True)
class TimelineEvent:
    seq: int
    occurred_at: datetime
    actor_type: str
    actor_name: str | None = field(repr=False)
    action: str
    payload: dict[str, Any]


@dataclass(frozen=True)
class VisitDetail(RegisterLine):
    mobile: str = field(repr=False)
    purpose: str = field(repr=False)
    id_type: str | None
    id_last4: str | None = field(repr=False)
    consent_version: str
    consent_at: datetime
    entry_guard: str = field(repr=False)
    exit_guard: str | None = field(repr=False)
    exit_gate_name: str | None
    otp_entry: OtpStep
    # Empty while the visitor is inside, and after a force-out.
    otp_exit: OtpStep | None
    force_out_reason: str | None
    force_out_note: str | None = field(repr=False)
    approval: ApprovalDetail | None
    has_exit_photo: bool
    timeline: list[TimelineEvent]


@dataclass(frozen=True)
class CsvFile:
    name: str
    data: bytes = field(repr=False)


# What a query returns


def _status() -> ColumnElement[str]:
    return case(
        (Visit.status != "checked_out", "inside"),
        (Visit.check_out_method == "force_out", "forced_out"),
        else_="left",
    )


def _approval_state(now: datetime) -> ColumnElement[str]:
    """Overdue requests count as expired. Only opening the visit closes them."""
    return case(
        (VisitApproval.id.is_(None), "none"),
        (overdue(now), "expired"),
        else_=VisitApproval.state,
    )


def _line_columns(now: datetime) -> tuple[ColumnElement[Any], ...]:
    """The fields of a RegisterLine. The database cuts the mobile, so the rest never leaves it."""
    return (
        Visit.id.label("visit_id"),
        Visit.visitor_name.expression,
        Visit.visitor_company.expression,
        func.right(Visitor.mobile, 4).label("mobile_last4"),
        Visit.visitor_type.expression,
        Site.name.label("site_name"),
        _EntryGate.name.label("gate_name"),
        Host.name.label("host_name"),
        _approval_state(now).label("approval_state"),
        _status().label("status"),
        Visit.check_in_at.expression,
        Visit.check_out_at.expression,
        or_(
            Visit.otp_status_in == "overridden",
            func.coalesce(Visit.otp_status_out, "") == "overridden",
        ).label("overridden"),
    )


def _joined(*columns: Any) -> Select[Any]:
    query: Select[Any] = (
        select(*columns)
        .select_from(Visit)
        .join(Visitor, Visitor.id == Visit.visitor_id)
        .join(Site, Site.id == Visit.site_id)
        .join(_EntryGate, _EntryGate.id == Visit.gate_id)
        .outerjoin(Host, Host.id == Visit.host_id)
        .outerjoin(VisitApproval, VisitApproval.visit_id == Visit.id)
    )
    return query


def _joined_with_people(*columns: Any) -> Select[Any]:
    """Also who let the visitor in and out, and the exit gate."""
    return (
        _joined(*columns)
        .join(Shift, Shift.id == Visit.shift_id)
        .join(_EntryGuard, _EntryGuard.id == Shift.user_id)
        .outerjoin(_ExitGate, _ExitGate.id == Visit.check_out_gate_id)
        .outerjoin(_ExitGuard, _ExitGuard.id == Visit.check_out_by)
    )


# Filters


def _conditions(
    session: Session, tenant_id: uuid.UUID, wanted: RegisterFilter, now: datetime
) -> list[ColumnElement[bool]] | Refusal:
    where: list[ColumnElement[bool]] = [Visit.check_in_at.is_not(None)]
    if wanted.date_from is not None and wanted.date_to is not None:
        start, end = day_range(wanted.date_from, wanted.date_to)
        where += [Visit.check_in_at >= start, Visit.check_in_at < end]
    if wanted.site_id is not None:
        where.append(Visit.site_id == wanted.site_id)
    if wanted.gate_id is not None:
        where.append(Visit.gate_id == wanted.gate_id)
    if wanted.visitor_type is not None:
        where.append(Visit.visitor_type == wanted.visitor_type)
    if wanted.host_id is not None:
        where.append(Visit.host_id == wanted.host_id)
    if wanted.status == "inside":
        where.append(Visit.status == "checked_in")
    elif wanted.status is not None:
        where += [Visit.status == "checked_out", _status() == wanted.status]
    if wanted.approval is not None:
        where.append(_approval_state(now) == wanted.approval)

    search = wanted.search or ""
    if re.fullmatch(r"[0-9]{4}", search):
        numbers = set()
        where.append(func.right(Visitor.mobile, 4) == search)
    else:
        codes = load_settings(session, tenant_id).allowed_country_codes
        numbers = possible_numbers(search, codes) if search else set()
        if numbers:
            where.append(Visitor.mobile.in_(sorted(numbers)))
        elif search:
            where.append(
                or_(
                    Visit.visitor_name.icontains(search, autoescape=True),
                    Visit.visitor_company.icontains(search, autoescape=True),
                )
            )
    if wanted.date_from is None and not numbers:
        # Without days this would read every visit there is.
        return MOBILE_INVALID
    return where


def _newest_first(query: Select[Any]) -> Select[Any]:
    return query.order_by(Visit.check_in_at.desc(), Visit.id.desc())


def search_visits(
    engine: Engine,
    tenant_id: uuid.UUID,
    wanted: RegisterFilter,
    *,
    start: tuple[datetime, uuid.UUID] | None,
    limit: int,
) -> RegisterPage | Refusal:
    now = utcnow()
    with tenant_session(tenant_id, engine=engine) as session:
        where = _conditions(session, tenant_id, wanted, now)
        if isinstance(where, Refusal):
            return where
        query = _joined(*_line_columns(now)).where(*where)
        if start is not None:
            query = query.where(tuple_(Visit.check_in_at, Visit.id) <= tuple_(*start))
        # One more than asked for, to know where the next page starts.
        rows = session.execute(_newest_first(query).limit(limit + 1)).all()
        lines = [RegisterLine(**row._mapping) for row in rows]
        after = lines[limit] if len(lines) > limit else None
        return RegisterPage(
            lines[:limit], (after.check_in_at, after.visit_id) if after is not None else None
        )


# One visit


def _audit(
    session: Session,
    claims: AccessClaims,
    action: str,
    entity: tuple[str, uuid.UUID | None],
    site_id: uuid.UUID | None,
    **payload: Any,
) -> None:
    """Call it last: it holds the tenant's audit lock."""
    append_event(
        session,
        tenant_id=claims.tenant_id,
        actor_type="admin",
        actor_id=claims.user_id,
        action=action,
        entity_type=entity[0],
        entity_id=entity[1],
        site_id=site_id,
        payload=payload,
    )


def view_visit(engine: Engine, claims: AccessClaims, visit_id: uuid.UUID) -> VisitDetail | Refusal:
    """Everything about one visit, with the full mobile. Every opening is audited."""
    now = utcnow()
    with tenant_session(claims.tenant_id, engine=engine) as session:
        expired = expire(session, now, VisitApproval.visit_id == visit_id)
        row = session.execute(
            _joined_with_people(
                *_line_columns(now),
                Visit,
                VisitApproval,
                Visitor.mobile.label("mobile"),
                _EntryGuard.name.label("entry_guard"),
                _ExitGuard.name.label("exit_guard"),
                _ExitGate.name.label("exit_gate_name"),
            ).where(Visit.id == visit_id)
        ).one_or_none()
        if row is None:
            return VISIT_NOT_FOUND
        fields = dict(row._mapping)
        visit: Visit = fields.pop("Visit")
        approval: VisitApproval | None = fields.pop("VisitApproval")
        detail = VisitDetail(
            **fields,
            purpose=visit.purpose,
            id_type=visit.id_type,
            id_last4=visit.id_last4,
            consent_version=visit.consent_version,
            consent_at=visit.consent_at,
            otp_entry=OtpStep(
                visit.otp_status_in,
                visit.otp_verified_at,
                visit.otp_override_reason,
                visit.otp_override_note,
            ),
            otp_exit=OtpStep(
                visit.otp_status_out,
                visit.otp_out_verified_at,
                visit.otp_out_override_reason,
                visit.otp_out_override_note,
            )
            if visit.otp_status_out is not None
            else None,
            force_out_reason=visit.force_out_reason,
            force_out_note=visit.force_out_note,
            approval=_approval_detail(session, approval, fields) if approval else None,
            has_exit_photo=visit.photo_out_path is not None,
            timeline=_timeline(session, visit_id),
        )
        site_id = visit.site_id
        audit_expired(session, expired)
        _audit(session, claims, "visit.viewed", ("visit", visit_id), site_id)
        return detail


def _approval_detail(
    session: Session, approval: VisitApproval, line: dict[str, Any]
) -> ApprovalDetail:
    links = session.execute(
        select(ApprovalLink, User.name)
        .join(User, User.id == ApprovalLink.created_by)
        .where(ApprovalLink.approval_id == approval.id)
        .order_by(ApprovalLink.created_at, ApprovalLink.id)
    )
    return ApprovalDetail(
        state=line["approval_state"],
        host_name=line["host_name"],
        requested_at=approval.created_at,
        expires_at=approval.expires_at,
        decided_at=approval.decided_at,
        approve_from=approval.approve_from,
        note=approval.note,
        links=[
            SentLink(link.created_at, sent_by, link.sms_status, link.used_at, link.replaced_at)
            for link, sent_by in links
        ],
    )


def _timeline(session: Session, visit_id: uuid.UUID) -> list[TimelineEvent]:
    """What happened to the visit, and the newest times somebody looked at it, oldest first."""
    query = (
        select(AuditEvent, func.coalesce(User.name, Host.name))
        .outerjoin(
            User,
            and_(User.id == AuditEvent.actor_id, AuditEvent.actor_type.in_(("guard", "admin"))),
        )
        .outerjoin(Host, and_(Host.id == AuditEvent.actor_id, AuditEvent.actor_type == "host_link"))
        .where(AuditEvent.entity_type == "visit", AuditEvent.entity_id == visit_id)
    )
    happened = session.execute(query.where(AuditEvent.action.not_in(_LOOKS))).all()
    looked = session.execute(
        query.where(AuditEvent.action.in_(_LOOKS))
        .order_by(AuditEvent.seq.desc())
        .limit(_LOOKS_SHOWN)
    ).all()
    events = [
        TimelineEvent(
            event.seq, event.occurred_at, event.actor_type, name, event.action, event.payload
        )
        for event, name in (*happened, *looked)
    ]
    return sorted(events, key=lambda event: event.seq)


def view_photo(
    engine: Engine, store: PhotoStore, claims: AccessClaims, visit_id: uuid.UUID, which: Which
) -> bytes | Refusal:
    """The photo of the entry, or of an exit without the required OTP. Every look is audited."""
    with tenant_session(claims.tenant_id, engine=engine) as session:
        visit = session.scalars(select(Visit).where(Visit.id == visit_id)).one_or_none()
        if visit is None:
            return VISIT_NOT_FOUND
        path = visit.photo_path if which == "entry" else visit.photo_out_path
        data = store.read(path) if path is not None else None
        if data is None:
            return PHOTO_NOT_FOUND
        _audit(session, claims, "photo.viewed", ("visit", visit_id), visit.site_id, photo=which)
        return data


# The CSV


def _words(code: str | None) -> str | None:
    """A code as a person reads it: sms_not_received becomes sms not received."""
    return code.replace("_", " ") if code else None


def _header() -> list[str]:
    zone = zone_label()
    return [
        *("Visit ID", "Site", "Entry gate", f"Check-in ({zone})", "Status"),
        *(f"Check-out ({zone})", "Exit gate", "Minutes inside"),
        *("Visitor name", "Company", "Mobile", "Visitor type", "Purpose"),
        *("Host", "Approval", f"Approval answered ({zone})", "Approval note"),
        *("OTP at entry", "Entry override reason", "Entry override note"),
        *("OTP at exit", "Exit override reason", "Exit override note"),
        *("Force-out reason", "Force-out note", "Entry guard", "Exit guard", "ID type"),
    ]


def _csv_row(row: Row[Any]) -> list[object]:
    visit: Visit = row.Visit
    # Nobody knows when a visitor who was forced out really left.
    minutes = (
        int((row.check_out_at - row.check_in_at).total_seconds() // 60)
        if row.status == "left"
        else None
    )
    return [
        *(visit.id, row.site_name, row.gate_name, local_text(row.check_in_at)),
        *(_words(row.status), local_text(row.check_out_at), row.exit_gate_name, minutes),
        *(visit.visitor_name, visit.visitor_company, row.mobile),
        *(_words(visit.visitor_type), visit.purpose),
        *(row.host_name, _words(row.approval_state), local_text(row.decided_at), row.note),
        _words(visit.otp_status_in),
        *(_words(visit.otp_override_reason), visit.otp_override_note),
        _words(visit.otp_status_out),
        *(_words(visit.otp_out_override_reason), visit.otp_out_override_note),
        *(_words(visit.force_out_reason), visit.force_out_note),
        *(row.entry_guard, row.exit_guard, _words(visit.id_type)),
    ]


class _TooManyRowsError(Exception):
    pass


def export_visits(
    engine: Engine, claims: AccessClaims, wanted: RegisterFilter
) -> CsvFile | Refusal:
    """The same visits as the list, all pages at once. Audited in the transaction that reads."""
    assert wanted.date_from is not None and wanted.date_to is not None  # noqa: S101
    now = utcnow()
    with export_slot() as free:
        if not free:
            return EXPORT_BUSY
        with tenant_session(claims.tenant_id, engine=engine) as session:
            where = _conditions(session, claims.tenant_id, wanted, now)
            if isinstance(where, Refusal):
                return where
            query = _joined_with_people(
                *_line_columns(now),
                Visit,
                Visitor.mobile.label("mobile"),
                VisitApproval.decided_at.expression,
                VisitApproval.note.expression,
                _EntryGuard.name.label("entry_guard"),
                _ExitGuard.name.label("exit_guard"),
                _ExitGate.name.label("exit_gate_name"),
            ).where(*where)
            found = session.execute(
                _newest_first(query).limit(MAX_ROWS + 1).execution_options(yield_per=1000)
            )
            count = 0

            def rows() -> Iterator[list[object]]:
                nonlocal count
                for row in found:
                    count += 1
                    if count > MAX_ROWS:
                        raise _TooManyRowsError
                    yield _csv_row(row)

            try:
                data = csv_file(_header(), rows())
            except _TooManyRowsError:
                found.close()
                return Refusal(
                    EXPORT_TOO_LARGE.status, EXPORT_TOO_LARGE.code, {"max_rows": MAX_ROWS}
                )
            # An unknown site matches no visit, and the audit trail refuses its id.
            site_id = session.scalar(select(Site.id).where(Site.id == wanted.site_id))
            _audit(
                session,
                claims,
                "export.csv",
                ("visit_register", None),
                site_id,
                rows_exported=count,
                date_from=wanted.date_from,
                date_to=wanted.date_to,
            )
        return CsvFile(f"visits-{wanted.date_from}-to-{wanted.date_to}.csv", data)
