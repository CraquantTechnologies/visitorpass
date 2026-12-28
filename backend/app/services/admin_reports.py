"""The admin's dashboard and reports (docs/decisions/0015). They only read, and write nothing.

Overdue requests count as expired, as in the register. Override notes are typed freely by the
guards, so they can hold personal data: never log them.
"""

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Literal, get_args

from sqlalchemy import (
    ColumnElement,
    Engine,
    Integer,
    cast,
    func,
    literal,
    select,
    tuple_,
    union_all,
)
from sqlalchemy.orm import Session

from app.db import tenant_session
from app.india_time import day_range, display_zone
from app.models import Host, Shift, Site, User, Visit, VisitApproval
from app.security import utcnow
from app.services.admin_visits import approval_state
from app.services.visitor_otp import OverrideReason

ApprovalState = Literal["pending", "approved", "approved_from", "rejected", "expired"]
Start = tuple[datetime, uuid.UUID] | None

_HOURS = 24


@dataclass(frozen=True)
class Dashboard:
    day: date
    as_of: datetime
    visits_today: int
    inside_now: int
    # Without the forced ones.
    check_outs_today: int
    forced_outs_today: int
    pending_approvals: int
    # At an entry or at an exit.
    overrides_today: int
    # Check-ins of each hour of the day.
    by_hour: list[int]


@dataclass(frozen=True)
class ApprovalLine:
    visit_id: uuid.UUID
    requested_at: datetime
    site_name: str
    host_name: str = field(repr=False)
    guard_name: str = field(repr=False)
    state: str
    decided_at: datetime | None
    minutes_to_answer: int | None


@dataclass(frozen=True)
class OverrideLine:
    visit_id: uuid.UUID
    at: datetime
    which: str
    site_name: str
    guard_name: str = field(repr=False)
    reason: str
    note: str = field(repr=False)
    # From the visit's row. Whether the file is still there is not checked.
    has_photo: bool


@dataclass(frozen=True)
class Report[Line]:
    # By state or reason, over all the days. Only with the first page.
    counts: dict[str, int] | None
    rows: list[Line]
    next_from: Start


def _at_site(site_id: uuid.UUID | None) -> list[ColumnElement[bool]]:
    return [] if site_id is None else [Visit.site_id == site_id]


# The dashboard


def dashboard(engine: Engine, tenant_id: uuid.UUID, site_id: uuid.UUID | None) -> Dashboard:
    now = utcnow()
    day = now.astimezone(display_zone()).date()
    start, end = day_range(day, day)
    here = _at_site(site_id)
    hour = cast(func.floor(func.extract("epoch", Visit.check_in_at - start) / 3600), Integer)
    with tenant_session(tenant_id, engine=engine) as session:
        came = session.execute(
            select(
                hour.label("hour"),
                func.count().label("visits"),
                func.count().filter(Visit.otp_status_in == "overridden").label("overrides"),
            )
            .where(Visit.check_in_at >= start, Visit.check_in_at < end, *here)
            .group_by(hour)
        ).all()
        left = session.execute(
            select(
                func.count().filter(Visit.check_out_method != "force_out").label("left"),
                func.count().filter(Visit.check_out_method == "force_out").label("forced"),
                func.count().filter(Visit.otp_status_out == "overridden").label("overrides"),
            ).where(
                Visit.status == "checked_out",
                Visit.check_out_at >= start,
                Visit.check_out_at < end,
                *here,
            )
        ).one()
        inside = select(func.count()).select_from(Visit).where(Visit.status == "checked_in", *here)
        # As on the guard's list: nobody waits for an answer once the visitor has left.
        pending = inside.join(VisitApproval, VisitApproval.visit_id == Visit.id).where(
            VisitApproval.state == "pending", VisitApproval.expires_at > now
        )
        by_hour = [0] * _HOURS
        for row in came:
            by_hour[row.hour] = row.visits
        return Dashboard(
            day=day,
            as_of=now,
            visits_today=sum(by_hour),
            inside_now=session.scalar(inside) or 0,
            check_outs_today=left.left,
            forced_outs_today=left.forced,
            pending_approvals=session.scalar(pending) or 0,
            overrides_today=sum(row.overrides for row in came) + left.overrides,
            by_hour=by_hour,
        )


# The reports


def _counts(session: Session, key: ColumnElement[Any], rows: Any, names: Any) -> dict[str, int]:
    found = session.execute(select(key, func.count()).select_from(rows).group_by(key))
    return dict.fromkeys(get_args(names), 0) | {name: count for name, count in found}


def approvals(
    engine: Engine,
    tenant_id: uuid.UUID,
    *,
    days: tuple[date, date],
    site_id: uuid.UUID | None,
    state: ApprovalState | None,
    start: Start,
    limit: int,
) -> Report[ApprovalLine]:
    """Requests to hosts, by the day of the check-in, which is when the host is asked."""
    now = utcnow()
    first, end = day_range(*days)
    asked = (
        select(
            Visit.id.label("visit_id"),
            Visit.check_in_at.label("requested_at"),
            Visit.site_id.label("site_id"),
            Visit.shift_id.label("shift_id"),
            VisitApproval.host_id.label("host_id"),
            approval_state(now).label("state"),
            VisitApproval.decided_at.label("decided_at"),
        )
        .join(VisitApproval, VisitApproval.visit_id == Visit.id)
        .where(Visit.check_in_at >= first, Visit.check_in_at < end, *_at_site(site_id))
    )
    a = asked.subquery().c
    query = (
        select(
            *(a.visit_id, a.requested_at, a.state, a.decided_at),
            Site.name.label("site_name"),
            Host.name.label("host_name"),
            User.name.label("guard_name"),
        )
        .join(Site, Site.id == a.site_id)
        .join(Host, Host.id == a.host_id)
        .join(Shift, Shift.id == a.shift_id)
        .join(User, User.id == Shift.user_id)
        .order_by(a.requested_at.desc(), a.visit_id.desc())
    )
    if state is not None:
        query = query.where(a.state == state)
    if start is not None:
        query = query.where(tuple_(a.requested_at, a.visit_id) <= tuple_(*start))
    with tenant_session(tenant_id, engine=engine) as session:
        counts = _counts(session, a.state, a.state.table, ApprovalState) if start is None else None
        lines = [
            ApprovalLine(
                **row._mapping,
                minutes_to_answer=int((row.decided_at - row.requested_at).total_seconds() // 60)
                if row.decided_at
                else None,
            )
            for row in session.execute(query.limit(limit + 1))
        ]
    after = lines[limit] if len(lines) > limit else None
    return Report(counts, lines[:limit], (after.requested_at, after.visit_id) if after else None)


def overrides(
    engine: Engine,
    tenant_id: uuid.UUID,
    *,
    days: tuple[date, date],
    site_id: uuid.UUID | None,
    reason: OverrideReason | None,
    start: Start,
    limit: int,
) -> Report[OverrideLine]:
    """Entries and exits without the OTP the client requires, each on its own day.

    An override that never became a visit is only in the audit trail.
    """
    first, end = day_range(*days)
    entries = (
        select(
            Visit.id.label("visit_id"),
            Visit.check_in_at.label("at"),
            literal("entry").label("which"),
            Visit.site_id.label("site_id"),
            Shift.user_id.label("user_id"),
            Visit.otp_override_reason.label("reason"),
            Visit.otp_override_note.label("note"),
            Visit.photo_path.is_not(None).label("has_photo"),
        )
        .join(Shift, Shift.id == Visit.shift_id)
        .where(
            Visit.otp_status_in == "overridden",
            Visit.check_in_at >= first,
            Visit.check_in_at < end,
            *_at_site(site_id),
        )
    )
    exits = select(
        Visit.id,
        Visit.check_out_at,
        literal("exit"),
        Visit.site_id,
        Visit.check_out_by,
        Visit.otp_out_override_reason,
        Visit.otp_out_override_note,
        Visit.photo_out_path.is_not(None),
    ).where(
        Visit.status == "checked_out",
        Visit.otp_status_out == "overridden",
        Visit.check_out_at >= first,
        Visit.check_out_at < end,
        *_at_site(site_id),
    )
    both = union_all(entries, exits).subquery()
    o = both.c
    # A visit's entry and exit are never at the same moment, so these two order every row.
    query = (
        select(
            *(o.visit_id, o.at, o.which, o.reason, o.note, o.has_photo),
            Site.name.label("site_name"),
            User.name.label("guard_name"),
        )
        .join(Site, Site.id == o.site_id)
        .join(User, User.id == o.user_id)
        .order_by(o.at.desc(), o.visit_id.desc())
    )
    if reason is not None:
        query = query.where(o.reason == reason)
    if start is not None:
        query = query.where(tuple_(o.at, o.visit_id) <= tuple_(*start))
    with tenant_session(tenant_id, engine=engine) as session:
        counts = _counts(session, o.reason, both, OverrideReason) if start is None else None
        lines = [OverrideLine(**row._mapping) for row in session.execute(query.limit(limit + 1))]
    after = lines[limit] if len(lines) > limit else None
    return Report(counts, lines[:limit], (after.at, after.visit_id) if after else None)
