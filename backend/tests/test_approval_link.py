"""The host's side: what a link shows, the decision, and two requests at once."""

import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from app.db import tenant_session
from app.services.audit import verify_chain
from tests.approval import Approval
from tests.entry import Entry, outcome


@pytest.fixture
def approval(entry: Entry) -> Approval:
    return Approval.begin(entry)


def _in(**delta: float) -> str:
    return (datetime.now(UTC) + timedelta(**delta)).isoformat()


def test_the_view_shows_this_visit_only(approval: Approval) -> None:
    approval.ask()
    response = approval.view()
    assert response.status_code == 200
    body = response.json()
    assert body == {
        "visitor_name": "Meera Nair",
        "visitor_company": "Nair Tools",
        "purpose": "Quarterly service",
        "site_name": "Plant",
        "gate_name": "Main gate",
        "requested_at": body["requested_at"],
        "expires_at": body["expires_at"],
    }
    assert response.headers["cache-control"] == "no-store"
    # Looking does not use it up.
    assert approval.view().json() == body


@pytest.mark.parametrize(
    ("decision", "more", "state", "action"),
    [
        ("approve", {}, "approved", "approval.approved_by_host"),
        ("reject", {}, "rejected", "approval.rejected_by_host"),
        ("reject", {"note": "Come on Monday"}, "rejected", "approval.rejected_by_host"),
        ("approve_from", {}, "approved_from", "approval.approved_for_later"),
    ],
)
def test_each_decision(
    approval: Approval, decision: str, more: dict[str, str], state: str, action: str
) -> None:
    visit_id = approval.ask()
    if decision == "approve_from":
        more = {"approve_from": _in(hours=1)}
    response = approval.decide(decision, **more)
    assert response.status_code == 200, response.text
    assert response.json()["state"] == state
    status = approval.status(visit_id)
    assert (status["state"], status["note"]) == (state, more.get("note"))
    assert (status["approve_from"] is not None) == (decision == "approve_from")
    assert status["decided_at"] == response.json()["decided_at"]
    # The visit itself does not change.
    assert approval.world.rows("SELECT status FROM visits")[0][0] == "checked_in"

    event = approval.world.last_event()
    assert (event.action, event.actor_type) == (action, "host_link")
    assert (str(event.actor_id), str(event.entity_id)) == (approval.host_id, visit_id)
    assert event.payload == {
        "host_id": approval.host_id,
        "status_from": "pending",
        "status_to": state,
    }
    world = approval.world
    with tenant_session(world.tenant_id, engine=world.app_engine) as session:
        assert verify_chain(session, world.tenant_id) is None


def test_a_link_takes_one_decision(approval: Approval) -> None:
    visit_id = approval.ask()
    first = approval.decide().json()
    second = approval.decide("reject")
    assert outcome(second) == outcome(approval.view()) == (409, "link_used")
    # The first answer, in case its reply was lost.
    assert {k: second.json()[k] for k in first} == first
    assert "Meera" not in second.text
    assert approval.status(visit_id)["state"] == "approved"


def test_unknown_links(approval: Approval) -> None:
    approval.ask()
    for token in ("nonsense", "x" * 22, approval.sms.token[:-1], "\x00"):
        assert outcome(approval.view(token)) == (404, "link_not_found")
        assert outcome(approval.decide(token=token)) == (404, "link_not_found")
    assert outcome(approval.view("x" * 65)) == (422, "validation_error")


def test_a_visitor_who_left_and_a_suspended_client(approval: Approval) -> None:
    visit_id = approval.ask()
    approval.entry.check_out(visit_id)
    assert outcome(approval.view()) == outcome(approval.decide()) == (409, "visit_not_open")
    approval.world.as_owner("UPDATE tenants SET status = 'suspended'")
    assert outcome(approval.view()) == (404, "link_not_found")


@pytest.mark.parametrize("delta", [{"minutes": -1}, {"hours": 24, "minutes": 1}])
def test_a_bad_time_does_not_use_up_the_link(approval: Approval, delta: dict[str, float]) -> None:
    approval.ask()
    response = approval.decide("approve_from", approve_from=_in(**delta))
    assert outcome(response) == (422, "approve_from_invalid")
    assert approval.decide().status_code == 200


@pytest.mark.parametrize(
    "body",
    [
        {"decision": "approve_from"},
        {"decision": "approve_from", "approve_from": "2027-01-01T10:00:00"},
        {"decision": "approve", "approve_from": "2027-01-01T10:00:00Z"},
        {"decision": "approve", "note": "ok"},
        {"decision": "reject", "note": "x" * 501},
        {"decision": "maybe"},
    ],
)
def test_malformed_decisions(approval: Approval, body: dict[str, str]) -> None:
    approval.ask()
    assert outcome(approval.decide(**body)) == (422, "validation_error")
    assert approval.view().status_code == 200


# Two at once


def _together(*calls: Callable[[], httpx.Response]) -> list[httpx.Response]:
    with ThreadPoolExecutor(len(calls)) as pool:
        return [f.result() for f in [pool.submit(call) for call in calls]]


def test_two_decisions_on_one_link(approval: Approval) -> None:
    visit_id = approval.ask()
    replies = _together(*[lambda d=d: approval.decide(d) for d in ("approve", "reject") * 4])
    assert sorted(r.status_code for r in replies) == [200] + [409] * 7
    won = next(r.json()["state"] for r in replies if r.status_code == 200)
    assert approval.status(visit_id)["state"] == won
    assert len(approval.events()) == 2


def test_a_decision_and_a_resend(approval: Approval) -> None:
    visit_id = approval.ask()
    approval.a_minute_later()
    token = approval.sms.token
    decided, resent = _together(
        lambda: approval.decide(token=token), lambda: approval.resend(visit_id)
    )
    assert (outcome(decided)[0], outcome(resent)) in [
        (200, (409, "approval_already_decided")),
        (410, (200, "None")),
    ]


def test_two_resends(approval: Approval) -> None:
    visit_id = approval.ask()
    approval.a_minute_later()
    colleague = Entry.begin(approval.world, approval.world.add_guard(), device=uuid.uuid4())
    other = Approval(colleague, approval.host_id, approval.sms)
    replies = _together(lambda: approval.resend(visit_id), lambda: other.resend(visit_id))
    assert sorted(outcome(r) for r in replies) == [(200, "None"), (429, "link_resend_too_soon")]
    live = "SELECT count(*) FROM approval_links WHERE replaced_at IS NULL"
    assert approval.world.rows(live)[0][0] == 1


def test_an_overdue_request_is_closed_once(approval: Approval) -> None:
    visit_id = approval.ask()
    approval.overdue()
    path, token = f"/visits/{visit_id}/approval", approval.entry.token
    reads = [lambda: approval.world.get(path, token), lambda: approval.decide()] * 4
    replies = _together(*reads)
    assert {r.json()["state"] for r in replies if r.status_code == 200} == {"expired"}
    assert {outcome(r) for r in replies if r.status_code != 200} == {(410, "link_expired")}
    assert approval.events() == ["approval.link_sent", "approval.expired"]
