"""Visitor OTP: send, verify, limits and the override gate."""

import uuid
from typing import Any

import pytest

from app.security import AccessClaims, new_access_token
from app.settings import get_settings
from tests.entry import NOTE, Entry, new_mobile, outcome
from tests.helpers import World, wrong


def _age_sends(world: World, seconds: int) -> None:
    world.as_owner(
        "UPDATE otp_challenges SET created_at = created_at - make_interval(secs => :s) "
        "WHERE purpose = 'visitor_check_in'",
        s=seconds,
    )


def _challenge(world: World) -> Any:
    return world.rows(
        "SELECT * FROM otp_challenges WHERE purpose = 'visitor_check_in' "
        "ORDER BY created_at DESC LIMIT 1"
    )[0]


def test_send_and_verify(entry: Entry) -> None:
    world = entry.world
    assert entry.send(entry.mobile.removeprefix("+91")).json() == {"otp": "sent"}
    to, code = world.sms.sent[-1]
    assert (to, len(code)) == (entry.mobile, 6)
    challenge = _challenge(world)
    assert (challenge.expires_at - challenge.created_at).total_seconds() == 300
    sent = world.last_event()
    assert (sent.action, sent.entity_id) == ("otp.sent", challenge.id)
    assert sent.payload == {"method": "visitor_sms"}

    response = entry.verify(code)
    assert response.status_code == 200
    assert response.json()["overridden"] is False
    assert response.headers["cache-control"] == "no-store"
    event = world.last_event()
    assert (event.action, event.entity_id) == ("otp.verified", challenge.id)
    # The code works once.
    assert outcome(entry.verify(code)) == (400, "visitor_otp_expired")


def test_works_with_the_policy_off_too(entry: Entry) -> None:
    assert entry.otp_token()


def test_three_wrong_tries_kill_the_code(entry: Entry) -> None:
    entry.send()
    good = entry.world.sms.last_code
    for attempt in (1, 2, 3):
        assert outcome(entry.verify(wrong(good))) == (400, "visitor_otp_invalid")
        assert entry.world.last_event().action == "otp.failed"
        assert entry.world.last_event().payload == {
            "method": "visitor_sms",
            "reason_code": "wrong_code",
            "attempt": attempt,
        }
    assert outcome(entry.verify(good)) == (400, "visitor_otp_too_many_attempts")
    entry.send()
    assert entry.verify(entry.world.sms.last_code).status_code == 200


def test_code_expires(entry: Entry) -> None:
    entry.send()
    entry.world.as_owner("UPDATE otp_challenges SET expires_at = now() - interval '1 second'")
    assert outcome(entry.verify(entry.world.sms.last_code)) == (400, "visitor_otp_expired")
    assert entry.world.last_event().payload["reason_code"] == "expired"


def test_code_is_bound_to_the_mobile_and_the_device(entry: Entry) -> None:
    world = entry.world
    entry.send()
    code = world.sms.last_code
    assert outcome(entry.verify(code, mobile=new_mobile())) == (400, "visitor_otp_expired")
    other = Entry.begin(world, world.add_guard(), device=uuid.uuid4())
    assert outcome(other.verify(code, mobile=entry.mobile)) == (400, "visitor_otp_expired")
    assert entry.verify(code).status_code == 200


def test_mobile_limit(entry: Entry) -> None:
    for _ in range(5):
        assert entry.send().status_code == 200
    assert outcome(entry.send()) == (429, "visitor_otp_rate_limited")
    # The limit is per mobile, so another phone does not help and another visitor is fine.
    other = Entry.begin(entry.world, entry.world.add_guard(), device=uuid.uuid4())
    assert outcome(other.send(entry.mobile)) == (429, "visitor_otp_rate_limited")
    assert entry.send(new_mobile()).status_code == 200
    _age_sends(entry.world, 3601)
    assert entry.send().status_code == 200


def test_device_limit_does_not_block_guard_sign_in(
    entry: Entry, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = entry.world
    assert get_settings().visitor_otp_sends_per_device_per_hour == 60
    monkeypatch.setattr(get_settings(), "visitor_otp_sends_per_device_per_hour", 12)
    for _ in range(12):
        assert entry.send(new_mobile()).status_code == 200
    assert outcome(entry.send(new_mobile())) == (429, "visitor_otp_rate_limited")
    # 12 is over the guard limit of 10 on one phone; visitor sends must not count there.
    assert world.login(world.add_guard()).json()["otp"] == "sent"
    other = Entry.begin(world, world.add_guard(), device=uuid.uuid4())
    assert other.send().status_code == 200


def test_sms_failure_is_reported(entry: Entry) -> None:
    entry.world.sms.fail = True
    assert outcome(entry.send()) == (503, "visitor_sms_unavailable")


def test_needs_a_full_guard_token_and_a_live_session(entry: Entry) -> None:
    world, body = entry.world, {"mobile": entry.mobile}
    assert world.post("/otp/send", body).status_code == 401
    assert outcome(world.post("/otp/send", body, world.admin_token())) == (403, "forbidden")
    fresh = world.add_guard(settled=False)
    limited = world.sign_in(fresh, device=uuid.uuid4())["access_token"]
    assert outcome(world.post("/otp/send", body, limited)) == (403, "pin_change_required")
    no_session = new_access_token(
        AccessClaims(tenant_id=world.tenant_id, user_id=world.guard.user_id, role="guard")
    )
    assert outcome(world.post("/otp/send", body, no_session)) == (401, "session_ended")


# Override


@pytest.fixture
def required(entry: Entry) -> Entry:
    entry.world.set("otp_at_check_in", "true")
    return entry


def test_override_is_refused_too_early(required: Entry) -> None:
    assert outcome(required.override()) == (409, "override_too_early")
    required.send()
    assert outcome(required.override()) == (409, "override_too_early")
    _age_sends(required.world, 55)
    assert outcome(required.override()) == (409, "override_too_early")
    assert "otp.override" not in required.world.actions()


def test_override_after_two_sends(required: Entry) -> None:
    required.send()
    required.send()
    response = required.override(reason_code="phone_off_or_no_signal")
    assert response.status_code == 200
    assert response.json()["overridden"] is True
    challenge = _challenge(required.world)
    assert challenge.override_reason == "phone_off_or_no_signal"
    assert challenge.override_note == NOTE
    event = required.world.last_event()
    assert (event.action, event.entity_id) == ("otp.override", challenge.id)
    assert event.payload == {"reason_code": "phone_off_or_no_signal"}
    # The code can no longer be verified as well.
    assert outcome(required.verify(required.world.sms.last_code)) == (400, "visitor_otp_expired")


def test_override_after_sixty_seconds(required: Entry) -> None:
    required.send()
    _age_sends(required.world, 60)
    assert required.override().status_code == 200


def test_override_works_when_the_sms_provider_is_down(required: Entry) -> None:
    required.world.sms.fail = True
    required.send()
    required.send()
    assert required.override().status_code == 200


def test_an_earlier_visit_does_not_open_the_override(required: Entry) -> None:
    required.send()
    assert required.visit(otp_token=required.otp_token()).status_code == 201
    _age_sends(required.world, 120)
    assert outcome(required.override()) == (409, "override_too_early")
    required.send()
    assert outcome(required.override()) == (409, "override_too_early")
    # Nor does a send from hours ago.
    _age_sends(required.world, 3700)
    assert outcome(required.override()) == (409, "override_too_early")


@pytest.mark.parametrize(
    "changes",
    [
        {"reason_code": "in_a_hurry"},
        {"reason_code": None},
        {"note": ""},
        {"note": "   "},
        {"note": None},
        {"note": "x" * 501},
        {"note": "a\x00b"},
    ],
)
def test_override_needs_a_known_reason_and_a_note(
    required: Entry, changes: dict[str, str | None]
) -> None:
    required.send()
    required.send()
    assert outcome(required.override(**changes)) == (422, "validation_error")


def test_override_only_where_otp_is_required(required: Entry) -> None:
    required.send()
    required.send()
    required.world.set("otp_at_check_in", "false")
    assert outcome(required.override()) == (409, "otp_not_required")
