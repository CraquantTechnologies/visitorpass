"""One open visit per person and site (docs/decisions/0011)."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from sqlalchemy.exc import IntegrityError

from app.services import visits
from app.services.open_visits import open_visits
from tests.entry import Entry, new_mobile, outcome

REFUSED = (409, "already_checked_in")


def _colleague(entry: Entry) -> Entry:
    """Another guard at the same gate, with the same visitor."""
    other = Entry.begin(entry.world, entry.world.add_guard(), device=uuid.uuid4())
    other.mobile = entry.mobile
    return other


def test_a_second_check_in_at_the_same_site_is_refused(entry: Entry) -> None:
    first = entry.visit().json()
    events = len(entry.world.actions())
    for guard in (entry, _colleague(entry)):
        response = guard.visit()
        assert outcome(response) == REFUSED
        assert response.json() == {
            "type": "about:blank",
            "status": 409,
            "code": "already_checked_in",
            "visit_id": first["id"],
            "since": first["check_in_at"],
            "gate_name": "Main gate",
        }
    assert entry.count_visits() == 1
    assert "visit.created" not in entry.world.actions()[events:]


def test_inside_one_site_and_entering_another(entry: Entry) -> None:
    far = Entry.at_another_site(entry.world)
    far.mobile = entry.mobile
    first = entry.visit().json()
    assert far.lookup().json()["visitors"][0]["inside"] is None
    second = far.visit()
    assert second.status_code == 201
    assert second.json()["visitor_id"] == first["visitor_id"]
    assert second.json()["site_id"] != first["site_id"]
    assert outcome(entry.visit()) == REFUSED
    refused = far.visit()
    assert outcome(refused) == REFUSED
    assert refused.json()["visit_id"] == second.json()["id"]
    assert refused.json()["gate_name"] == "Far gate"


@pytest.mark.parametrize("way", ["check_out", "force_out"])
def test_entry_works_again_once_the_visit_is_closed(entry: Entry, way: str) -> None:
    visit_id = entry.visit().json()["id"]
    assert getattr(entry, way)(visit_id).status_code == 200
    assert entry.visit().status_code == 201


def test_same_name_is_the_same_person_and_others_are_not(entry: Entry) -> None:
    first = entry.visit().json()
    assert outcome(entry.visit(visitor_name="MEERA nair")) == REFUSED
    # Another person with the same phone, and the same name with another phone.
    assert entry.visit(visitor_name="Anil Nair").status_code == 201
    assert entry.visit(mobile=new_mobile()).status_code == 201

    # Two sites can make two profiles of one person at the same moment.
    twin = uuid.uuid4()
    entry.world.as_owner(
        "INSERT INTO visitors (id, tenant_id, mobile, name) VALUES (:id, :t, :m, 'meera nair')",
        id=twin,
        t=entry.world.tenant_id,
        m=entry.mobile,
    )
    refused = entry.visit(visitor_id=str(twin), visitor_name="M. Nair")
    assert outcome(refused) == REFUSED
    assert refused.json()["visit_id"] == first["id"]


def test_the_lookup_shows_who_is_inside(entry: Entry) -> None:
    first = entry.visit().json()
    gone = entry.visit(visitor_name="Anil Nair").json()
    entry.force_out(gone["id"])
    inside = {v["name"]: v["inside"] for v in entry.lookup().json()["visitors"]}
    assert inside == {
        "Meera Nair": {
            "visit_id": first["id"],
            "since": first["check_in_at"],
            "gate_name": "Main gate",
        },
        "Anil Nair": None,
    }


@pytest.mark.parametrize("known", [True, False])
def test_two_guards_at_once_make_one_visit(entry: Entry, known: bool) -> None:
    if known:
        entry.visit()
        entry.everyone_leaves()
    before = entry.count_visits()
    guards = [entry, *(_colleague(entry) for _ in range(3))]
    bodies = [guard.body() for guard in guards]
    with ThreadPoolExecutor(4) as pool:
        responses = list(pool.map(lambda g, b: g.post_visit(b), guards, bodies))
    results = sorted(r.status_code for r in responses)
    assert results == [201, 409, 409, 409]
    assert {outcome(r) for r in responses if r.status_code == 409} == {REFUSED}
    assert entry.count_visits() == before + 1
    assert entry.world.rows("SELECT count(*) FROM visitors")[0][0] == 1


def test_a_replay_is_not_a_second_check_in(entry: Entry) -> None:
    body, key = entry.body(), str(uuid.uuid4())
    first = entry.post_visit(body, key)
    with ThreadPoolExecutor(4) as pool:
        again = list(pool.map(lambda _: entry.post_visit(body, key), range(4)))
    assert {(r.status_code, r.json()["id"]) for r in again} == {(201, first.json()["id"])}
    # With another key it is a new check-in.
    assert outcome(entry.visit()) == REFUSED


def test_a_refused_check_in_uses_nothing_up(entry: Entry) -> None:
    visit_id = entry.visit().json()["id"]
    body, key = entry.body(), str(uuid.uuid4())
    assert outcome(entry.post_visit(body, key)) == REFUSED
    entry.check_out(visit_id)
    assert entry.post_visit(body, key).status_code == 201


def test_the_index_refuses_a_second_open_visit(entry: Entry) -> None:
    entry.visit()
    columns = [
        r.column_name
        for r in entry.world.rows(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = 'visits'"
        )
        if r.column_name not in ("id", "photo_path")
    ]
    names = ", ".join(columns)
    with pytest.raises(IntegrityError, match="visits_open_visitor_key"):
        entry.world.rows(
            f"INSERT INTO visits ({names}, photo_path) "  # noqa: S608
            f"SELECT {names}, 'x' FROM visits RETURNING id"
        )


def test_a_refusal_by_the_index_is_the_same_409(
    entry: Entry, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = entry.visit().json()
    calls = []

    def blind_once(*args: Any) -> Any:
        """The app's own check sees nobody, so only the index is left."""
        calls.append(args)
        return [] if len(calls) == 1 else open_visits(*args)

    body = entry.body()
    monkeypatch.setattr(visits, "open_visits", blind_once)
    response = entry.post_visit(body)
    assert outcome(response) == REFUSED
    assert response.json()["visit_id"] == first["id"]
    assert len(calls) == 2
    assert entry.count_visits() == 1
