"""One visit for the admin: full mobile, history, photos, and an audit event for every look."""

import uuid

import pytest

from tests.approval import Approval
from tests.entry import JPEG, NOTE, Entry, outcome
from tests.helpers import World
from tests.register import Register, visit_of


@pytest.fixture
def register(world: World) -> Register:
    return Register.begin(world)


def test_the_detail_has_the_full_mobile_and_is_audited(entry: Entry, register: Register) -> None:
    world = entry.world
    visit_id = visit_of(entry, id_type="pan", id_last4="391K")
    detail = register.detail(visit_id)
    assert detail["mobile"] == entry.mobile
    assert (detail["id_type"], detail["id_last4"]) == ("pan", "391K")
    assert (detail["purpose"], detail["consent_version"]) == ("Quarterly service", "v1")
    assert (detail["entry_guard"], detail["exit_guard"]) == ("Test Guard", None)
    assert (detail["closed_by_admin"], detail["closing_admin"]) == (False, None)
    assert detail["otp_entry"]["status"] == "not_required"
    assert (detail["otp_exit"], detail["approval"], detail["has_exit_photo"]) == (None, None, False)

    event = world.last_event()
    assert (event.action, event.entity_type, str(event.entity_id)) == (
        *("visit.viewed", "visit", visit_id),
    )
    assert (event.actor_type, event.actor_id) == ("admin", world.admin_id)
    assert (event.site_id, event.payload) == (world.site_id, {})
    register.detail(visit_id)
    assert world.actions().count("visit.viewed") == 2


def test_approval_history(entry: Entry, register: Register) -> None:
    approval = Approval.begin(entry)
    visit_id = approval.ask()
    approval.a_minute_later()
    assert approval.resend(visit_id).status_code == 200
    assert approval.decide("reject", note="Not today").status_code == 200
    asked = register.detail(visit_id)["approval"]
    assert (asked["state"], asked["host_name"], asked["note"]) == (
        *("rejected", "Asha Rao", "Not today"),
    )
    first, second = asked["links"]
    assert first["replaced_at"] and not first["used_at"]
    assert second["used_at"] and not second["replaced_at"]
    assert {link["sent_by"] for link in asked["links"]} == {"Test Guard"}


def test_opening_closes_an_overdue_request(entry: Entry, register: Register) -> None:
    approval = Approval.begin(entry)
    visit_id = approval.ask()
    approval.overdue()
    detail = register.detail(visit_id)
    assert (detail["approval_state"], detail["approval"]["state"]) == ("expired", "expired")
    assert entry.world.actions()[-2:] == ["approval.expired", "visit.viewed"]
    register.detail(visit_id)
    assert entry.world.actions().count("approval.expired") == 1


def test_overrides_and_both_photos(entry: Entry, register: Register) -> None:
    world = entry.world
    world.set("otp_at_check_in", "true")
    world.set("otp_at_check_out", "true")
    entry.send()
    entry.send()
    token = entry.override().json()["otp_token"]
    response = entry.visit(otp_token=token)
    assert response.status_code == 201, response.text
    visit_id = response.json()["id"]
    assert outcome(register.photo(visit_id, "exit")) == (404, "photo_not_found")
    entry.send(purpose="check_out")
    entry.send(purpose="check_out")
    token = entry.override(purpose="check_out", reason_code="other").json()["otp_token"]
    leaving = JPEG[:-2] + b"leaving\xff\xd9"
    photo = entry.upload(leaving).json()["photo_token"]
    out = entry.check_out(visit_id, otp_token=token, photo_token=photo)
    assert out.status_code == 200, out.text

    detail = register.detail(visit_id)
    assert detail["status"] == "left"
    assert detail["overridden"] and detail["has_exit_photo"]
    assert (detail["exit_guard"], detail["exit_gate_name"]) == ("Test Guard", "Main gate")
    for step, reason in (("otp_entry", "sms_not_received"), ("otp_exit", "other")):
        assert detail[step]["status"] == "overridden"
        assert (detail[step]["override_reason"], detail[step]["override_note"]) == (reason, NOTE)

    before = world.actions().count("photo.viewed")
    for which, content in (("entry", JPEG), ("exit", leaving)):
        response = register.photo(visit_id, which)
        assert (response.status_code, response.content) == (200, content)
        assert response.headers["content-type"] == "image/jpeg"
        assert response.headers["cache-control"] == "no-store"
        event = world.last_event()
        assert (event.action, event.payload, str(event.entity_id), event.site_id) == (
            *("photo.viewed", {"photo": which}, visit_id, world.site_id),
        )
    assert world.actions().count("photo.viewed") == before + 2


def test_a_missing_photo_is_not_audited_as_viewed(entry: Entry, register: Register) -> None:
    visit_id = visit_of(entry)
    entry.world.as_owner("UPDATE visits SET photo_path = 'gone/x.jpg'")
    before = entry.world.actions()
    assert outcome(register.photo(visit_id)) == (404, "photo_not_found")
    assert outcome(register.photo(visit_id, "exit")) == (404, "photo_not_found")
    assert outcome(register.photo(visit_id, "side")) == (422, "validation_error")
    assert entry.world.actions() == before


def test_force_out(entry: Entry, register: Register) -> None:
    visit_id = visit_of(entry)
    assert entry.force_out(visit_id, reason="other", note="Left by the back").status_code == 200
    detail = register.detail(visit_id)
    assert detail["status"] == "forced_out"
    assert (detail["force_out_reason"], detail["force_out_note"]) == ("other", "Left by the back")
    assert detail["otp_exit"] is None
    assert (detail["exit_guard"], detail["closing_admin"]) == ("Test Guard", None)


def test_timeline(entry: Entry, register: Register) -> None:
    approval = Approval.begin(entry)
    other = approval.ask()
    visit_id = visit_of(entry, host_id=approval.host_id)
    assert approval.decide().status_code == 200
    for _ in range(22):
        register.detail(visit_id)
    assert entry.check_out(visit_id).status_code == 200
    register.detail(other)
    timeline = register.detail(visit_id)["timeline"]
    assert [e["seq"] for e in timeline] == sorted(e["seq"] for e in timeline)
    happened = [e for e in timeline if e["action"] != "visit.viewed"]
    assert [(e["action"], e["actor_type"], e["actor_name"]) for e in happened] == [
        ("visit.created", "guard", "Test Guard"),
        ("visit.checked_in", "guard", "Test Guard"),
        ("approval.link_sent", "guard", "Test Guard"),
        ("approval.approved_by_host", "host_link", "Asha Rao"),
        ("visit.checked_out", "guard", "Test Guard"),
    ]
    assert happened[-1]["payload"]["check_out_method"] == "mobile_lookup"
    # The newest looks only, and nothing that happened is pushed out by them.
    looks = [e for e in timeline if e["action"] == "visit.viewed"]
    assert len(looks) == 20
    assert looks[0]["actor_name"] == "Test Admin"


def test_an_unknown_visit(world: World, register: Register) -> None:
    before = world.actions()
    unknown = uuid.uuid4()
    for path in ("", "/photo/entry", "/photo/exit"):
        response = world.get(f"/admin/visits/{unknown}{path}", register.token)
        assert outcome(response) == (404, "visit_not_found")
    assert world.actions() == before
