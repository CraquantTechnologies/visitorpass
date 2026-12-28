"""The admin's audit trail: list, CSV and verification of the chain (docs/decisions/0015).

Audit rows hold only ids and codes. The names of who acted are looked up while reading.
"""

import json
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Literal

from sqlalchemy import ColumnElement, Engine, Row, Select, and_, cast, func, or_, select, tuple_
from sqlalchemy.dialects.postgresql import JSONPATH
from sqlalchemy.orm import Session

from app.csv_export import EXPORT_BUSY, CsvFile, csv_of_query, export_slot
from app.db import tenant_session
from app.errors import Refusal
from app.india_time import day_range, local_text, zone_label
from app.models import AuditEvent, Host, Site, User
from app.security import (
    AccessClaims,
    AuditPositionClaims,
    decode_token,
    new_audit_position,
)
from app.services.audit import (
    CHAIN_START,
    ChainCheck,
    Problem,
    append_event,
    check_events,
    format_timestamp,
    last_seq,
)

ActorType = Literal["guard", "admin", "host_link", "system"]

# Events of one verification request. Recomputing hashes slows down the gate's requests in the
# same process, so the screen also pauses after each one, for as long as it took.
VERIFY_AT_ONCE = 5_000

AUDIT_POSITION_INVALID = Refusal(422, "audit_position_invalid")

_ENTITY = "audit_trail"
_by_user = AuditEvent.actor_type.in_(("guard", "admin"))
_by_host = AuditEvent.actor_type == "host_link"


@dataclass(frozen=True)
class AuditFilter:
    date_from: date
    date_to: date
    site_id: uuid.UUID | None = None
    action: str | None = None
    entity_type: str | None = None
    actor_type: ActorType | None = None
    actor_id: uuid.UUID | None = None
    # Part of a person's name, or a full id: never log or audit it.
    search: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class AuditLine:
    seq: int
    occurred_at: datetime
    site_name: str | None
    actor_type: str
    actor_name: str | None = field(repr=False)
    action: str
    entity_type: str
    entity_id: uuid.UUID | None
    payload: dict[str, Any]


@dataclass(frozen=True)
class AuditPage:
    events: list[AuditLine]
    next_from: tuple[datetime, int] | None


@dataclass(frozen=True)
class Verification:
    """The result of one step. The run is over when done is true."""

    # The newest event found intact, and the last one of this run.
    checked_to: int
    until: int
    done: bool
    # The first broken event. Nothing after it was checked.
    broken_seq: int | None
    problem: Problem | None
    # Send it with the next request.
    position: str | None


# Shared with the register


def events_with_actors(*columns: Any) -> Select[Any]:
    """Audit events with the name that the guard, admin or host has today."""
    query: Select[Any] = (
        select(*columns, func.coalesce(User.name, Host.name).label("actor_name"))
        .select_from(AuditEvent)
        .outerjoin(User, and_(User.id == AuditEvent.actor_id, _by_user))
        .outerjoin(Host, and_(Host.id == AuditEvent.actor_id, _by_host))
    )
    return query


def audit_by_admin(
    session: Session,
    claims: AccessClaims,
    action: str,
    entity: tuple[str, uuid.UUID | None],
    site_id: uuid.UUID | None = None,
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


# The list


def _found_by(search: str) -> ColumnElement[bool]:
    try:
        wanted = uuid.UUID(search)
    except ValueError:
        users = select(User.id).where(User.name.icontains(search, autoescape=True))
        hosts = select(Host.id).where(Host.name.icontains(search, autoescape=True))
        return or_(
            and_(_by_user, AuditEvent.actor_id.in_(users)),
            and_(_by_host, AuditEvent.actor_id.in_(hosts)),
        )
    # What the event is about, who acted, or an id in its details, such as a gate's.
    return or_(
        AuditEvent.entity_id == wanted,
        AuditEvent.actor_id == wanted,
        func.jsonb_path_exists(
            AuditEvent.payload,
            cast("$.* ? (@ == $id)", JSONPATH),
            func.jsonb_build_object("id", str(wanted)),
        ),
    )


def _wanted_events(wanted: AuditFilter) -> Select[Any]:
    """Newest first."""
    start, end = day_range(wanted.date_from, wanted.date_to)
    query = (
        events_with_actors(AuditEvent, Site.name.label("site_name"))
        .outerjoin(Site, Site.id == AuditEvent.site_id)
        .where(AuditEvent.occurred_at >= start, AuditEvent.occurred_at < end)
        .order_by(AuditEvent.occurred_at.desc(), AuditEvent.seq.desc())
    )
    for column, value in (
        (AuditEvent.site_id, wanted.site_id),
        (AuditEvent.action, wanted.action),
        (AuditEvent.entity_type, wanted.entity_type),
        (AuditEvent.actor_type, wanted.actor_type),
        (AuditEvent.actor_id, wanted.actor_id),
    ):
        if value is not None:
            query = query.where(column == value)
    return query.where(_found_by(wanted.search)) if wanted.search else query


def search_events(
    engine: Engine,
    tenant_id: uuid.UUID,
    wanted: AuditFilter,
    *,
    start: tuple[datetime, int] | None,
    limit: int,
) -> AuditPage:
    query = _wanted_events(wanted)
    if start is not None:
        query = query.where(tuple_(AuditEvent.occurred_at, AuditEvent.seq) <= tuple_(*start))
    with tenant_session(tenant_id, engine=engine) as session:
        # One more than asked for, to know where the next page starts.
        rows = session.execute(query.limit(limit + 1)).all()
        lines = [
            AuditLine(
                seq=row.AuditEvent.seq,
                occurred_at=row.AuditEvent.occurred_at,
                site_name=row.site_name,
                actor_type=row.AuditEvent.actor_type,
                actor_name=row.actor_name,
                action=row.AuditEvent.action,
                entity_type=row.AuditEvent.entity_type,
                entity_id=row.AuditEvent.entity_id,
                payload=row.AuditEvent.payload,
            )
            for row in rows
        ]
    after = lines[limit] if len(lines) > limit else None
    return AuditPage(lines[:limit], (after.occurred_at, after.seq) if after else None)


# The CSV


def _header() -> list[str]:
    return [
        *("Number", f"Time ({zone_label()})", "Exact time (UTC)", "Site"),
        *("Actor type", "Actor name", "Action", "Entity type", "Entity ID", "Details"),
        *("Previous hash", "Hash"),
    ]


def _csv_row(row: Row[Any]) -> list[object]:
    event: AuditEvent = row.AuditEvent
    return [
        *(event.seq, local_text(event.occurred_at), format_timestamp(event.occurred_at)),
        *(row.site_name, event.actor_type, row.actor_name),
        *(event.action, event.entity_type, event.entity_id),
        json.dumps(event.payload, sort_keys=True, ensure_ascii=False),
        *(event.prev_hash.hex(), event.hash.hex()),
    ]


def export_events(engine: Engine, claims: AccessClaims, wanted: AuditFilter) -> CsvFile | Refusal:
    """The same events as the list, all pages at once. The export itself is audited."""
    with export_slot() as free:
        if not free:
            return EXPORT_BUSY
        with tenant_session(claims.tenant_id, engine=engine) as session:
            built = csv_of_query(session, _wanted_events(wanted), _header(), _csv_row)
            if isinstance(built, Refusal):
                return built
            data, count = built
            # An unknown site matches no event, and the audit trail refuses its id.
            site_id = session.scalar(select(Site.id).where(Site.id == wanted.site_id))
            audit_by_admin(
                session,
                claims,
                "export.csv",
                (_ENTITY, None),
                site_id,
                rows_exported=count,
                date_from=wanted.date_from,
                date_to=wanted.date_to,
            )
        return CsvFile(f"audit-{wanted.date_from}-to-{wanted.date_to}.csv", data)


# Verification


def verify_step(
    engine: Engine, claims: AccessClaims, position: str | None
) -> Verification | Refusal:
    """Check the next events of the chain, from the first one or from an earlier step's position.

    The check only reads and takes no lock, so inserts go on meanwhile. The end is fixed when a
    run starts, so a run always ends. Its result is audited afterwards, in a transaction of its
    own, so that the tenant's audit lock is never held while hashing.
    """
    begun: AuditPositionClaims | None = None
    if position is not None:
        begun = decode_token(AuditPositionClaims, position)
        if begun is None or (begun.tenant_id, begun.user_id) != (claims.tenant_id, claims.user_id):
            return AUDIT_POSITION_INVALID
    with tenant_session(claims.tenant_id, engine=engine) as session:
        if begun is None:
            start, until = CHAIN_START, last_seq(session, claims.tenant_id)
        else:
            start, until = ChainCheck(begun.next_seq, bytes.fromhex(begun.prev_hash)), begun.until
        check = check_events(
            session, claims.tenant_id, start=start, until=until, limit=VERIFY_AT_ONCE
        )
    checked_to = check.next_seq - 1
    broken_seq = check.next_seq if check.problem else None
    done = check.problem is not None or checked_to >= until
    if done:
        found: dict[str, Any] = {} if broken_seq is None else {"broken_seq": broken_seq}
        with tenant_session(claims.tenant_id, engine=engine) as session:
            audit_by_admin(
                session,
                claims,
                "audit.verified",
                (_ENTITY, None),
                result="broken" if check.problem else "ok",
                events_checked=checked_to,
                **found,
            )
    return Verification(
        checked_to=checked_to,
        until=until,
        done=done,
        broken_seq=broken_seq,
        problem=check.problem,
        position=None
        if done
        else new_audit_position(
            AuditPositionClaims(
                tenant_id=claims.tenant_id,
                user_id=claims.user_id,
                next_seq=check.next_seq,
                prev_hash=check.prev_hash.hex(),
                until=until,
            )
        ),
    )
