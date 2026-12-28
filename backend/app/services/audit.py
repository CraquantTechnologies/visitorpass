"""Append-only, per-tenant hash-chained audit trail (docs/decisions/0006).

Hash recipe (version 1). Changing any detail breaks every existing chain.

    hash = SHA-256(prev_hash || canonical)

    prev_hash  the 32-byte hash of the tenant's previous event; 32 zero bytes for seq 1.
    canonical  UTF-8 bytes of a JSON object with exactly these keys:
                 tenant_id, seq, occurred_at, actor_type, actor_id, action,
                 entity_type, entity_id, site_id, payload
               encoded with sorted keys, no whitespace (separators "," and ":"), and non-ASCII
               characters written as is (ensure_ascii=False). Python:
                 json.dumps(obj, sort_keys=True, separators=(",", ":"),
                            ensure_ascii=False).encode("utf-8")
    values     UUIDs as lowercase hyphenated strings or null; seq as an integer;
               occurred_at in UTC as YYYY-MM-DDTHH:MM:SS.ffffffZ (always six digits);
               payload as the JSON object stored in the row (flat; strings, integers
               and booleans only).

The row's own id is not hashed: it comes from gen_random_uuid() at insert, and
(tenant_id, seq) already identifies the event. The known-answer test in
tests/test_audit_chain.py pins this recipe.
"""

import hashlib
import json
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, Literal

from sqlalchemy import func, insert, select, text
from sqlalchemy.orm import Session

from app.models import AuditEvent

ZERO_HASH = bytes(32)

# Key for pg_advisory_xact_lock(namespace, hashtext(tenant_id)). Two tenants whose ids hash
# to the same value only wait for each other; (tenant_id, seq) stays unique either way.
AUDIT_LOCK_NAMESPACE = 0x41554454  # "AUDT"

ACTOR_TYPES = frozenset({"guard", "admin", "host_link", "system"})
# Matches the CHECK constraints on audit_events.action and entity_type.
_NAME_RE = re.compile(r"[a-z][a-z0-9_.]{0,63}")
_CODE_RE = re.compile(r"[a-z0-9_.]{1,64}")
_MAX_COUNT = 2**53

PayloadKind = Literal["id", "code", "setting_value", "count", "date"]

# Audit rows outlive visit data (up to 3 years against 180 days), so the payload holds only
# ids and codes, never personal data. A new key is added by a pull request with a one-line
# note on why it is needed.
ALLOWED_PAYLOAD_KEYS: dict[str, PayloadKind] = {
    # ids
    "visit_id": "id",
    "visitor_id": "id",
    "host_id": "id",
    "user_id": "id",
    "shift_id": "id",
    "gate_id": "id",
    "device_id": "id",
    # the site a host or guard was moved from and to
    "old_site_id": "id",
    "new_site_id": "id",
    # codes
    "reason_code": "code",
    "method": "code",
    "status_from": "code",
    "status_to": "code",
    "otp_status": "code",
    "check_out_method": "code",
    "ended_how": "code",
    "setting": "code",
    "result": "code",
    # which field of a host or guard changed; the name, mobile and email themselves are never stored
    "field": "code",
    # which photo of a visit was looked at: entry or exit
    "photo": "code",
    # old and new value of a setting: a boolean, an integer or a code
    "old_value": "setting_value",
    "new_value": "setting_value",
    # counts
    "attempt": "count",
    "visits_purged": "count",
    "photos_purged": "count",
    "visitors_purged": "count",
    "rows_exported": "count",
    # what a verification of this trail covered, and the first broken event if there was one
    "events_checked": "count",
    "broken_seq": "count",
    # the days an export covers, because they show what left the system
    "date_from": "date",
    "date_to": "date",
}

PayloadValue = str | int | bool


class AuditError(Exception):
    """The audit event cannot be written as asked."""


class AuditPayloadError(AuditError, ValueError):
    """The payload holds a key or value that is not allowed."""


@dataclass(frozen=True)
class AppendedEvent:
    id: uuid.UUID
    seq: int
    hash: bytes


def validate_payload(payload: dict[str, Any]) -> dict[str, PayloadValue]:
    """Return the payload with ids normalised, or raise AuditPayloadError."""
    if not isinstance(payload, dict):
        raise AuditPayloadError("audit payload must be a dict")
    clean: dict[str, PayloadValue] = {}
    for key, value in payload.items():
        kind = ALLOWED_PAYLOAD_KEYS.get(key)
        if kind is None:
            raise AuditPayloadError(
                f"audit payload key {key!r} is not allowed; payloads hold only ids and codes "
                "(see ALLOWED_PAYLOAD_KEYS in app/services/audit.py)"
            )
        clean[key] = _validate_value(key, kind, value)
    return clean


def _validate_value(key: str, kind: PayloadKind, value: Any) -> PayloadValue:
    if kind == "id":
        if isinstance(value, uuid.UUID):
            return str(value)
        if isinstance(value, str):
            try:
                return str(uuid.UUID(value))
            except ValueError:
                pass
        raise AuditPayloadError(f"audit payload key {key!r} must be a UUID")
    if kind == "date":
        # A datetime is a date too, but says more than the day.
        if isinstance(value, date) and not isinstance(value, datetime):
            return value.isoformat()
        raise AuditPayloadError(f"audit payload key {key!r} must be a date")
    if kind == "count":
        if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= _MAX_COUNT:
            return value
        raise AuditPayloadError(f"audit payload key {key!r} must be a non-negative integer")
    if kind == "setting_value" and (
        isinstance(value, bool) or (isinstance(value, int) and abs(value) <= _MAX_COUNT)
    ):
        return value
    # "code", or a setting value given as a code
    if isinstance(value, str) and _CODE_RE.fullmatch(value):
        return value
    raise AuditPayloadError(
        f"audit payload key {key!r} must be a code (lowercase letters, digits, '_' and '.', "
        "at most 64 characters)"
    )


def format_timestamp(value: datetime) -> str:
    if value.tzinfo is None:
        raise AuditError("audit timestamps must be timezone-aware")
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _uuid_or_none(value: uuid.UUID | None) -> str | None:
    return None if value is None else str(value)


def canonical_event(
    *,
    tenant_id: uuid.UUID,
    seq: int,
    occurred_at: datetime,
    actor_type: str,
    actor_id: uuid.UUID | None,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID | None,
    site_id: uuid.UUID | None,
    payload: dict[str, Any],
) -> bytes:
    """The canonical encoding from the module docstring."""
    obj = {
        "tenant_id": str(tenant_id),
        "seq": seq,
        "occurred_at": format_timestamp(occurred_at),
        "actor_type": actor_type,
        "actor_id": _uuid_or_none(actor_id),
        "action": action,
        "entity_type": entity_type,
        "entity_id": _uuid_or_none(entity_id),
        "site_id": _uuid_or_none(site_id),
        "payload": payload,
    }
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def compute_hash(prev_hash: bytes, canonical: bytes) -> bytes:
    if len(prev_hash) != 32:
        raise AuditError("prev_hash must be 32 bytes")
    return hashlib.sha256(prev_hash + canonical).digest()


def _check_session_tenant(session: Session, tenant_id: uuid.UUID) -> None:
    current = session.execute(text("SELECT current_setting('app.tenant_id', true)")).scalar()
    if current != str(tenant_id):
        raise AuditError("tenant_id does not match the session's tenant; use tenant_session")


def append_event(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_type: str,
    actor_id: uuid.UUID | None,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID | None,
    site_id: uuid.UUID | None = None,
    payload: dict[str, Any] | None = None,
) -> AppendedEvent:
    """Append one event to the tenant's chain inside the caller's transaction.

    Call it in the same tenant_session as the change it records, so both commit or neither.
    It takes a per-tenant advisory lock that is held until that transaction ends.
    """
    if actor_type not in ACTOR_TYPES:
        raise AuditError(f"unknown actor_type {actor_type!r}")
    for name, value in (("action", action), ("entity_type", entity_type)):
        if not _NAME_RE.fullmatch(value):
            raise AuditError(f"{name} {value!r} is not a valid code")
    clean_payload = validate_payload(payload or {})

    _check_session_tenant(session, tenant_id)
    # Under REPEATABLE READ or SERIALIZABLE the snapshot is older than the lock, so the
    # last event read below could be stale and the chain would fork.
    isolation = session.execute(text("SELECT current_setting('transaction_isolation')")).scalar()
    if isolation != "read committed":
        raise AuditError(f"append_event needs READ COMMITTED, not {isolation}")

    session.execute(
        select(func.pg_advisory_xact_lock(AUDIT_LOCK_NAMESPACE, func.hashtext(str(tenant_id))))
    )
    last = session.execute(
        select(AuditEvent.seq, AuditEvent.hash)
        .where(AuditEvent.tenant_id == tenant_id)
        .order_by(AuditEvent.seq.desc())
        .limit(1)
    ).first()
    seq, prev_hash = (1, ZERO_HASH) if last is None else (last.seq + 1, bytes(last.hash))

    # Microseconds match timestamptz precision, so the stored value hashes the same.
    occurred_at = datetime.now(UTC)
    fields: dict[str, Any] = {
        "tenant_id": tenant_id,
        "seq": seq,
        "occurred_at": occurred_at,
        "actor_type": actor_type,
        "actor_id": actor_id,
        "action": action,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "site_id": site_id,
        "payload": clean_payload,
    }
    event_hash = compute_hash(prev_hash, canonical_event(**fields))
    event_id = session.execute(
        insert(AuditEvent)
        .values(**fields, prev_hash=prev_hash, hash=event_hash)
        .returning(AuditEvent.id)
    ).scalar_one()
    return AppendedEvent(id=event_id, seq=seq, hash=event_hash)


Problem = Literal["missing", "link", "content"]


@dataclass(frozen=True)
class ChainCheck:
    """How far the chain is intact, and what is wrong with the event after that, if anything."""

    next_seq: int
    # The hash of the event before next_seq.
    prev_hash: bytes
    # missing: a gap; link: prev_hash is not the previous event's hash; content: the hash does
    # not match the event.
    problem: Problem | None = None


def last_seq(session: Session, tenant_id: uuid.UUID) -> int:
    """The number of the tenant's newest event, or 0."""
    seq = session.scalar(select(func.max(AuditEvent.seq)).where(AuditEvent.tenant_id == tenant_id))
    return seq or 0


def check_events(
    session: Session, tenant_id: uuid.UUID, *, start: ChainCheck, until: int, limit: int
) -> ChainCheck:
    """Recompute at most limit events, from start up to and including number until.

    A plain read without any lock. Appending holds the tenant's lock until it commits, so once
    event until is visible, every event before it is too, and a gap is a real one.
    """
    _check_session_tenant(session, tenant_id)
    last = min(until, start.next_seq + limit - 1)
    # Plain rows, not ORM objects, so the session's identity map can never serve stale values.
    table = AuditEvent.__table__
    rows = session.execute(
        select(table)
        .where(table.c.tenant_id == tenant_id, table.c.seq.between(start.next_seq, last))
        .order_by(table.c.seq)
        .execution_options(yield_per=1000)
    )
    seq, prev_hash = start.next_seq, start.prev_hash
    for row in rows:
        if row.seq != seq:
            return ChainCheck(seq, prev_hash, "missing")
        if bytes(row.prev_hash) != prev_hash:
            return ChainCheck(seq, prev_hash, "link")
        recomputed = compute_hash(
            prev_hash,
            canonical_event(
                tenant_id=row.tenant_id,
                seq=row.seq,
                occurred_at=row.occurred_at,
                actor_type=row.actor_type,
                actor_id=row.actor_id,
                action=row.action,
                entity_type=row.entity_type,
                entity_id=row.entity_id,
                site_id=row.site_id,
                payload=row.payload,
            ),
        )
        if recomputed != bytes(row.hash):
            return ChainCheck(seq, prev_hash, "content")
        seq, prev_hash = seq + 1, recomputed
    return ChainCheck(seq, prev_hash, "missing" if seq <= last else None)


CHAIN_START = ChainCheck(1, ZERO_HASH)


def verify_chain(session: Session, tenant_id: uuid.UUID) -> int | None:
    """Recompute the tenant's whole chain. Return None if intact, or the first broken seq.

    A seq is broken if it is missing (a gap), if its prev_hash is not the previous event's
    hash, or if its hash does not match its content.
    """
    until = last_seq(session, tenant_id)
    check = check_events(session, tenant_id, start=CHAIN_START, until=until, limit=max(until, 1))
    return check.next_seq if check.problem else None
