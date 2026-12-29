"""The admin's visitor register: filters, search, days and paging."""

from datetime import datetime, time, timedelta
from typing import Any

import pytest

from app.india_time import display_zone
from tests.approval import Approval
from tests.entry import Entry, outcome
from tests.helpers import World
from tests.register import Register, days, today, visit_of


@pytest.fixture
def register(world: World) -> Register:
    return Register.begin(world)


def test_a_line_shows_the_visit_with_a_masked_mobile(entry: Entry, register: Register) -> None:
    visit_id = visit_of(entry)
    before = len(entry.world.actions())
    response = register.search()
    line = response.json()["visits"][0]
    assert line.pop("check_in_at")
    assert line == {
        "visit_id": visit_id,
        "visitor_name": "Meera Nair",
        "visitor_company": "Nair Tools",
        "mobile_last4": entry.mobile[-4:],
        "visitor_type": "vendor",
        "site_name": "Plant",
        "gate_name": "Main gate",
        "host_name": None,
        "approval_state": "none",
        "status": "inside",
        "check_out_at": None,
        "overridden": False,
        "closed_by_admin": False,
    }
    assert entry.mobile.removeprefix("+91") not in response.text
    assert response.headers["Cache-Control"] == "no-store"
    # Looking at the list is not audited.
    assert len(entry.world.actions()) == before


def test_status_and_overrides(entry: Entry, register: Register) -> None:
    inside = visit_of(entry)
    left = visit_of(entry)
    assert entry.check_out(left).status_code == 200
    forced = visit_of(entry)
    assert entry.force_out(forced).status_code == 200
    assert register.ids(status="inside") == [inside]
    assert register.ids(status="left") == [left]
    assert register.ids(status="forced_out") == [forced]
    assert [line["status"] for line in register.lines()] == ["forced_out", "left", "inside"]

    entry.world.set("otp_at_check_out", "true")
    entry.mobile = entry.world.rows(
        "SELECT v.mobile FROM visitors v JOIN visits i ON i.visitor_id = v.id WHERE i.id = :id",
        id=inside,
    )[0].mobile
    for _ in range(2):
        entry.send(purpose="check_out")
    token = entry.override(purpose="check_out").json()["otp_token"]
    out = entry.check_out(inside, otp_token=token, photo_token=entry.photo())
    assert out.status_code == 200, out.text
    assert {line["visit_id"]: line["overridden"] for line in register.lines()} == {
        inside: True,
        left: False,
        forced: False,
    }


def test_site_gate_type_and_host_filters(entry: Entry, register: Register) -> None:
    world = entry.world
    approval = Approval.begin(entry)
    here = approval.ask()
    far = Entry.at_another_site(world)
    there = visit_of(far, visitor_type="delivery")
    row = world.rows("SELECT site_id, gate_id FROM visits WHERE id = :id", id=there)[0]

    assert register.ids() == [there, here]
    assert register.ids(site_id=str(world.site_id)) == [here]
    assert register.ids(site_id=str(row.site_id)) == [there]
    assert register.ids(gate_id=str(row.gate_id)) == [there]
    assert register.ids(gate_id=str(world.other_gate_id)) == []
    assert register.ids(visitor_type="delivery") == [there]
    assert register.ids(host_id=approval.host_id) == [here]
    assert register.lines(host_id=approval.host_id)[0]["host_name"] == "Asha Rao"
    # Together they all have to match.
    assert register.ids(site_id=str(row.site_id), visitor_type="vendor") == []
    assert register.ids(site_id=str(row.site_id), visitor_type="delivery", status="inside") == [
        there
    ]


def test_approval_filter_counts_overdue_requests_as_expired(
    entry: Entry, register: Register
) -> None:
    approval = Approval.begin(entry)
    none = visit_of(entry)
    rejected = visit_of(entry, host_id=approval.host_id)
    assert approval.decide("reject", note="Not today").status_code == 200
    approved = visit_of(entry, host_id=approval.host_id)
    assert approval.decide().status_code == 200
    overdue = visit_of(entry, host_id=approval.host_id)
    approval.overdue()
    pending = visit_of(entry, host_id=approval.host_id)
    before = len(entry.world.actions())
    for state, visit_id in (
        ("none", none),
        ("rejected", rejected),
        ("approved", approved),
        ("expired", overdue),
        ("pending", pending),
    ):
        assert [
            (line["visit_id"], line["approval_state"]) for line in register.lines(approval=state)
        ] == [(visit_id, state)]
    assert register.ids(approval="approved_from") == []
    # The list writes nothing, not even that a request is overdue.
    assert len(entry.world.actions()) == before


def test_search_by_name_and_company(entry: Entry, register: Register) -> None:
    first = visit_of(entry, visitor_name="Ravi 100% Kumar", visitor_company=None)
    second = visit_of(entry, visitor_name="मीरा नायर", visitor_company="A_B Tools")
    assert register.ids(search=" ravi ") == [first]
    assert register.ids(search="मीरा") == [second]
    assert register.ids(search="a_b") == [second]
    # % and _ are plain characters, not wildcards.
    assert register.ids(search="%") == [first]
    assert register.ids(search="_") == [second]
    assert register.ids(search="R%K") == []


def test_search_by_mobile(entry: Entry, register: Register) -> None:
    visit_id = visit_of(entry, mobile="+918765432109")
    visit_of(entry, mobile="+918765400000")
    for typed in ("2109", "8765432109", "08765432109", "918765432109", "+91 87654 32109"):
        assert register.ids(search=typed) == [visit_id], typed
    for typed in ("8765", "210", "876543210", "8765432100", "+918765432100"):
        assert register.ids(search=typed) == [], typed


def test_a_full_mobile_needs_no_days(entry: Entry, register: Register) -> None:
    visit_id = visit_of(entry)
    register.came_at(visit_id, datetime.now(display_zone()) - timedelta(days=500))
    everything = {"date_from": None, "date_to": None}
    assert register.ids(search=entry.mobile) == []
    assert register.ids(search=entry.mobile, **everything) == [visit_id]
    for search in (None, "Meera", "2109", entry.mobile[:-1]):
        assert outcome(register.search(search=search, **everything)) == (422, "mobile_invalid")


def test_a_number_from_a_country_no_longer_allowed_is_found(
    entry: Entry, register: Register
) -> None:
    entry.world.set("allowed_country_codes", "+91,+971")
    visit_id = visit_of(entry, mobile="+971501234567")
    assert register.ids(search="501234567") == [visit_id]
    entry.world.set("allowed_country_codes", "+91")
    assert register.ids(search="+971 50 123 4567") == [visit_id]


def test_days_begin_and_end_at_indian_midnight(entry: Entry, register: Register) -> None:
    day = today() - timedelta(days=3)
    midnight = datetime.combine(day, time(), display_zone())
    second = timedelta(microseconds=1)
    moments = [midnight - second, midnight, midnight + timedelta(days=1) - second]
    moments.append(midnight + timedelta(days=1))
    visits = [visit_of(entry) for _ in moments]
    for visit_id, moment in zip(visits, moments, strict=True):
        register.came_at(visit_id, moment)
    assert register.ids(date_from=str(day), date_to=str(day)) == [visits[2], visits[1]]


@pytest.mark.parametrize(
    "body",
    [
        days(back=366),
        {"date_from": "2026-12-27", "date_to": "2026-12-26"},
        {"date_from": "2026-12-27"},
        {"date_to": "2026-12-27"},
        {"date_from": "1999-12-31", "date_to": "2000-01-02"},
        {"date_from": "9999-12-31", "date_to": "9999-12-31"},
        days() | {"status": "checked_in"},
        days() | {"visitor_type": "friend"},
        days() | {"search": "x" * 101},
        days() | {"search": "a\x00b"},
        days() | {"cursor": "bm90IGEgY3Vyc29y"},
        days() | {"limit": 101},
    ],
)
def test_wrong_filters_are_refused(world: World, register: Register, body: dict[str, Any]) -> None:
    response = world.post("/admin/visits/search", body, register.token)
    assert outcome(response) == (422, "validation_error")


def test_the_longest_range(register: Register) -> None:
    assert register.search(**days(back=365)).status_code == 200


def test_pages_have_no_gaps_or_repeats(entry: Entry, register: Register) -> None:
    visits = [visit_of(entry) for _ in range(7)]
    # Three of them at the very same time.
    same = datetime.now(display_zone()) - timedelta(minutes=5)
    for visit_id in visits[2:5]:
        register.came_at(visit_id, same)
    expected = register.ids()
    assert sorted(expected) == sorted(visits)
    seen: list[str] = []
    cursor = None
    while True:
        page = register.search(limit=2, cursor=cursor).json()
        seen += [line["visit_id"] for line in page["visits"]]
        if (cursor := page["next_cursor"]) is None:
            break
        # Somebody comes in while the admin reads on.
        visit_of(entry)
    assert seen == expected


def test_filters_offer_everything_an_old_visit_can_name(world: World, register: Register) -> None:
    world.as_owner("UPDATE gates SET status = 'inactive' WHERE id = :id", id=world.other_gate_id)
    choices = world.get("/admin/filters", register.token).json()
    assert choices["sites"] == [{"id": str(world.site_id), "name": "Plant", "active": True}]
    assert [(g["name"], g["active"], g["site_id"]) for g in choices["gates"]] == [
        ("Back gate", False, str(world.site_id)),
        ("Main gate", True, str(world.site_id)),
    ]
    assert {u["role"] for u in choices["users"]} == {"admin", "guard"}
    assert choices["utc_offset_minutes"] == 330
    assert world.guard.mobile not in str(choices)


def test_host_search_includes_the_inactive(entry: Entry, register: Register) -> None:
    approval = Approval.begin(entry)
    world = entry.world
    world.as_owner("UPDATE hosts SET active = false")
    for number in range(3):
        world.as_owner(
            "INSERT INTO hosts (tenant_id, name) VALUES (:t, :name)",
            t=world.tenant_id,
            name=f"Host {number}",
        )

    def found(**body: object) -> Any:
        return world.post("/admin/hosts/search", body, register.token).json()

    # The register's filter uses the first four; the rest is for the host screens.
    assert found(search="asha")["hosts"] == [
        {
            "id": approval.host_id,
            "name": "Asha Rao",
            "department": None,
            "active": False,
            "site_id": None,
            "mobile_last4": "5678",
        }
    ]
    first = found(limit=2)
    second = found(limit=2, cursor=first["next_cursor"])
    assert [h["name"] for page in (first, second) for h in page["hosts"]] == [
        *("Asha Rao", "Host 0", "Host 1", "Host 2")
    ]
    assert second["next_cursor"] is None
