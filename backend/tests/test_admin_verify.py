"""Verification of the audit chain in steps: tampering, inserts meanwhile, and positions."""

import uuid
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import text

from app.db import tenant_session
from app.security import AuditPositionClaims, encode_token, utcnow
from app.services import admin_audit
from app.services.audit import (
    CHAIN_START,
    append_event,
    canonical_event,
    check_events,
    compute_hash,
    last_seq,
)
from tests.entry import outcome
from tests.helpers import World, tamper
from tests.register import Register

STEP = 5


@pytest.fixture
def register(world: World, monkeypatch: pytest.MonkeyPatch) -> Register:
    """An admin of a client whose trail has exactly 12 events, checked in steps of 5."""
    monkeypatch.setattr(admin_audit, "VERIFY_AT_ONCE", STEP)
    register = Register.begin(world)
    for _ in range(12 - len(world.actions())):
        _append(world)
    assert len(world.actions()) == 12
    return register


def _append(world: World) -> int:
    with tenant_session(world.tenant_id, engine=world.app_engine) as session:
        return append_event(
            session,
            tenant_id=world.tenant_id,
            actor_type="guard",
            actor_id=world.guard.user_id,
            action="visit.checked_in",
            entity_type="visit",
            entity_id=uuid.uuid4(),
            site_id=world.site_id,
            payload={"method": "mobile_lookup"},
        ).seq


def _run(register: Register) -> tuple[list[int], dict[str, Any]]:
    """All steps of a run: how far each one came, and the last reply."""
    reply = register.verified()
    steps = [reply["checked_to"]]
    while not reply["done"]:
        reply = register.verified(reply["position"])
        steps.append(reply["checked_to"])
    assert reply["position"] is None
    return steps, reply


def _runs(world: World) -> list[dict[str, Any]]:
    rows = world.rows(
        "SELECT payload FROM audit_events WHERE action = 'audit.verified' ORDER BY seq"
    )
    return [row.payload for row in rows]


def test_an_intact_chain(world: World, register: Register) -> None:
    steps, reply = _run(register)
    assert steps == [5, 10, 12]
    assert (reply["until"], reply["broken_seq"], reply["problem"]) == (12, None, None)
    event = world.last_event()
    assert (event.seq, event.action, event.entity_type, event.entity_id) == (
        *(13, "audit.verified", "audit_trail", None),
    )
    assert (event.actor_type, event.actor_id) == ("admin", world.admin_id)
    assert event.payload == {"result": "ok", "events_checked": 12}
    # One event for each run, and the next run covers it.
    steps, _ = _run(register)
    assert steps == [5, 10, 13]
    assert [run["events_checked"] for run in _runs(world)] == [12, 13]


def test_a_run_that_ends_exactly_with_a_step(world: World, register: Register) -> None:
    for _ in range(3):
        _append(world)
    steps, _ = _run(register)
    assert steps == [5, 10, 15]


EDIT = (
    'UPDATE audit_events SET payload = \'{"method": "force_out"}\' '
    "WHERE tenant_id = :t AND seq = :seq"
)
EDIT_AND_REHASH = (
    'UPDATE audit_events SET payload = \'{"method": "force_out"}\', hash = :new '
    "WHERE tenant_id = :t AND seq = :seq"
)
MOVE = (
    "UPDATE audit_events SET occurred_at = occurred_at + interval '1 day' "
    "WHERE tenant_id = :t AND seq = :seq"
)
RELINK = "UPDATE audit_events SET prev_hash = sha256('x') WHERE tenant_id = :t AND seq = :seq"
DELETE = "DELETE FROM audit_events WHERE tenant_id = :t AND seq = :seq"


# The last of a step, the first of the next one, the first and the last of all.
@pytest.mark.parametrize("seq", [1, 4, 5, 6, 12])
@pytest.mark.parametrize(
    ("sql", "problem"),
    [(EDIT, "content"), (MOVE, "content"), (RELINK, "link")],
    ids=["edited", "moved", "relinked"],
)
def test_a_changed_event(
    world: World, register: Register, sql: str, problem: str, seq: int
) -> None:
    tamper(world.owner_engine, world.tenant_id, sql, seq=seq)
    _, reply = _run(register)
    assert (reply["broken_seq"], reply["problem"]) == (seq, problem)
    assert (reply["checked_to"], reply["until"]) == (seq - 1, 12)
    assert _runs(world) == [{"result": "broken", "events_checked": seq - 1, "broken_seq": seq}]


@pytest.mark.parametrize("seq", [1, 5, 6, 11])
def test_a_deleted_event(world: World, register: Register, seq: int) -> None:
    tamper(world.owner_engine, world.tenant_id, DELETE, seq=seq)
    _, reply = _run(register)
    assert (reply["broken_seq"], reply["problem"]) == (seq, "missing")


@pytest.mark.parametrize("seq", [3, 5])
def test_a_changed_event_with_a_fitting_hash(world: World, register: Register, seq: int) -> None:
    """The next event still names the old hash, also when it is in the next step."""
    row = world.rows("SELECT * FROM audit_events WHERE seq = :seq", seq=seq)[0]
    fields = {
        name: getattr(row, name)
        for name in (
            *("tenant_id", "seq", "occurred_at", "actor_type", "actor_id", "action"),
            *("entity_type", "entity_id", "site_id"),
        )
    }
    new = compute_hash(
        bytes(row.prev_hash), canonical_event(**fields, payload={"method": "force_out"})
    )
    tamper(world.owner_engine, world.tenant_id, EDIT_AND_REHASH, seq=seq, new=new)
    _, reply = _run(register)
    assert (reply["broken_seq"], reply["problem"]) == (seq + 1, "link")


def test_events_that_vanish_during_a_run(world: World, register: Register) -> None:
    first = register.verified()
    tamper(
        *(world.owner_engine, world.tenant_id),
        "DELETE FROM audit_events WHERE tenant_id = :t AND seq >= :seq",
        seq=9,
    )
    reply = register.verified(first["position"])
    assert (reply["broken_seq"], reply["problem"], reply["done"]) == (9, "missing", True)


def test_new_events_do_not_make_a_run_longer(world: World, register: Register) -> None:
    reply = register.verified()
    while not reply["done"]:
        for _ in range(STEP):
            _append(world)
        reply = register.verified(reply["position"])
    assert (reply["checked_to"], reply["until"]) == (12, 12)


def test_the_check_neither_locks_nor_waits(world: World, register: Register) -> None:
    """An event goes in while a check is open, and a check runs while an event is not committed."""
    with tenant_session(world.tenant_id, engine=world.app_engine) as reader:
        until = last_seq(reader, world.tenant_id)
        assert check_events(
            reader, world.tenant_id, start=CHAIN_START, until=until, limit=100
        ).next_seq == (until + 1)
        locks = reader.execute(
            text(
                "SELECT locktype, mode FROM pg_locks WHERE pid = pg_backend_pid() "
                "AND (locktype = 'advisory' OR mode NOT IN ('AccessShareLock', 'ExclusiveLock') "
                "OR (mode = 'ExclusiveLock' AND locktype <> 'virtualxid'))"
            )
        ).all()
        assert locks == []
        with tenant_session(world.tenant_id, engine=world.app_engine) as writer:
            writer.execute(text("SET LOCAL lock_timeout = '2s'"))
            append_event(
                writer,
                tenant_id=world.tenant_id,
                actor_type="system",
                actor_id=None,
                action="purge.run",
                entity_type="tenant",
                entity_id=None,
            )
            # The writer holds the tenant's audit lock now, and the reader does not care.
            reader.execute(text("SET LOCAL lock_timeout = '2s'"))
            again = last_seq(reader, world.tenant_id)
            assert again == until
            check = check_events(reader, world.tenant_id, start=CHAIN_START, until=again, limit=100)
            assert check.problem is None


def test_a_step_that_is_not_the_last_writes_nothing(world: World, register: Register) -> None:
    before = world.actions()
    register.verified()
    assert world.actions() == before


def test_positions_cannot_be_made_up(world: World, register: Register) -> None:
    good = register.verified()["position"]
    claims = AuditPositionClaims(
        tenant_id=world.tenant_id,
        user_id=world.admin_id,
        next_seq=12,
        prev_hash="00" * 32,
        until=12,
    )
    later = utcnow() + timedelta(minutes=5)
    before = world.actions()
    for wrong in (
        "",
        "x",
        good[:-2] + ("AA" if good[-2:] != "AA" else "BB"),
        # Signed by us, but too old, somebody else's, another client's, or not a position.
        encode_token(claims, utcnow() - timedelta(seconds=1)),
        encode_token(claims.model_copy(update={"user_id": uuid.uuid4()}), later),
        encode_token(claims.model_copy(update={"tenant_id": uuid.uuid4()}), later),
        register.token,
    ):
        assert outcome(register.verify(wrong)) == (422, "audit_position_invalid"), wrong
    assert world.actions() == before
    # And a position is no access token.
    assert outcome(Register(world, good).verify()) == (401, "not_authenticated")
    assert register.verified(good)["checked_to"] == 10


def test_an_empty_trail(world: World, register: Register) -> None:
    tamper(
        *(world.owner_engine, world.tenant_id),
        "DELETE FROM audit_events WHERE tenant_id = :t AND seq >= :seq",
        seq=1,
    )
    reply = register.verified()
    assert (reply["checked_to"], reply["until"], reply["done"]) == (0, 0, True)
    assert _runs(world) == [{"result": "ok", "events_checked": 0}]
