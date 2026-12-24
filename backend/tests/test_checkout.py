"""Check-out, force-out, the card's photo and the on-site list."""

import json
import logging
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.db import tenant_session
from app.services.audit import verify_chain
from tests.entry import JPEG, NOTE, Entry, new_mobile, outcome
from tests.helpers import World

OUT = "check_out"


@pytest.fixture
def inside(entry: Entry) -> str:
    """The ID of the entry's visitor's open visit."""
    return str(entry.visit().json()["id"])


def _override(entry: Entry) -> str:
    entry.send(purpose=OUT)
    entry.send(purpose=OUT)
    response = entry.override(purpose=OUT)
    assert response.status_code == 200, response.text
    return str(response.json()["otp_token"])


# Lookup and card


def test_the_card(entry: Entry) -> None:
    world, host_id = entry.world, uuid.uuid4()
    world.as_owner(
        "INSERT INTO hosts (id, tenant_id, name) VALUES (:id, :t, 'Asha Rao')",
        id=host_id,
        t=world.tenant_id,
    )
    first = entry.visit(host_id=str(host_id)).json()
    second = entry.visit(visitor_name="Anil Nair", visitor_company=None).json()
    response = entry.find_open(mobile=entry.mobile.removeprefix("+91"))
    assert response.headers["cache-control"] == "no-store"
    common = {"visitor_type": "vendor", "gate_name": "Main gate"}
    # Two people with one mobile: the newest first, and the guard picks.
    assert response.json() == {
        "visits": [
            common
            | {
                "visit_id": second["id"],
                "visitor_name": "Anil Nair",
                "visitor_company": None,
                "host_name": None,
                "check_in_at": second["check_in_at"],
            },
            common
            | {
                "visit_id": first["id"],
                "visitor_name": "Meera Nair",
                "visitor_company": "Nair Tools",
                "host_name": "Asha Rao",
                "check_in_at": first["check_in_at"],
            },
        ]
    }


def test_nobody_inside(entry: Entry, inside: str) -> None:
    assert outcome(entry.find_open(mobile=new_mobile())) == (404, "no_open_visit")
    assert outcome(entry.find_open(mobile="12")) == (422, "mobile_invalid")
    assert outcome(entry.find_open(mobile="98x")) == (422, "mobile_invalid")
    entry.check_out(inside)
    assert outcome(entry.find_open()) == (404, "no_open_visit")


def test_the_photo_on_the_card(entry: Entry, inside: str) -> None:
    world = entry.world
    response = world.get(f"/visits/{inside}/photo", entry.token)
    assert (response.status_code, response.content) == (200, JPEG)
    assert response.headers["content-type"] == "image/jpeg"
    assert response.headers["cache-control"] == "no-store"
    event = world.last_event()
    assert (event.action, str(event.entity_id), event.payload) == ("photo.viewed", inside, {})
    assert event.actor_id == world.guard.user_id

    entry.check_out(inside)
    events = len(world.actions())
    closed = world.get(f"/visits/{inside}/photo", entry.token)
    unknown = world.get(f"/visits/{uuid.uuid4()}/photo", entry.token)
    assert outcome(closed) == outcome(unknown) == (404, "visit_not_found")
    assert len(world.actions()) == events


def test_a_missing_photo_file_does_not_break_the_card(entry: Entry, inside: str) -> None:
    entry.world.as_owner("UPDATE visits SET photo_path = 'gone.jpg'")
    response = entry.world.get(f"/visits/{inside}/photo", entry.token)
    assert outcome(response) == (404, "photo_not_found")
    assert "photo.viewed" not in entry.world.actions()


# Check-out


def test_check_out_without_otp(entry: Entry, inside: str) -> None:
    world = entry.world
    response = entry.check_out(inside, otp_token="ignored")  # noqa: S106
    assert response.status_code == 200
    visit = world.rows("SELECT * FROM visits")[0]
    shift = world.rows("SELECT * FROM shifts")[0]
    assert response.json() == {
        "id": inside,
        "status": "checked_out",
        "check_out_at": response.json()["check_out_at"],
        "check_out_gate_id": str(world.gate_id),
        "check_out_shift_id": str(shift.id),
        "check_out_method": "mobile_lookup",
        "otp_status_out": "not_required",
    }
    assert (visit.status, visit.check_out_method) == ("checked_out", "mobile_lookup")
    assert visit.check_out_by == world.guard.user_id
    assert visit.check_out_at > visit.check_in_at
    assert (visit.force_out_reason, visit.photo_out_path) == (None, None)
    event = world.last_event()
    assert (event.action, str(event.entity_id)) == ("visit.checked_out", inside)
    assert event.payload == {
        "gate_id": str(world.gate_id),
        "shift_id": str(shift.id),
        "status_from": "checked_in",
        "status_to": "checked_out",
        "check_out_method": "mobile_lookup",
        "otp_status": "not_required",
    }
    with tenant_session(world.tenant_id, engine=world.app_engine) as session:
        assert verify_chain(session, world.tenant_id) is None


def test_leaving_by_another_gate_of_the_same_site(entry: Entry, inside: str) -> None:
    world = entry.world
    other = Entry.begin(world, world.add_guard(), device=uuid.uuid4(), gate_id=world.other_gate_id)
    other.mobile = entry.mobile
    # The card shows where the visitor came in.
    assert other.find_open().json()["visits"][0]["gate_name"] == "Main gate"
    assert other.check_out(inside).json()["check_out_gate_id"] == str(world.other_gate_id)
    visit = world.rows("SELECT * FROM visits")[0]
    assert (visit.gate_id, visit.check_out_gate_id) == (world.gate_id, world.other_gate_id)
    exit_shift = world.rows("SELECT id FROM shifts WHERE gate_id = :g", g=world.other_gate_id)
    assert visit.check_out_shift_id == exit_shift[0].id
    assert visit.shift_id != visit.check_out_shift_id


def test_another_site_sees_and_closes_nothing(entry: Entry, inside: str) -> None:
    world, far = entry.world, Entry.at_another_site(entry.world)
    far.mobile = entry.mobile
    assert outcome(far.find_open()) == (404, "no_open_visit")
    assert outcome(far.send(purpose=OUT)) == (404, "no_open_visit")
    for response in (
        far.check_out(inside),
        far.force_out(inside),
        world.get(f"/visits/{inside}/photo", far.token),
    ):
        assert outcome(response) == (404, "visit_not_found")
    empty: dict[str, object] = {"visits": [], "next_cursor": None, "total": 0}
    assert world.get("/visits/on-site", far.token).json() == empty
    assert world.rows("SELECT status FROM visits")[0].status == "checked_in"


def test_the_mobile_must_be_the_visits_own(entry: Entry, inside: str) -> None:
    assert outcome(entry.check_out(inside, mobile=new_mobile())) == (404, "visit_not_found")
    assert outcome(entry.check_out(inside, mobile="abc")) == (422, "mobile_invalid")
    assert outcome(entry.check_out(str(uuid.uuid4()))) == (404, "visit_not_found")
    assert entry.check_out(inside, mobile=f"0{entry.mobile[3:]}").status_code == 200


def test_closing_needs_an_open_shift(entry: Entry, inside: str) -> None:
    entry.world.post("/shifts/end", token=entry.token)
    assert outcome(entry.check_out(inside)) == (409, "no_open_shift")
    assert outcome(entry.force_out(inside)) == (409, "no_open_shift")
    # Looking does not.
    assert entry.find_open().status_code == 200


# OTP at check-out


def test_the_policy_applies_to_a_visitor_already_inside(entry: Entry, inside: str) -> None:
    world = entry.world
    world.set("otp_at_check_out", "true")
    assert outcome(entry.find_open()) == (403, "otp_required")
    assert outcome(entry.check_out(inside)) == (403, "otp_required")
    assert outcome(entry.find_open("nonsense")) == (403, "otp_token_invalid")
    token = entry.otp_token(OUT)
    sent = world.rows("SELECT payload FROM audit_events WHERE action = 'otp.sent' ORDER BY seq")
    assert sent[-1].payload == {"method": "visitor_sms_check_out"}
    assert entry.find_open(token).json()["visits"][0]["visit_id"] == inside
    assert entry.check_out(inside, otp_token=token).json()["otp_status_out"] == "verified"
    visit = world.rows("SELECT * FROM visits")[0]
    assert visit.otp_out_verified_at is not None
    assert (visit.otp_status_in, visit.otp_out_override_reason) == ("not_required", None)

    # The token is used up, and switching the policy off applies at once too.
    again = entry.visit().json()["id"]
    assert outcome(entry.check_out(again, otp_token=token)) == (403, "otp_token_invalid")
    world.set("otp_at_check_out", "false")
    assert entry.check_out(again).json()["otp_status_out"] == "not_required"


def test_entry_and_exit_tokens_are_not_interchangeable(entry: Entry, inside: str) -> None:
    entry.world.set("otp_at_check_in", "true")
    entry.world.set("otp_at_check_out", "true")
    entry_token, exit_token = entry.otp_token(), entry.otp_token(OUT)
    assert outcome(entry.find_open(entry_token)) == (403, "otp_token_invalid")
    assert outcome(entry.check_out(inside, otp_token=entry_token)) == (403, "otp_token_invalid")
    assert outcome(entry.lookup(exit_token)) == (403, "otp_token_invalid")
    assert outcome(entry.visit(otp_token=exit_token)) == (403, "otp_token_invalid")
    # Nor does the code of one work for the other.
    entry.send(purpose=OUT)
    code = entry.world.sms.last_code
    assert outcome(entry.verify(code)) == (400, "visitor_otp_expired")
    assert entry.verify(code, purpose=OUT).status_code == 200


def test_no_otp_for_someone_who_is_not_inside(entry: Entry) -> None:
    sent = len(entry.world.sms.sent)
    assert outcome(entry.send(purpose=OUT)) == (404, "no_open_visit")
    assert outcome(entry.verify("123456", purpose=OUT)) == (404, "no_open_visit")
    assert outcome(entry.override(purpose=OUT)) == (404, "no_open_visit")
    assert len(entry.world.sms.sent) == sent


def test_a_busy_entry_does_not_block_the_exit(entry: Entry, inside: str) -> None:
    for _ in range(5):
        assert entry.send().status_code == 200
    assert outcome(entry.send()) == (429, "visitor_otp_rate_limited")
    for _ in range(5):
        assert entry.send(purpose=OUT).status_code == 200
    assert outcome(entry.send(purpose=OUT)) == (429, "visitor_otp_rate_limited")


def test_override_needs_a_new_photo(entry: Entry, inside: str) -> None:
    world = entry.world
    assert entry.send(purpose=OUT).status_code == 200
    assert outcome(entry.override(purpose=OUT)) == (409, "otp_not_required")
    world.set("otp_at_check_out", "true")
    # Entry sends do not open the exit's override.
    entry.send()
    assert outcome(entry.override(purpose=OUT)) == (409, "override_too_early")
    token = _override(entry)
    assert entry.find_open(token).status_code == 200
    assert outcome(entry.check_out(inside, otp_token=token)) == (409, "photo_required")
    unknown = str(uuid.uuid4())
    refused = entry.check_out(inside, otp_token=token, photo_token=unknown)
    assert outcome(refused) == (409, "photo_invalid")

    photo = entry.photo()
    closed = entry.check_out(inside, otp_token=token, photo_token=photo)
    assert closed.json()["otp_status_out"] == "overridden"
    visit = world.rows("SELECT * FROM visits")[0]
    assert (visit.otp_out_override_reason, visit.otp_out_override_note) == (
        "sms_not_received",
        NOTE,
    )
    assert visit.photo_out_path == f"{world.tenant_id}/{photo}.jpg"
    assert visit.photo_out_path != visit.photo_path
    assert (visit.otp_override_reason, visit.otp_out_verified_at) == (None, None)
    assert world.last_event().payload["otp_status"] == "overridden"
    # The photo is used up.
    assert outcome(entry.visit(photo_token=photo)) == (409, "photo_invalid")


# Country codes


def test_check_out_after_the_country_code_was_removed(entry: Entry) -> None:
    world = entry.world
    entry.mobile = "+971501234567"
    world.set("allowed_country_codes", "+91,+971")
    visit_id = entry.visit().json()["id"]
    world.set("allowed_country_codes", "+91")
    world.set("otp_at_check_out", "true")
    assert outcome(entry.lookup()) == (422, "country_code_not_allowed")
    assert outcome(entry.visit()) == (422, "country_code_not_allowed")

    for typed in ("+971 50 123 4567", "501234567"):
        assert outcome(entry.find_open(mobile=typed)) == (403, "otp_required")
        assert entry.send(typed, purpose=OUT).status_code == 200
        assert world.sms.sent[-1][0] == "+971501234567"
        verified = entry.verify(world.sms.last_code, typed, purpose=OUT)
        token = verified.json()["otp_token"]
        found = entry.find_open(token, mobile=typed).json()["visits"]
        assert [v["visit_id"] for v in found] == [visit_id]
    assert entry.check_out(visit_id, mobile="501234567", otp_token=token).status_code == 200
    assert outcome(entry.visit()) == (422, "country_code_not_allowed")


def test_a_number_that_fits_two_countries(entry: Entry) -> None:
    world = entry.world
    world.set("allowed_country_codes", "+91,+1,+7")
    visits = {
        mobile: entry.visit(mobile=mobile).json()["id"]
        for mobile in ("+919876543210", "+19876543210", "+79876543210")
    }

    def found(typed: str) -> list[str]:
        return [v["visit_id"] for v in entry.find_open(mobile=typed).json()["visits"]]

    # The client's usual code wins; with none of them, the guard must type it.
    assert found("9876543210") == [visits["+919876543210"]]
    world.set("allowed_country_codes", "+44")
    assert outcome(entry.find_open(mobile="9876543210")) == (422, "country_code_needed")
    for mobile, visit_id in visits.items():
        assert found(mobile) == [visit_id]


# Force-out


@pytest.mark.parametrize(
    ("reason", "note"),
    [
        ("left_unseen", None),
        ("otp_not_possible", None),
        ("duplicate_entry", "Entered twice"),
        ("other", "Left with the ambulance"),
    ],
)
def test_force_out(entry: Entry, inside: str, reason: str, note: str | None) -> None:
    world = entry.world
    # It is the way out when the visitor cannot get an OTP.
    world.set("otp_at_check_out", "true")
    response = entry.force_out(inside, reason=reason, note=note)
    assert response.status_code == 200
    assert response.json()["check_out_method"] == "force_out"
    assert response.json()["otp_status_out"] is None
    visit = world.rows("SELECT * FROM visits")[0]
    assert (visit.status, visit.force_out_reason, visit.force_out_note) == (
        "checked_out",
        reason,
        note,
    )
    assert visit.check_out_by == world.guard.user_id
    assert visit.check_out_gate_id == world.gate_id
    event = world.last_event()
    assert (event.action, str(event.entity_id)) == ("visit.force_out", inside)
    assert event.payload == {
        "gate_id": str(world.gate_id),
        "shift_id": str(visit.check_out_shift_id),
        "status_from": "checked_in",
        "status_to": "checked_out",
        "check_out_method": "force_out",
        "reason_code": reason,
    }


@pytest.mark.parametrize(
    "body",
    [
        {"reason": None},
        {"reason": "in_a_hurry"},
        {"reason": "other"},
        {"reason": "other", "note": "  "},
        {"reason": "left_unseen", "note": "x" * 501},
    ],
)
def test_force_out_needs_a_reason(entry: Entry, inside: str, body: dict[str, str | None]) -> None:
    assert outcome(entry.force_out(inside, **body)) == (422, "validation_error")
    assert entry.world.rows("SELECT status FROM visits")[0].status == "checked_in"


@pytest.mark.parametrize(
    ("change", "constraint"),
    [
        ("status = 'checked_out'", "visits_check_out_check"),
        ("check_out_at = now()", "visits_check_out_check"),
        (
            "status = 'checked_out', check_out_at = now(), check_out_method = 'force_out'",
            "visits_force_out_check",
        ),
        (
            "status = 'checked_out', check_out_at = now(), check_out_method = 'force_out', "
            "force_out_reason = 'other'",
            "visits_force_out_check",
        ),
        ("force_out_reason = 'bored'", "visits_force_out"),
        ("otp_status_out = 'overridden'", "visits_override_out_check"),
    ],
)
def test_the_database_checks_an_exit_too(
    entry: Entry, inside: str, change: str, constraint: str
) -> None:
    with pytest.raises(IntegrityError, match=constraint):
        entry.world.as_owner(f"UPDATE visits SET {change}")  # noqa: S608


# Closing once


def test_a_closed_visit_cannot_be_closed_again(entry: Entry, inside: str) -> None:
    assert entry.check_out(inside).status_code == 200
    assert outcome(entry.check_out(inside)) == (409, "visit_not_open")
    assert outcome(entry.force_out(inside)) == (409, "visit_not_open")


def test_only_one_of_many_closes_the_visit(entry: Entry, inside: str) -> None:
    guards = [entry]
    for _ in range(3):
        colleague = Entry.begin(entry.world, entry.world.add_guard(), device=uuid.uuid4())
        colleague.mobile = entry.mobile
        guards.append(colleague)
    ways = [guards[0].check_out, guards[1].force_out, guards[2].check_out, guards[3].force_out]
    with ThreadPoolExecutor(4) as pool:
        responses = list(pool.map(lambda close: close(inside), ways))
    assert sorted(r.status_code for r in responses) == [200, 409, 409, 409]
    assert {outcome(r) for r in responses if r.status_code == 409} == {(409, "visit_not_open")}
    closing = [a for a in entry.world.actions() if a in ("visit.checked_out", "visit.force_out")]
    assert len(closing) == 1


@pytest.mark.parametrize("way", ["check_out", "force_out"])
def test_a_retry_gets_the_same_answer(entry: Entry, inside: str, way: str) -> None:
    close, key = getattr(entry, way), str(uuid.uuid4())
    first = close(inside, key)
    events = len(entry.world.actions())
    entry.world.post("/shifts/end", token=entry.token)
    again = close(inside, key)
    assert (again.status_code, again.json()) == (200, first.json())
    assert len(entry.world.actions()) == events + 1  # shift.ended only


def test_a_key_is_for_one_action_on_one_visit(entry: Entry, inside: str) -> None:
    other, key = entry.visit(visitor_name="Anil Nair").json()["id"], str(uuid.uuid4())
    assert entry.check_out(inside, key).status_code == 200
    reused = (409, "idempotency_key_reused")
    assert outcome(entry.check_out(other, key)) == reused
    assert outcome(entry.force_out(inside, key)) == reused
    assert outcome(entry.post_visit(entry.body(), key)) == reused
    assert outcome(entry.check_out(other, "short")) == (422, "validation_error")


# On-site list


def test_the_on_site_list(entry: Entry) -> None:
    world = entry.world
    visits = [entry.visit(mobile=new_mobile()).json() for _ in range(5)]
    entry.force_out(visits[0]["id"])
    newest_first = [v["id"] for v in reversed(visits[1:])]

    page = world.get("/visits/on-site?limit=3", entry.token)
    assert page.headers["cache-control"] == "no-store"
    assert page.json()["total"] == 4
    assert page.json()["visits"][0] == {
        "visit_id": visits[4]["id"],
        "visitor_name": "Meera Nair",
        "visitor_company": "Nair Tools",
        "visitor_type": "vendor",
        "gate_name": "Main gate",
        "check_in_at": visits[4]["check_in_at"],
    }
    rest = world.get(f"/visits/on-site?limit=3&cursor={page.json()['next_cursor']}", entry.token)
    assert rest.json()["next_cursor"] is None
    listed = [v["visit_id"] for v in page.json()["visits"] + rest.json()["visits"]]
    assert listed == newest_first
    whole = world.get("/visits/on-site?limit=4", entry.token).json()
    assert (len(whole["visits"]), whole["next_cursor"]) == (4, None)


@pytest.mark.parametrize("query", ["limit=0", "limit=201", "cursor=x", "cursor=MjAyNiB4"])
def test_a_bad_page_is_refused(entry: Entry, query: str) -> None:
    response = entry.world.get(f"/visits/on-site?{query}", entry.token)
    assert outcome(response) == (422, "validation_error")


# Who may call, and privacy


def test_guards_only(world: World) -> None:
    visit = f"/visits/{uuid.uuid4()}"
    key = {"Idempotency-Key": str(uuid.uuid4())}
    calls: list[Callable[[str | None], httpx.Response]] = [
        lambda token: world.post("/checkout/lookup", {"mobile": "9876543210"}, token),
        lambda token: world.post(f"{visit}/check-out", {"mobile": "9876543210"}, token, key),
        lambda token: world.post(f"{visit}/force-out", {"reason_code": "left_unseen"}, token, key),
        lambda token: world.get(f"{visit}/photo", token),
        lambda token: world.get("/visits/on-site", token),
    ]
    unsettled = world.sign_in(world.add_guard(settled=False), device=uuid.uuid4())["access_token"]
    for call in calls:
        assert outcome(call(None)) == (401, "not_authenticated")
        assert outcome(call(world.admin_token())) == (403, "forbidden")
        assert outcome(call(unsettled)) == (403, "pin_change_required")


def test_nothing_personal_is_kept_or_logged(
    entry: Entry, inside: str, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    world = entry.world
    other = entry.visit(visitor_name="Anil Nair").json()["id"]
    world.set("otp_at_check_out", "true")
    token = _override(entry)
    entry.find_open(token)
    refused = entry.visit()
    assert outcome(refused) == (409, "already_checked_in")
    entry.check_out(inside, otp_token=token, photo_token=entry.photo())
    entry.force_out(other, reason="other", note="Left by the canteen door")
    world.get("/visits/on-site", entry.token)
    with tenant_session(world.tenant_id, engine=world.app_engine) as session:
        stored = session.execute(
            text(
                "SELECT (SELECT string_agg(payload::text, ' ') FROM audit_events) || "
                "(SELECT string_agg(response::text, ' ') FROM idempotency_keys)"
            )
        ).scalar_one()
    output = capfd.readouterr()
    kept = stored + caplog.text + output.out + output.err + json.dumps(refused.json())
    for personal in (entry.mobile[3:], "Nair", "Meera", NOTE, "canteen", token):
        assert personal not in kept
