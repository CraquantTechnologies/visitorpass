"""Audit chain: recipe, append, verify, tamper detection, append-only rules, concurrency."""

import threading
import uuid
from datetime import UTC, date, datetime, timedelta, timezone
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import ProgrammingError

from app.db import tenant_session
from app.services.audit import (
    ZERO_HASH,
    AuditError,
    AuditPayloadError,
    append_event,
    canonical_event,
    compute_hash,
    verify_chain,
)
from tests.helpers import TenantRef

IST = timezone(timedelta(hours=5, minutes=30))


def _append(engine: Engine, tenant: TenantRef, **overrides: Any) -> int:
    fields: dict[str, Any] = {
        "actor_type": "guard",
        "actor_id": uuid.uuid4(),
        "action": "visit.checked_in",
        "entity_type": "visit",
        "entity_id": uuid.uuid4(),
        "site_id": tenant.site_id,
        "payload": {"method": "mobile_lookup", "otp_status": "not_required"},
    }
    fields.update(overrides)
    with tenant_session(tenant.tenant_id, engine=engine) as session:
        return append_event(session, tenant_id=tenant.tenant_id, **fields).seq


def _verify(engine: Engine, tenant: TenantRef) -> int | None:
    with tenant_session(tenant.tenant_id, engine=engine) as session:
        return verify_chain(session, tenant.tenant_id)


def _count(engine: Engine, tenant: TenantRef) -> int:
    with tenant_session(tenant.tenant_id, engine=engine) as session:
        return int(session.execute(text("SELECT count(*) FROM audit_events")).scalar_one())


def _tamper(owner_engine: Engine, tenant: TenantRef, sql: str, seq: int, **params: Any) -> None:
    """What an attacker with the owner role could do: switch off the guard trigger and edit."""
    trigger = "audit_events_no_update_delete"
    with tenant_session(tenant.tenant_id, engine=owner_engine) as session:
        session.execute(text(f"ALTER TABLE audit_events DISABLE TRIGGER {trigger}"))
        session.execute(text(sql), {"seq": seq, "t": tenant.tenant_id, **params})
        session.execute(text(f"ALTER TABLE audit_events ENABLE TRIGGER {trigger}"))


# Known answer: fixed inputs must always give this canonical encoding and this hash.
KNOWN_CANONICAL = (
    b'{"action":"visit.checked_in",'
    b'"actor_id":"22222222-2222-4222-8222-222222222222",'
    b'"actor_type":"guard",'
    b'"entity_id":"33333333-3333-4333-8333-333333333333",'
    b'"entity_type":"visit",'
    b'"occurred_at":"2026-12-22T04:30:00.123456Z",'
    b'"payload":{"gate_id":"55555555-5555-4555-8555-555555555555",'
    b'"method":"mobile_lookup","otp_status":"not_required"},'
    b'"seq":1,'
    b'"site_id":"44444444-4444-4444-8444-444444444444",'
    b'"tenant_id":"11111111-1111-4111-8111-111111111111"}'
)
KNOWN_HASH = "e6ee2df121ac68c1f143b0a02e70a668962aa1c5aa8e677cd70c081b0583ffde"


def test_known_answer_hash() -> None:
    canonical = canonical_event(
        tenant_id=uuid.UUID("11111111-1111-4111-8111-111111111111"),
        seq=1,
        # 10:00 in India is 04:30 UTC: the encoding must convert to UTC.
        occurred_at=datetime(2026, 12, 22, 10, 0, 0, 123456, tzinfo=IST),
        actor_type="guard",
        actor_id=uuid.UUID("22222222-2222-4222-8222-222222222222"),
        action="visit.checked_in",
        entity_type="visit",
        entity_id=uuid.UUID("33333333-3333-4333-8333-333333333333"),
        site_id=uuid.UUID("44444444-4444-4444-8444-444444444444"),
        payload={
            "otp_status": "not_required",
            "method": "mobile_lookup",
            "gate_id": "55555555-5555-4555-8555-555555555555",
        },
    )
    assert canonical == KNOWN_CANONICAL
    assert compute_hash(ZERO_HASH, canonical).hex() == KNOWN_HASH


def test_chain_verifies_after_many_appends(app_engine: Engine, tenant_a: TenantRef) -> None:
    seqs = [_append(app_engine, tenant_a) for _ in range(25)]

    assert seqs == list(range(1, 26))
    assert _verify(app_engine, tenant_a) is None
    with tenant_session(tenant_a.tenant_id, engine=app_engine) as session:
        first = session.execute(text("SELECT prev_hash FROM audit_events WHERE seq = 1")).one()
    assert bytes(first.prev_hash) == ZERO_HASH


def test_empty_chain_verifies(app_engine: Engine, tenant_a: TenantRef) -> None:
    assert _verify(app_engine, tenant_a) is None


def test_chains_are_per_tenant(
    app_engine: Engine, tenant_a: TenantRef, tenant_b: TenantRef
) -> None:
    assert [_append(app_engine, tenant_a) for _ in range(3)] == [1, 2, 3]
    assert _append(app_engine, tenant_b) == 1
    assert _verify(app_engine, tenant_a) is None
    assert _verify(app_engine, tenant_b) is None


@pytest.mark.parametrize(
    ("sql", "broken_at"),
    [
        # Content edited: the row's own hash no longer matches.
        (
            'UPDATE audit_events SET payload = \'{"method": "force_out"}\' '
            "WHERE tenant_id = :t AND seq = :seq",
            5,
        ),
        # Row deleted: a gap in seq.
        ("DELETE FROM audit_events WHERE tenant_id = :t AND seq = :seq", 5),
    ],
    ids=["edited", "deleted"],
)
def test_tamper_through_owner_is_detected(
    app_engine: Engine, owner_engine: Engine, tenant_a: TenantRef, sql: str, broken_at: int
) -> None:
    for _ in range(8):
        _append(app_engine, tenant_a)
    assert _verify(app_engine, tenant_a) is None

    _tamper(owner_engine, tenant_a, sql, seq=5)

    assert _verify(app_engine, tenant_a) == broken_at


def test_rehashed_row_breaks_the_next_link(
    app_engine: Engine, owner_engine: Engine, tenant_a: TenantRef
) -> None:
    """An attacker who rewrites a row with a correct hash still breaks the following row."""
    for _ in range(6):
        _append(app_engine, tenant_a)
    # Make row 3's hash consistent with an edited payload, as a careful attacker would.
    with tenant_session(tenant_a.tenant_id, engine=app_engine) as session:
        row = session.execute(text("SELECT * FROM audit_events WHERE seq = 3")).one()
    new_payload = {"method": "force_out"}
    new_hash = compute_hash(
        bytes(row.prev_hash),
        canonical_event(
            tenant_id=row.tenant_id,
            seq=3,
            occurred_at=row.occurred_at,
            actor_type=row.actor_type,
            actor_id=row.actor_id,
            action=row.action,
            entity_type=row.entity_type,
            entity_id=row.entity_id,
            site_id=row.site_id,
            payload=new_payload,
        ),
    )
    _tamper(
        owner_engine,
        tenant_a,
        'UPDATE audit_events SET payload = \'{"method": "force_out"}\', hash = :h '
        "WHERE tenant_id = :t AND seq = :seq",
        seq=3,
        h=new_hash,
    )

    assert _verify(app_engine, tenant_a) == 4


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE audit_events SET action = 'x.y'",
        "DELETE FROM audit_events",
        "TRUNCATE audit_events",
    ],
)
def test_app_role_cannot_change_audit_events(
    app_engine: Engine, tenant_a: TenantRef, sql: str
) -> None:
    _append(app_engine, tenant_a)
    with (
        pytest.raises(ProgrammingError, match="permission denied"),
        tenant_session(tenant_a.tenant_id, engine=app_engine) as session,
    ):
        session.execute(text(sql))
    assert _count(app_engine, tenant_a) == 1


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE audit_events SET action = 'x.y'",
        "DELETE FROM audit_events",
        "TRUNCATE audit_events",
    ],
)
def test_trigger_blocks_owner_changes(
    app_engine: Engine, owner_engine: Engine, tenant_a: TenantRef, sql: str
) -> None:
    _append(app_engine, tenant_a)
    with (
        pytest.raises(ProgrammingError, match="append-only"),
        tenant_session(tenant_a.tenant_id, engine=owner_engine) as session,
    ):
        session.execute(text(sql))
    assert _count(app_engine, tenant_a) == 1


def test_concurrent_appends_give_contiguous_seq(app_engine: Engine, tenant_a: TenantRef) -> None:
    threads_count, per_thread = 8, 10
    barrier = threading.Barrier(threads_count)
    errors: list[BaseException] = []
    seqs: list[int] = []
    lock = threading.Lock()

    def worker() -> None:
        try:
            barrier.wait()
            for _ in range(per_thread):
                seq = _append(app_engine, tenant_a)
                with lock:
                    seqs.append(seq)
        except BaseException as exc:  # reported below, so the test fails with the cause
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(threads_count)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)

    assert errors == []
    total = threads_count * per_thread
    assert sorted(seqs) == list(range(1, total + 1))
    with tenant_session(tenant_a.tenant_id, engine=app_engine) as session:
        prev_hashes = session.execute(text("SELECT prev_hash FROM audit_events")).scalars().all()
    # No fork: every prev_hash is used exactly once.
    assert len({bytes(h) for h in prev_hashes}) == total
    assert _verify(app_engine, tenant_a) is None


def test_append_refuses_repeatable_read(app_engine: Engine, tenant_a: TenantRef) -> None:
    engine = app_engine.execution_options(isolation_level="REPEATABLE READ")
    with pytest.raises(AuditError, match="READ COMMITTED"):
        _append(engine, tenant_a)
    assert _count(app_engine, tenant_a) == 0


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({"mobile": "9876543210"}, "'mobile' is not allowed"),
        ({"visitor_name": "Ravi"}, "'visitor_name' is not allowed"),
        ({"note": "came by bike"}, "'note' is not allowed"),
        ({"visit_id": "not-a-uuid"}, "'visit_id' must be a UUID"),
        ({"reason_code": "Phone Off"}, "'reason_code' must be a code"),
        ({"reason_code": "sms_not_received\n"}, "'reason_code' must be a code"),
        ({"attempt": -1}, "'attempt' must be a non-negative integer"),
        ({"attempt": True}, "'attempt' must be a non-negative integer"),
        ({"old_value": {"nested": 1}}, "'old_value' must be a code"),
        ({"date_from": "2026-12-27"}, "'date_from' must be a date"),
        ({"date_to": datetime(2026, 12, 27, tzinfo=UTC)}, "'date_to' must be a date"),
    ],
)
def test_disallowed_payload_is_rejected(
    app_engine: Engine, tenant_a: TenantRef, payload: dict[str, Any], message: str
) -> None:
    with pytest.raises(AuditPayloadError, match=message):
        _append(app_engine, tenant_a, payload=payload)
    assert _count(app_engine, tenant_a) == 0


def test_allowed_payload_is_stored_normalised(app_engine: Engine, tenant_a: TenantRef) -> None:
    visit_id = uuid.uuid4()
    payload = {
        "visit_id": str(visit_id).upper(),
        "setting": "otp_check_in",
        "old_value": False,
        "new_value": True,
        "attempt": 2,
    }
    _append(app_engine, tenant_a, action="settings.changed", entity_type="tenant", payload=payload)
    with tenant_session(tenant_a.tenant_id, engine=app_engine) as session:
        stored = session.execute(text("SELECT payload FROM audit_events")).scalar_one()
    assert stored == {**payload, "visit_id": str(visit_id)}
    _append(app_engine, tenant_a, payload={"date_from": date(2026, 12, 27), "photo": "entry"})
    with tenant_session(tenant_a.tenant_id, engine=app_engine) as session:
        stored = session.scalar(text("SELECT payload FROM audit_events ORDER BY seq DESC LIMIT 1"))
    assert stored == {"date_from": "2026-12-27", "photo": "entry"}
    assert _verify(app_engine, tenant_a) is None
