"""Asking a host about a visit: the request, its single-use link and the host's decision.

The answer is information for the guard. It never changes the visit or stops a check-out.

Lock order: the guard's row, the visitor, the host, the approval, its links, and the audit
chain last. Whoever changes an approval holds its row first.
"""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import TypeAdapter
from sqlalchemy import ColumnElement, Engine, and_, func, or_, select, tuple_, update
from sqlalchemy.orm import Session

from app.db import resolve_link_tenant, tenant_session
from app.errors import Refusal
from app.models import ApprovalLink, Gate, Host, Site, User, Visit, VisitApproval
from app.security import AccessClaims, new_link_token, token_hash, utcnow
from app.services.audit import append_event
from app.services.checkout import VISIT_NOT_FOUND, VISIT_NOT_OPEN
from app.services.guards import (
    SESSION_ENDED,
    SYSTEM,
    Actor,
    lock_signed_in_guard,
    signed_in_guard,
)
from app.services.hosts import find_host, lock_host
from app.services.idempotency import find_response, store_response
from app.services.tenant_settings import load_settings
from app.settings import get_settings

HOST_NOT_FOUND = Refusal(404, "host_not_found")
NOT_REQUESTED = Refusal(409, "approval_not_requested")
ALREADY_DECIDED = Refusal(409, "approval_already_decided")
RESEND_TOO_SOON = Refusal(429, "link_resend_too_soon")
LINK_LIMIT = Refusal(429, "link_limit_reached")

LINK_NOT_FOUND = Refusal(404, "link_not_found")
LINK_EXPIRED = Refusal(410, "link_expired")
LINK_REPLACED = Refusal(410, "link_replaced")
LINK_USED = Refusal(409, "link_used")
APPROVE_FROM_INVALID = Refusal(422, "approve_from_invalid")

State = Literal["pending", "approved", "approved_from", "rejected", "expired"]
Decision = Literal["approve", "approve_from", "reject"]
# limited: no link was sent, because the host got too many. cancelled: the host was changed.
SmsStatus = Literal["queued", "sent", "failed", "limited", "cancelled"]

_DECISIONS: dict[Decision, tuple[State, str]] = {
    "approve": ("approved", "approval.approved_by_host"),
    "approve_from": ("approved_from", "approval.approved_for_later"),
    "reject": ("rejected", "approval.rejected_by_host"),
}
_LATEST_APPROVE_FROM = timedelta(hours=24)
# Overdue requests closed by one read, so that no read has to write an endless list.
_EXPIRE_AT_ONCE = 100
_SITE_NAME_IN_SMS = 30


@dataclass(frozen=True)
class LinkMessage:
    """A link to send once the transaction has committed. Never shown in a repr."""

    tenant_id: uuid.UUID
    link_id: uuid.UUID
    mobile: str = field(repr=False)
    site: str
    link: str = field(repr=False)


@dataclass(frozen=True)
class ApprovalStatus:
    """What the guard sees about one visit."""

    visit_id: uuid.UUID
    state: State | Literal["none"]
    host_id: uuid.UUID | None = None
    host_name: str | None = field(default=None, repr=False)
    approve_from: datetime | None = None
    note: str | None = field(default=None, repr=False)
    decided_at: datetime | None = None
    expires_at: datetime | None = None
    links_sent: int = 0
    last_sent_at: datetime | None = None
    sms_status: SmsStatus | None = None


@dataclass(frozen=True)
class ApprovalLine(ApprovalStatus):
    """One line of the list, with who is waiting."""

    visitor_name: str = field(default="", repr=False)
    visitor_company: str | None = field(default=None, repr=False)
    gate_name: str = ""
    requested_at: datetime | None = None


@dataclass(frozen=True)
class ApprovalPage:
    approvals: list[ApprovalLine]
    next_from: tuple[datetime, uuid.UUID] | None


@dataclass(frozen=True)
class ResentLink:
    """Also stored for retries, so it holds ids, codes and times only."""

    visit_id: uuid.UUID
    state: State
    expires_at: datetime
    links_sent: int


_resent_link = TypeAdapter(ResentLink)


@dataclass(frozen=True)
class LinkView:
    """What the host sees before deciding. Never the mobile, and never another visit."""

    visitor_name: str = field(repr=False)
    visitor_company: str | None = field(repr=False)
    purpose: str = field(repr=False)
    site_name: str
    gate_name: str
    requested_at: datetime
    expires_at: datetime


@dataclass(frozen=True)
class Decided:
    state: State
    approve_from: datetime | None
    decided_at: datetime


def _audit(
    session: Session,
    visit: Visit,
    action: str,
    actor: Actor,
    **payload: Any,
) -> None:
    """Call it last: it holds the tenant's audit lock."""
    append_event(
        session,
        tenant_id=visit.tenant_id,
        actor_type=actor.type,
        actor_id=actor.id,
        action=action,
        entity_type="visit",
        entity_id=visit.id,
        site_id=visit.site_id,
        payload=payload,
    )


# Expiry. There is no job yet, so every read and every action closes what is overdue first.


def overdue(now: datetime) -> ColumnElement[bool]:
    return and_(VisitApproval.state == "pending", VisitApproval.expires_at <= now)


def expire(session: Session, now: datetime, *where: ColumnElement[bool]) -> list[Visit]:
    """Close overdue requests and return their visits, for audit_expired. Each one only once."""
    late = (
        select(VisitApproval.id)
        .where(overdue(now), *where)
        .order_by(VisitApproval.id)
        .limit(_EXPIRE_AT_ONCE)
        .with_for_update(skip_locked=True)
    )
    closed = session.scalars(
        update(VisitApproval)
        .where(VisitApproval.id.in_(late.scalar_subquery()), VisitApproval.state == "pending")
        .values(state="expired")
        .returning(VisitApproval.visit_id)
        .execution_options(synchronize_session=False)
    ).all()
    if not closed:
        return []
    return list(session.scalars(select(Visit).where(Visit.id.in_(closed)).order_by(Visit.id)))


def audit_expired(session: Session, visits: Iterable[Visit]) -> None:
    for visit in visits:
        _audit(
            session,
            visit,
            "approval.expired",
            SYSTEM,
            status_from="pending",
            status_to="expired",
        )


def _lock_approval(session: Session, approval_id: uuid.UUID) -> VisitApproval:
    return session.scalars(
        select(VisitApproval)
        .where(VisitApproval.id == approval_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one()


# Sending


def _host_got_too_many(session: Session, host: Host, now: datetime) -> bool:
    """Counts rows, one per send. The caller holds lock_host, so no other send slips past."""
    recent = session.scalar(
        select(func.count()).where(
            ApprovalLink.host_id == host.id, ApprovalLink.created_at > now - timedelta(hours=1)
        )
    )
    return (recent or 0) >= get_settings().approval_links_per_host_per_hour


def _new_link(
    session: Session, user: User, visit: Visit, approval: VisitApproval, host: Host, now: datetime
) -> LinkMessage:
    assert host.mobile is not None  # noqa: S101 - the callers check it
    token = new_link_token()
    link = ApprovalLink(
        id=uuid.uuid4(),
        tenant_id=user.tenant_id,
        created_at=now,
        approval_id=approval.id,
        host_id=host.id,
        created_by=user.id,
        token_hash=token_hash(token),
        sms_status="queued",
    )
    session.add(link)
    session.flush()
    site = session.scalars(select(Site.name).where(Site.id == visit.site_id)).one()
    return LinkMessage(
        tenant_id=user.tenant_id,
        link_id=link.id,
        mobile=host.mobile,
        site=site[:_SITE_NAME_IN_SMS],
        # After the #, so browsers never send the token to a server that would log it.
        link=f"{get_settings().approval_link_base_url.rstrip('/')}/#{token}",
    )


def request_approval(
    session: Session, user: User, visit: Visit, host: Host, now: datetime
) -> LinkMessage | None:
    """Ask the host about a new visit. With None no link was sent, and the guard can resend.

    The caller holds lock_host, has flushed the visit, and calls audit_link_sent at the end.
    """
    minutes = load_settings(session, user.tenant_id).approval_expiry_minutes
    approval = VisitApproval(
        id=uuid.uuid4(),
        tenant_id=user.tenant_id,
        created_at=now,
        visit_id=visit.id,
        host_id=host.id,
        state="pending",
        expires_at=now + timedelta(minutes=minutes),
    )
    session.add(approval)
    session.flush()
    if _host_got_too_many(session, host, now):
        return None
    return _new_link(session, user, visit, approval, host, now)


def audit_link_sent(session: Session, user: User, visit: Visit) -> None:
    """Written before the SMS goes out: it means issued, not delivered."""
    _audit(session, visit, "approval.link_sent", Actor("guard", user.id), host_id=visit.host_id)


def record_delivery(engine: Engine, message: LinkMessage, provider: str | None) -> None:
    """Keep whether a provider accepted the SMS, so the guard knows when to send again."""
    with tenant_session(message.tenant_id, engine=engine) as session:
        session.execute(
            update(ApprovalLink)
            .where(ApprovalLink.id == message.link_id, ApprovalLink.sms_status == "queued")
            .values(sms_status="sent" if provider else "failed", sms_provider=provider)
        )


def resend_link(
    engine: Engine, claims: AccessClaims, visit_id: uuid.UUID, *, key: str, request_hash: bytes
) -> tuple[ResentLink, LinkMessage | None] | Refusal:
    """Send a new link and stop the old one. Also after the request expired."""
    with tenant_session(claims.tenant_id, engine=engine) as session:
        user = lock_signed_in_guard(session, claims)
        if user is None:
            return SESSION_ENDED
        stored = find_response(session, user, key, request_hash, utcnow())
        if isinstance(stored, Refusal):
            return stored
        if stored is not None:
            return _resent_link.validate_python(stored), None
        visit = _site_visit(session, user, visit_id)
        if visit is None:
            return VISIT_NOT_FOUND
        found = session.execute(
            select(VisitApproval.id, VisitApproval.host_id).where(
                VisitApproval.visit_id == visit_id
            )
        ).one_or_none()
        if found is None:
            return NOT_REQUESTED
        lock_host(session, claims.tenant_id, found.host_id)
        _lock_approval(session, found.id)
        # Only now, because waiting for a lock takes time.
        now = utcnow()
        expired = expire(session, now, VisitApproval.id == found.id)
        result = _replace_link(session, user, visit, found.id, now)
        if isinstance(result, Refusal):
            audit_expired(session, expired)
            return result
        resent, message = result
        response = _resent_link.dump_python(resent, mode="json")
        store_response(session, user, key, request_hash, response, now)
        session.flush()
        audit_expired(session, expired)
        _audit(
            session,
            visit,
            "approval.link_resent",
            Actor("guard", user.id),
            host_id=found.host_id,
            attempt=resent.links_sent,
        )
        return resent, message


def _replace_link(
    session: Session, user: User, visit: Visit, approval_id: uuid.UUID, now: datetime
) -> tuple[ResentLink, LinkMessage] | Refusal:
    settings = get_settings()
    approval = _lock_approval(session, approval_id)
    if approval.state not in ("pending", "expired"):
        return ALREADY_DECIDED
    if visit.status != "checked_in":
        return VISIT_NOT_OPEN
    host = find_host(session, approval.host_id, visit.site_id)
    if host is None or host.mobile is None:
        return HOST_NOT_FOUND
    sent, last = session.execute(
        select(func.count(), func.max(ApprovalLink.created_at)).where(
            ApprovalLink.approval_id == approval_id
        )
    ).one()
    if sent >= settings.approval_links_per_visit or _host_got_too_many(session, host, now):
        return LINK_LIMIT
    if last is not None and now - last < timedelta(seconds=settings.approval_resend_after_seconds):
        return RESEND_TOO_SOON

    session.execute(
        update(ApprovalLink)
        .where(
            ApprovalLink.approval_id == approval_id,
            ApprovalLink.replaced_at.is_(None),
            ApprovalLink.used_at.is_(None),
        )
        .values(replaced_at=now)
    )
    message = _new_link(session, user, visit, approval, host, now)
    minutes = load_settings(session, user.tenant_id).approval_expiry_minutes
    approval.state = "pending"
    approval.expires_at = now + timedelta(minutes=minutes)
    session.flush()
    return ResentLink(visit.id, "pending", approval.expires_at, sent + 1), message


# What the guard reads


def _site_visit(session: Session, user: User, visit_id: uuid.UUID) -> Visit | None:
    return session.scalars(
        select(Visit).where(Visit.id == visit_id, Visit.site_id == user.site_id)
    ).one_or_none()


def _links(
    session: Session, approval_ids: list[uuid.UUID]
) -> dict[uuid.UUID, tuple[int, ApprovalLink]]:
    """How many links each request had, and the newest one."""
    found: dict[uuid.UUID, tuple[int, ApprovalLink]] = {}
    for link in session.scalars(
        select(ApprovalLink)
        .where(ApprovalLink.approval_id.in_(approval_ids))
        .order_by(ApprovalLink.created_at, ApprovalLink.id)
    ):
        count, _ = found.get(link.approval_id, (0, link))
        found[link.approval_id] = (count + 1, link)
    return found


def _status(
    approval: VisitApproval,
    host_name: str,
    links: dict[uuid.UUID, tuple[int, ApprovalLink]],
    now: datetime,
) -> dict[str, Any]:
    count, last = links.get(approval.id, (0, None))
    sms_status = "limited" if last is None else "cancelled" if last.replaced_at else last.sms_status
    # One that another request is closing at this moment is overdue as well.
    late = approval.state == "pending" and approval.expires_at <= now
    return {
        "visit_id": approval.visit_id,
        "state": "expired" if late else approval.state,
        "host_id": approval.host_id,
        "host_name": host_name,
        "approve_from": approval.approve_from,
        "note": approval.note,
        "decided_at": approval.decided_at,
        "expires_at": approval.expires_at,
        "links_sent": count,
        "last_sent_at": last.created_at if last else None,
        "sms_status": sms_status,
    }


def approval_status(
    engine: Engine, claims: AccessClaims, visit_id: uuid.UUID
) -> ApprovalStatus | Refusal:
    now = utcnow()
    with tenant_session(claims.tenant_id, engine=engine) as session:
        user = signed_in_guard(session, claims)
        if user is None:
            return SESSION_ENDED
        if _site_visit(session, user, visit_id) is None:
            return VISIT_NOT_FOUND
        audit_expired(session, expire(session, now, VisitApproval.visit_id == visit_id))
        found = session.execute(
            select(VisitApproval, Host.name)
            .join(Host, Host.id == VisitApproval.host_id)
            .where(VisitApproval.visit_id == visit_id)
        ).one_or_none()
        if found is None:
            return ApprovalStatus(visit_id=visit_id, state="none")
        approval, host_name = found
        links = _links(session, [approval.id])
        return ApprovalStatus(**_status(approval, host_name, links, now))


def list_approvals(
    engine: Engine,
    claims: AccessClaims,
    *,
    state: State,
    start: tuple[datetime, uuid.UUID] | None,
    limit: int,
) -> ApprovalPage | Refusal:
    """The requests in one state for visitors still inside the guard's site, newest first."""
    now = utcnow()
    with tenant_session(claims.tenant_id, engine=engine) as session:
        user = signed_in_guard(session, claims)
        if user is None:
            return SESSION_ENDED
        # Also for visitors who have left, so that their requests do not stay open for ever.
        here = select(Visit.id).where(Visit.site_id == user.site_id).scalar_subquery()
        audit_expired(session, expire(session, now, VisitApproval.visit_id.in_(here)))

        in_state = VisitApproval.state == state
        if state == "pending":
            in_state = and_(in_state, VisitApproval.expires_at > now)
        elif state == "expired":
            in_state = or_(in_state, overdue(now))
        query = (
            select(VisitApproval, Host.name, Visit, Gate.name)
            .join(Host, Host.id == VisitApproval.host_id)
            .join(Visit, Visit.id == VisitApproval.visit_id)
            .join(Gate, Gate.id == Visit.gate_id)
            .where(Visit.site_id == user.site_id, Visit.status == "checked_in", in_state)
            .order_by(VisitApproval.created_at.desc(), VisitApproval.id.desc())
        )
        if start is not None:
            query = query.where(
                tuple_(VisitApproval.created_at, VisitApproval.id) <= tuple_(*start)
            )
        # One more than asked for, to know where the next page starts.
        rows = session.execute(query.limit(limit + 1)).all()
        links = _links(session, [approval.id for approval, *_ in rows])
        lines = [
            ApprovalLine(
                **_status(approval, host_name, links, now),
                visitor_name=visit.visitor_name,
                visitor_company=visit.visitor_company,
                gate_name=gate_name,
                requested_at=approval.created_at,
            )
            for approval, host_name, visit, gate_name in rows[:limit]
        ]
        after = rows[limit][0] if len(rows) > limit else None
        return ApprovalPage(lines, (after.created_at, after.id) if after else None)


# What the host does


@dataclass(frozen=True)
class _OpenLink:
    link: ApprovalLink
    approval: VisitApproval
    visit: Visit


def _open_link(session: Session, hashed: bytes) -> _OpenLink | Refusal:
    """The link with its request, locked, if the host can still answer through it."""
    by_hash = select(ApprovalLink).where(ApprovalLink.token_hash == hashed)
    link = session.scalars(by_hash).one_or_none()
    if link is None:
        return LINK_NOT_FOUND
    approval = _lock_approval(session, link.approval_id)
    # Again under the lock: it may have been used or replaced while waiting.
    link = session.scalars(
        by_hash.with_for_update().execution_options(populate_existing=True)
    ).one()
    if link.used_at is not None:
        # The host's own earlier answer, in case the first reply was lost on the way.
        details = {
            "state": approval.state,
            "approve_from": approval.approve_from,
            "decided_at": approval.decided_at,
        }
        return Refusal(LINK_USED.status, LINK_USED.code, details=details)
    if link.replaced_at is not None:
        return LINK_REPLACED
    visit = session.scalars(select(Visit).where(Visit.id == approval.visit_id)).one()
    expired = expire(session, utcnow(), VisitApproval.id == approval.id)
    if expired or approval.state != "pending":
        audit_expired(session, expired)
        return LINK_EXPIRED
    if visit.status != "checked_in":
        return VISIT_NOT_OPEN
    return _OpenLink(link, approval, visit)


def view_link(engine: Engine, token: str) -> LinkView | Refusal:
    """What a link is about. Looking does not use it up, so an SMS app's preview is harmless."""
    hashed = token_hash(token)
    tenant_id = resolve_link_tenant(hashed, engine=engine)
    if tenant_id is None:
        return LINK_NOT_FOUND
    with tenant_session(tenant_id, engine=engine) as session:
        found = _open_link(session, hashed)
        if isinstance(found, Refusal):
            return found
        visit = found.visit
        site_name, gate_name = session.execute(
            select(Site.name, Gate.name)
            .join(Gate, Gate.site_id == Site.id)
            .where(Gate.id == visit.gate_id)
        ).one()
        return LinkView(
            visitor_name=visit.visitor_name,
            visitor_company=visit.visitor_company,
            purpose=visit.purpose,
            site_name=site_name,
            gate_name=gate_name,
            requested_at=found.approval.created_at,
            expires_at=found.approval.expires_at,
        )


def decide(
    engine: Engine,
    token: str,
    *,
    decision: Decision,
    approve_from: datetime | None,
    note: str | None,
) -> Decided | Refusal:
    """Record the host's answer. One link takes one decision."""
    hashed = token_hash(token)
    tenant_id = resolve_link_tenant(hashed, engine=engine)
    if tenant_id is None:
        return LINK_NOT_FOUND
    with tenant_session(tenant_id, engine=engine) as session:
        found = _open_link(session, hashed)
        if isinstance(found, Refusal):
            return found
        now = utcnow()
        if approve_from is not None and not now < approve_from <= now + _LATEST_APPROVE_FROM:
            return APPROVE_FROM_INVALID
        state, action = _DECISIONS[decision]
        moved = session.scalar(
            update(VisitApproval)
            .where(VisitApproval.id == found.approval.id, VisitApproval.state == "pending")
            .values(state=state, approve_from=approve_from, note=note, decided_at=now)
            .returning(VisitApproval.id)
            .execution_options(synchronize_session=False)
        )
        if moved is None:
            return LINK_USED
        found.link.used_at = now
        session.flush()
        _audit(
            session,
            found.visit,
            action,
            Actor("host_link", found.link.host_id),
            host_id=found.link.host_id,
            status_from="pending",
            status_to=state,
        )
        return Decided(state=state, approve_from=approve_from, decided_at=now)
