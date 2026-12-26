"""Asking the host: at check-in, resending, limits, expiry and what the guard sees."""

import uuid
from datetime import datetime, timedelta

import pytest

from app.db import tenant_session
from app.services import hosts
from app.services.audit import verify_chain
from app.settings import get_settings
from tests.approval import HOST_MOBILE, Approval
from tests.entry import Entry, new_mobile, outcome


@pytest.fixture
def approval(entry: Entry) -> Approval:
    return Approval.begin(entry)


# At check-in


def test_choosing_a_host_sends_one_link(approval: Approval) -> None:
    world = approval.world
    before = len(world.actions())
    visit_id = approval.ask()
    to, params = approval.sms.links[0]
    assert (len(approval.sms.links), to) == (1, HOST_MOBILE)
    assert set(params) == {"site", "link"}
    assert params["site"] == "Plant"
    assert params["link"] == f"http://localhost:5173/a/#{approval.sms.token}"
    assert len(approval.sms.token) == 22

    status = approval.status(visit_id)
    assert status == {
        "visit_id": visit_id,
        "state": "pending",
        "host_id": approval.host_id,
        "host_name": "Asha Rao",
        "approve_from": None,
        "note": None,
        "decided_at": None,
        "expires_at": status["expires_at"],
        "links_sent": 1,
        "last_sent_at": status["last_sent_at"],
        "sms_status": "sent",
    }
    waited = datetime.fromisoformat(status["expires_at"]) - datetime.fromisoformat(
        status["last_sent_at"]
    )
    assert waited == timedelta(minutes=30)
    assert world.rows("SELECT approval_method FROM visits")[0][0] == "host_link"
    assert world.rows("SELECT sms_provider FROM approval_links")[0][0] == "fake"

    events = world.rows("SELECT * FROM audit_events ORDER BY seq")[before:]
    assert [e.action for e in events] == [
        "visit.created",
        "visit.checked_in",
        "approval.link_sent",
    ]
    assert events[2].payload == {"host_id": approval.host_id}
    assert (events[2].actor_type, str(events[2].entity_id)) == ("guard", visit_id)


def test_without_a_host_or_their_mobile_nobody_is_asked(approval: Approval) -> None:
    visit_id = str(approval.entry.visit().json()["id"])
    status = approval.status(visit_id)
    assert (status["state"], status["links_sent"], status["sms_status"]) == ("none", 0, None)
    approval.world.as_owner("UPDATE hosts SET mobile = NULL")
    silent = str(approval.entry.visit(host_id=approval.host_id, mobile=new_mobile()).json()["id"])
    assert approval.status(silent)["state"] == "none"
    assert approval.sms.links == []
    assert outcome(approval.resend(visit_id)) == (409, "approval_not_requested")


def test_a_retry_sends_no_second_link(approval: Approval) -> None:
    body, key = approval.entry.body(host_id=approval.host_id), str(uuid.uuid4())
    first = approval.entry.post_visit(body, key)
    assert approval.entry.post_visit(body, key).json() == first.json()
    assert len(approval.sms.links) == 1
    assert approval.world.rows("SELECT count(*) FROM approval_links")[0][0] == 1


def test_the_host_must_belong_to_the_site(approval: Approval) -> None:
    there = Entry.at_another_site(approval.world)
    far = approval.world.rows("SELECT id FROM sites WHERE name = 'Second plant'")[0].id
    engine, tenant_id = approval.world.owner_engine, approval.world.tenant_id
    host = hosts.create_host(engine, tenant_id, name="Far", mobile=HOST_MOBILE, site_id=far)
    assert outcome(approval.entry.visit(host_id=str(host))) == (404, "host_not_found")
    assert there.visit(host_id=str(host)).status_code == 201


def test_a_failed_sms_does_not_stop_the_check_in(approval: Approval) -> None:
    approval.sms.fail = True
    visit_id = approval.ask()
    assert (approval.status(visit_id)["state"], approval.status(visit_id)["sms_status"]) == (
        "pending",
        "failed",
    )
    assert approval.world.rows("SELECT sms_provider FROM approval_links")[0][0] is None


@pytest.mark.parametrize("answer", [None, "approve", "approve_from", "reject", "expire"])
def test_check_out_never_looks_at_the_approval(approval: Approval, answer: str | None) -> None:
    visit_id = approval.ask()
    if answer == "expire":
        approval.overdue()
        assert approval.status(visit_id)["state"] == "expired"
    elif answer == "approve_from":
        later = (datetime.now().astimezone() + timedelta(hours=2)).isoformat()
        assert approval.decide(answer, approve_from=later).status_code == 200
    elif answer:
        assert approval.decide(answer).status_code == 200
    assert approval.entry.check_out(visit_id).status_code == 200


# Resending


def test_resend_replaces_the_link(approval: Approval) -> None:
    visit_id = approval.ask()
    old = approval.sms.token
    assert outcome(approval.resend(visit_id)) == (429, "link_resend_too_soon")
    approval.a_minute_later()
    key = str(uuid.uuid4())
    response = approval.resend(visit_id, key)
    assert response.status_code == 200
    assert (response.json()["state"], response.json()["links_sent"]) == ("pending", 2)
    assert approval.sms.token != old
    # The same key again answers the same and sends nothing.
    assert approval.resend(visit_id, key).json() == response.json()
    assert len(approval.sms.links) == 2

    assert outcome(approval.view(old)) == outcome(approval.decide(token=old))
    assert outcome(approval.view(old)) == (410, "link_replaced")
    assert approval.view().status_code == 200
    event = approval.world.last_event()
    assert event.action == "approval.link_resent"
    assert event.payload == {"host_id": approval.host_id, "attempt": 2}


def test_links_per_visit_are_limited(approval: Approval) -> None:
    visit_id = approval.ask()
    for _ in range(4):
        approval.a_minute_later()
        assert approval.resend(visit_id).status_code == 200
    approval.a_minute_later()
    assert outcome(approval.resend(visit_id)) == (429, "link_limit_reached")
    # The last link still works.
    assert approval.view().status_code == 200


def test_links_per_host_are_limited(approval: Approval, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "approval_links_per_host_per_hour", 1)
    first = approval.ask()
    second = approval.ask(mobile=new_mobile())
    assert len(approval.sms.links) == 1
    status = approval.status(second)
    assert (status["state"], status["links_sent"], status["sms_status"]) == (
        "pending",
        0,
        "limited",
    )
    approval.a_minute_later()
    assert outcome(approval.resend(first)) == (429, "link_limit_reached")
    assert approval.view().status_code == 200
    approval.world.as_owner("UPDATE approval_links SET created_at = now() - interval '61 minutes'")
    assert approval.resend(second).json()["links_sent"] == 1


def test_resend_is_refused_after_an_answer_or_a_check_out(approval: Approval) -> None:
    decided, left = approval.ask(), ""
    approval.decide()
    approval.a_minute_later()
    assert outcome(approval.resend(decided)) == (409, "approval_already_decided")
    mobile = new_mobile()
    left = approval.ask(mobile=mobile)
    approval.a_minute_later()
    assert approval.entry.check_out(left, mobile=mobile).status_code == 200
    assert outcome(approval.resend(left)) == (409, "visit_not_open")
    assert outcome(approval.resend(str(uuid.uuid4()))) == (404, "visit_not_found")


@pytest.mark.parametrize("change", ["disabled", "mobile"])
def test_changing_the_host_stops_links_already_sent(approval: Approval, change: str) -> None:
    visit_id = approval.ask()
    changes = (
        hosts.HostChanges(active=False)
        if change == "disabled"
        else hosts.HostChanges(mobile="9812345679")
    )
    world = approval.world
    hosts.update_host(world.owner_engine, world.tenant_id, uuid.UUID(approval.host_id), changes)
    assert outcome(approval.decide()) == (410, "link_replaced")
    assert approval.status(visit_id)["sms_status"] == "cancelled"
    approval.a_minute_later()
    if change == "disabled":
        assert outcome(approval.resend(visit_id)) == (404, "host_not_found")
    else:
        assert approval.resend(visit_id).status_code == 200
        assert approval.sms.links[-1][0] == "+919812345679"


# Expiry


def test_an_overdue_request_expires_once(approval: Approval) -> None:
    visit_id = approval.ask()
    # A second before the end it is still open.
    approval.world.as_owner("UPDATE visit_approvals SET expires_at = now() + interval '5 seconds'")
    assert approval.view().status_code == 200
    approval.overdue()
    assert approval.status(visit_id)["state"] == "expired"
    assert approval.status(visit_id)["state"] == "expired"
    assert approval.listed() == []
    assert approval.listed("expired") == [visit_id]
    assert outcome(approval.view()) == outcome(approval.decide()) == (410, "link_expired")
    assert approval.events() == ["approval.link_sent", "approval.expired"]
    event = approval.world.last_event()
    assert (event.actor_type, event.actor_id) == ("system", None)
    assert event.payload == {"status_from": "pending", "status_to": "expired"}


@pytest.mark.parametrize("first", ["view", "decide", "list", "resend"])
def test_every_way_in_applies_the_expiry(approval: Approval, first: str) -> None:
    visit_id = approval.ask()
    approval.a_minute_later()
    approval.overdue()
    if first == "view":
        assert outcome(approval.view()) == (410, "link_expired")
    elif first == "decide":
        assert outcome(approval.decide()) == (410, "link_expired")
    elif first == "list":
        assert approval.listed() == []
    else:
        assert approval.resend(visit_id).status_code == 200
    assert approval.events().count("approval.expired") == 1


def test_resend_reopens_an_expired_request(approval: Approval) -> None:
    visit_id = approval.ask()
    approval.a_minute_later()
    approval.overdue()
    assert approval.status(visit_id)["state"] == "expired"
    assert approval.resend(visit_id).json()["state"] == "pending"
    assert approval.decide().json()["state"] == "approved"
    world = approval.world
    with tenant_session(world.tenant_id, engine=world.app_engine) as session:
        assert verify_chain(session, world.tenant_id) is None


def test_a_changed_expiry_applies_to_new_links_only(approval: Approval) -> None:
    visit_id = approval.ask()
    old = approval.status(visit_id)["expires_at"]
    approval.world.set("approval_expiry_minutes", "60")
    assert approval.status(visit_id)["expires_at"] == old
    approval.a_minute_later()
    new = approval.resend(visit_id).json()["expires_at"]
    sent = approval.status(visit_id)["last_sent_at"]
    assert datetime.fromisoformat(new) - datetime.fromisoformat(sent) == timedelta(minutes=60)


# The list


def test_the_list_holds_visitors_inside_in_that_state(approval: Approval) -> None:
    waiting = approval.ask()
    rejected = approval.ask(mobile=new_mobile(), visitor_name="Anil Nair")
    approval.decide("reject", note="Not today")
    mobile = new_mobile()
    gone = approval.ask(mobile=mobile)
    approval.entry.check_out(gone, mobile=mobile)
    approval.entry.visit(mobile=new_mobile())
    assert approval.listed() == [waiting]
    assert approval.listed("rejected") == [rejected]
    response = approval.world.get("/visits/approvals?state=rejected", approval.entry.token)
    line = response.json()["approvals"][0]
    assert (line["visitor_name"], line["host_name"]) == ("Anil Nair", "Asha Rao")
    assert (line["gate_name"], line["note"]) == ("Main gate", "Not today")
    assert "12345678" not in response.text and mobile[3:] not in response.text
    assert response.headers["cache-control"] == "no-store"


def test_the_list_has_pages(approval: Approval) -> None:
    visits = [approval.ask(mobile=new_mobile()) for _ in range(3)]
    get, token = approval.world.get, approval.entry.token
    first = get("/visits/approvals?limit=2", token).json()
    second = get(f"/visits/approvals?limit=2&cursor={first['next_cursor']}", token).json()
    listed = [a["visit_id"] for page in (first, second) for a in page["approvals"]]
    assert listed == visits[::-1]
    assert second["next_cursor"] is None
