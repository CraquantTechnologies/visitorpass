"""The admin's audit trail: list, filters, search, paging and the CSV."""

import json
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest

from app import csv_export
from app.csv_export import export_slot
from app.services.audit import canonical_event, compute_hash
from tests.approval import Approval
from tests.entry import Entry, outcome
from tests.helpers import World
from tests.register import Register, days, today, visit_of


@pytest.fixture
def register(world: World) -> Register:
    return Register.begin(world)


def _seqs(events: list[dict[str, Any]]) -> list[int]:
    return [event["seq"] for event in events]


def test_a_line(entry: Entry, register: Register) -> None:
    visit_id = visit_of(entry)
    before = len(entry.world.actions())
    response = register.audit(action="visit.checked_in")
    assert response.headers["Cache-Control"] == "no-store"
    (event,) = response.json()["events"]
    stored = entry.world.rows("SELECT * FROM audit_events WHERE action = 'visit.checked_in'")[0]
    assert datetime.fromisoformat(event.pop("occurred_at")) == stored.occurred_at
    assert event == {
        "seq": stored.seq,
        "site_name": "Plant",
        "actor_type": "guard",
        "actor_name": "Test Guard",
        "action": "visit.checked_in",
        "entity_type": "visit",
        "entity_id": visit_id,
        "payload": stored.payload,
    }
    # Looking at the trail is not audited.
    assert len(entry.world.actions()) == before


def test_everything_newest_first(entry: Entry, register: Register) -> None:
    visit_of(entry)
    events = register.events()
    assert [event["action"] for event in events] == entry.world.actions()[::-1]


def test_filters(entry: Entry, register: Register) -> None:
    world = entry.world
    approval = Approval.begin(entry)
    visit_id = approval.ask()
    assert approval.decide().status_code == 200
    register.detail(visit_id)
    far = Entry.at_another_site(world)
    visit_of(far)
    far_site = world.rows("SELECT id FROM sites WHERE name = 'Second plant'")[0].id
    for wanted, sql in (
        ({"action": "visit.viewed"}, "action = 'visit.viewed'"),
        ({"entity_type": "visit"}, "entity_type = 'visit'"),
        ({"actor_type": "host_link"}, "actor_type = 'host_link'"),
        ({"actor_type": "system"}, "actor_type = 'system'"),
        ({"actor_id": str(world.guard.user_id)}, f"actor_id = '{world.guard.user_id}'"),
        ({"site_id": str(far_site)}, f"site_id = '{far_site}'"),
        (
            {"entity_type": "visit", "actor_type": "guard", "site_id": str(world.site_id)},
            f"entity_type = 'visit' AND actor_type = 'guard' AND site_id = '{world.site_id}'",
        ),
    ):
        stored = world.rows(f"SELECT seq FROM audit_events WHERE {sql} ORDER BY seq DESC")  # noqa: S608
        assert stored, wanted
        assert _seqs(register.events(**wanted)) == [row.seq for row in stored], wanted
    assert register.events(action="purge.run") == []


def test_search_by_the_name_of_who_acted(entry: Entry, register: Register) -> None:
    approval = Approval.begin(entry)
    visit_id = approval.ask(visitor_name="Zubin")
    assert approval.decide().status_code == 200
    register.detail(visit_id)

    def actors(search: str) -> set[tuple[str, str]]:
        events = register.events(search=search)
        return {(event["actor_type"], event["actor_name"]) for event in events}

    assert actors("asha") == {("host_link", "Asha Rao")}
    assert actors(" test admin ") == {("admin", "Test Admin")}
    assert actors("Test") == {("admin", "Test Admin"), ("guard", "Test Guard")}
    # Visitors' names and mobiles are not in the trail, and % is a plain character.
    for search in ("Zubin", entry.mobile, entry.mobile[-4:], "%", "_"):
        assert actors(search) == set(), search


def test_search_by_a_full_id(entry: Entry, register: Register) -> None:
    world = entry.world
    visit_id = visit_of(entry)
    visit_of(entry)
    events = register.events(search=visit_id)
    assert {event["entity_id"] for event in events} == {visit_id}
    assert "visit.checked_in" in {event["action"] for event in events}
    # Capitals are fine, and an id in the details is found too.
    assert _seqs(register.events(search=visit_id.upper())) == _seqs(events)
    by_gate = register.events(search=str(world.gate_id))
    assert by_gate
    for event in by_gate:
        assert str(world.gate_id) in (event["entity_id"], *event["payload"].values())
    by_guard = register.events(search=str(world.guard.user_id))
    assert set(_seqs(register.events(actor_id=str(world.guard.user_id)))) <= set(_seqs(by_guard))
    # Not a part of one.
    assert register.events(search=visit_id[:-1]) == []
    assert register.events(search=str(uuid.uuid4())) == []


def test_pages_have_no_gaps_or_repeats(entry: Entry, register: Register) -> None:
    visit_of(entry)
    expected = _seqs(register.events())
    seen: list[int] = []
    cursor = None
    while True:
        page = register.audit(limit=3, cursor=cursor).json()
        seen += _seqs(page["events"])
        if (cursor := page["next_cursor"]) is None:
            break
        # Something happens while the admin reads on.
        visit_of(entry)
    assert seen == expected


def test_events_at_the_same_moment_are_paged_by_number(entry: Entry, register: Register) -> None:
    world = entry.world
    visit_of(entry)
    trigger = "ALTER TABLE audit_events {} TRIGGER audit_events_no_update_delete"
    world.as_owner(trigger.format("DISABLE"))
    world.as_owner("UPDATE audit_events SET occurred_at = :now", now=datetime.now(UTC))
    world.as_owner(trigger.format("ENABLE"))
    expected = _seqs(register.events())
    assert expected == sorted(expected, reverse=True)
    first = register.audit(limit=2).json()
    second = register.audit(limit=100, cursor=first["next_cursor"]).json()
    assert _seqs(first["events"]) + _seqs(second["events"]) == expected


@pytest.mark.parametrize(
    "body",
    [
        days(back=92),
        {"date_from": "2026-12-27", "date_to": "2026-12-26"},
        {"date_from": "2026-12-27"},
        {},
        days() | {"action": "Visit Viewed"},
        days() | {"entity_type": "x" * 65},
        days() | {"actor_type": "visitor"},
        days() | {"search": "x" * 101},
        days() | {"search": "a\x00b"},
    ],
)
def test_wrong_filters_are_refused(world: World, register: Register, body: dict[str, Any]) -> None:
    for path in ("search", "export"):
        response = world.post(f"/admin/audit/{path}", body, register.token)
        assert outcome(response) == (422, "validation_error")


def test_wrong_pages_are_refused(entry: Entry, register: Register) -> None:
    visit_of(entry)
    visit_of(entry)
    visit_cursor = register.search(limit=1).json()["next_cursor"]
    for wrong in ({"cursor": "bm90IGEgY3Vyc29y"}, {"cursor": visit_cursor}, {"limit": 101}):
        assert outcome(register.audit(**wrong)) == (422, "validation_error")


# The CSV


def test_the_file(entry: Entry, register: Register) -> None:
    world = entry.world
    visit_id = visit_of(entry)
    world.as_owner("UPDATE users SET name = '=1+1' WHERE id = :id", id=world.guard.user_id)
    shown = register.events(action="visit.checked_in")[0]
    response = register.audit_export(action="visit.checked_in")
    assert response.headers["content-type"] == "text/csv; charset=utf-8"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["content-disposition"] == (
        f'attachment; filename="audit-{days()["date_from"]}-to-{today()}.csv"'
    )
    (row,) = register.audit_table(action="visit.checked_in")
    stored = world.rows("SELECT * FROM audit_events WHERE action = 'visit.checked_in'")[0]
    assert row.pop("Time (UTC+05:30)").startswith(str(today()))
    details = json.loads(row.pop("Details"))
    assert details == shown["payload"]
    assert row == {
        "Number": str(stored.seq),
        "Exact time (UTC)": stored.occurred_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        "Site": "Plant",
        "Actor type": "guard",
        "Actor name": "'=1+1",
        "Action": "visit.checked_in",
        "Entity type": "visit",
        "Entity ID": visit_id,
        "Previous hash": bytes(stored.prev_hash).hex(),
        "Hash": bytes(stored.hash).hex(),
    }
    # The hash in the file is the one of the event itself.
    fields = {
        name: getattr(stored, name)
        for name in (
            *("tenant_id", "seq", "occurred_at", "actor_type", "actor_id", "action"),
            *("entity_type", "entity_id", "site_id", "payload"),
        )
    }
    assert compute_hash(bytes(stored.prev_hash), canonical_event(**fields)).hex() == row["Hash"]


def test_same_events_as_the_list(entry: Entry, register: Register) -> None:
    visit_id = visit_of(entry)
    for wanted in ({"entity_type": "visit"}, {"search": visit_id}, {"search": "test guard"}):
        rows = register.audit_table(**wanted)
        assert [int(row["Number"]) for row in rows] == _seqs(register.events(**wanted))
        assert rows


def test_the_export_is_audited(entry: Entry, register: Register) -> None:
    world = entry.world
    visit_of(entry)
    before = len(world.actions())
    count = len(register.audit_table(search="Test Guard", site_id=str(world.site_id)))
    event = world.last_event()
    assert len(world.actions()) == before + 1
    assert (event.action, event.entity_type, event.entity_id) == ("export.csv", "audit_trail", None)
    assert (event.actor_type, event.actor_id) == ("admin", world.admin_id)
    assert event.site_id == world.site_id
    assert event.payload == {"rows_exported": count} | days()
    assert register.audit_table(site_id=str(uuid.uuid4())) == []
    event = world.last_event()
    assert (event.site_id, event.payload["rows_exported"]) == (None, 0)


def test_the_cap_and_the_places(
    entry: Entry, register: Register, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = entry.world.actions()
    monkeypatch.setattr(csv_export, "MAX_ROWS", len(before) - 1)
    for _ in range(3):
        response = register.audit_export()
        assert outcome(response) == (422, "export_too_large")
    assert response.json()["max_rows"] == len(before) - 1
    with export_slot(), export_slot():
        assert outcome(register.audit_export()) == (429, "export_busy")
    assert entry.world.actions() == before
    monkeypatch.setattr(csv_export, "MAX_ROWS", len(before))
    assert len(register.audit_table()) == len(before)


def test_the_longest_range(register: Register) -> None:
    assert register.audit(**days(back=91)).status_code == 200
    assert register.audit_export(**days(back=91)).status_code == 200
