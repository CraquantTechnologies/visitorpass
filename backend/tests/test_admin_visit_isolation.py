"""Another client's admin finds nothing of this client's, through any register endpoint."""

import pytest

from app.services import provisioning
from tests.approval import Approval
from tests.entry import Entry, outcome
from tests.helpers import open_admin_session, tamper
from tests.register import Register, override_entry


@pytest.fixture
def stranger(entry: Entry) -> Register:
    """The admin of a second client, which has a site and a gate but no visits."""
    world = entry.world
    owner = world.owner_engine
    tenant_id = provisioning.create_tenant(owner, code=f"s-{world.tenant_code[2:]}", name="Other")
    site_id = provisioning.create_site(owner, tenant_id, name="Their plant")
    provisioning.create_gate(owner, tenant_id, site_id=site_id, name="Their gate")
    admin = provisioning.create_user(
        *(owner, tenant_id),
        role="admin",
        user_code="admin",
        name="Other Admin",
        site_id=None,
        mobile=None,
    )
    return Register(world, open_admin_session(world.app_engine, tenant_id, admin.id))


def test_nothing_of_another_client(entry: Entry, stranger: Register) -> None:
    world = entry.world
    approval = Approval.begin(entry)
    visit_id = approval.ask()
    own = Register.begin(world)
    assert own.ids() == [visit_id]
    before = world.actions()

    filters: list[dict[str, str]] = [
        {},
        {"site_id": str(world.site_id)},
        {"gate_id": str(world.gate_id)},
        {"host_id": approval.host_id},
        {"search": "Meera"},
        {"search": entry.mobile[-4:]},
        {"search": entry.mobile},
    ]
    for wanted in filters:
        assert stranger.ids(**wanted) == [], wanted
        assert stranger.table(**wanted) == [], wanted
    # Even with a cursor that points at the visit.
    entry.mobile = "+918765432109"
    approval.ask()
    cursor = own.search(limit=1).json()["next_cursor"]
    assert cursor
    assert stranger.ids(cursor=cursor) == []

    before = world.actions()
    for path in ("", "/photo/entry", "/photo/exit"):
        response = world.get(f"/admin/visits/{visit_id}{path}", stranger.token)
        assert outcome(response) == (404, "visit_not_found")
    choices = world.get("/admin/filters", stranger.token)
    assert [s["name"] for s in choices.json()["sites"]] == ["Their plant"]
    assert [g["name"] for g in choices.json()["gates"]] == ["Their gate"]
    assert [u["name"] for u in choices.json()["users"]] == ["Other Admin"]
    assert world.post("/admin/hosts/search", {}, stranger.token).json()["hosts"] == []
    # Their exports and failed looks are not in this client's trail.
    assert world.actions() == before
    assert "export.csv" not in before


def test_no_numbers_reports_or_events_of_another_client(entry: Entry, stranger: Register) -> None:
    world = entry.world
    approval = Approval.begin(entry)
    visit_id = approval.ask()
    override_entry(entry)
    own = Register.begin(world)
    assert own.dashboard()["overrides_today"] == 1
    site = {"site_id": str(world.site_id)}
    before = world.actions()

    for wanted in ({}, site):
        numbers = stranger.dashboard(**wanted)
        del numbers["day"], numbers["as_of"]
        assert numbers.pop("by_hour") == [0] * 24
        assert set(numbers.values()) == {0}
        for name in ("approvals", "overrides"):
            report = stranger.reported(name, **wanted)
            assert set(report["counts"].values()) == {0}
            assert report["rows"] == []
    cursor = own.audit(limit=1).json()["next_cursor"]
    theirs = {event["seq"] for event in stranger.events()}
    assert {event["actor_name"] for event in stranger.events()} <= {None, "Other Admin"}
    for wanted in (
        site,
        {"search": visit_id},
        {"search": "Test Guard"},
        {"search": "Asha"},
        {"actor_id": str(world.guard.user_id)},
    ):
        assert stranger.events(**wanted) == [], wanted
        assert stranger.audit_table(**wanted) == [], wanted
    assert {event["seq"] for event in stranger.events(cursor=cursor)} <= {
        *theirs,
        *(event["seq"] for event in stranger.events(action="export.csv")),
    }

    # Their check covers their own chain only, and a position cannot be carried over.
    tamper(
        *(world.owner_engine, world.tenant_id),
        "UPDATE audit_events SET action = 'x.y' WHERE tenant_id = :t AND seq = :seq",
        seq=2,
    )
    assert stranger.verified()["broken_seq"] is None
    assert own.verified()["broken_seq"] == 2
    before[1] = "x.y"
    assert world.actions() == [*before, "audit.verified"]


def test_a_guard_gets_nothing(entry: Entry) -> None:
    visit = entry.visit()
    guard = Register(entry.world, entry.token)
    before = entry.world.actions()
    responses = [
        guard.search(),
        guard.export(),
        guard.photo(visit.json()["id"]),
        entry.world.get(f"/admin/visits/{visit.json()['id']}", entry.token),
        entry.world.get("/admin/filters", entry.token),
        entry.world.post("/admin/hosts/search", {}, entry.token),
        entry.world.get("/admin/dashboard", entry.token),
        guard.report("approvals"),
        guard.report("overrides"),
        guard.audit(),
        guard.audit_export(),
        guard.verify(),
    ]
    assert {outcome(response) for response in responses} == {(403, "forbidden")}
    assert entry.world.actions() == before
