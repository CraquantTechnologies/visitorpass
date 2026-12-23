"""OTP step: expiry, wrong tries, send limits, backup codes."""

import re
import uuid

from tests.helpers import World, wrong


def _backup_code(world: World) -> str:
    response = world.post(
        f"/admin/users/{world.guard.user_id}/backup-code", token=world.admin_token()
    )
    assert response.status_code == 200
    return str(response.json()["backup_code"])


def test_wrong_otp_is_counted_and_audited(world: World) -> None:
    pending = world.pending()
    response = world.verify(pending, otp=wrong(world.sms.last_code))
    assert (response.status_code, response.json()["code"]) == (401, "otp_invalid")
    assert world.rows("SELECT attempts FROM otp_challenges")[0][0] == 1
    event = world.last_event()
    assert event.action == "otp.failed"
    assert event.payload == {"method": "sms", "reason_code": "wrong_code", "attempt": 1}
    assert world.verify(pending, otp=world.sms.last_code).status_code == 200


def test_otp_is_dead_after_three_wrong_tries(world: World) -> None:
    pending = world.pending()
    good = world.sms.last_code
    for _ in range(3):
        assert world.verify(pending, otp=wrong(good)).json()["code"] == "otp_invalid"
    response = world.verify(pending, otp=good)
    assert (response.status_code, response.json()["code"]) == (401, "otp_too_many_attempts")

    # A new OTP works, and the dead one still does not.
    assert world.post("/auth/otp/send", {"pending_token": pending}).status_code == 200
    assert world.verify(pending, otp=world.sms.last_code).status_code == 200


def test_otp_expires_after_five_minutes(world: World) -> None:
    pending = world.pending()
    left = world.rows("SELECT extract(epoch FROM expires_at - created_at) AS s FROM otp_challenges")
    assert left[0].s == 300
    world.as_owner("UPDATE otp_challenges SET expires_at = now() - interval '1 second'")
    response = world.verify(pending, otp=world.sms.last_code)
    assert (response.status_code, response.json()["code"]) == (401, "otp_expired")
    assert world.last_event().payload["reason_code"] == "expired"


def test_otp_works_once_and_only_the_newest(world: World) -> None:
    pending = world.pending()
    first = world.sms.last_code
    world.post("/auth/otp/send", {"pending_token": pending})
    second = world.sms.last_code
    if first != second:
        assert world.verify(pending, otp=first).status_code == 401
    assert world.verify(pending, otp=second).status_code == 200
    assert world.verify(pending, otp=second).json()["code"] == "otp_expired"


def test_otp_is_bound_to_the_device(world: World) -> None:
    world.pending()
    code = world.sms.last_code
    other = world.pending(device=uuid.uuid4())
    if code != world.sms.last_code:
        assert world.verify(other, otp=code).status_code == 401


def test_mobile_send_limit_still_allows_a_backup_code(world: World) -> None:
    pending = world.pending()
    for _ in range(4):
        assert world.post("/auth/otp/send", {"pending_token": pending}).status_code == 200
    response = world.post("/auth/otp/send", {"pending_token": pending})
    assert (response.status_code, response.json()["code"]) == (429, "otp_rate_limited")
    assert len(world.sms.sent) == 5

    # Another device does not help, because the limit is per mobile.
    limited = world.login(device=uuid.uuid4())
    assert (limited.status_code, limited.json()["otp"]) == (200, "rate_limited")
    assert len(world.sms.sent) == 5
    done = world.verify(limited.json()["pending_token"], backup_code=_backup_code(world))
    assert done.status_code == 200

    world.as_owner("UPDATE otp_challenges SET created_at = created_at - interval '61 minutes'")
    assert world.login().json()["otp"] == "sent"


def test_device_send_limit_counts_every_guard_on_it(world: World) -> None:
    guards = [world.add_guard() for _ in range(3)]
    for guard in guards[:2]:
        pending = world.pending(guard)
        for _ in range(4):
            assert world.post("/auth/otp/send", {"pending_token": pending}).status_code == 200
    assert world.login(guards[2]).json()["otp"] == "rate_limited"
    assert world.login(guards[2], device=uuid.uuid4()).json()["otp"] == "sent"
    assert len(world.sms.sent) == 11


def test_sms_failure_is_reported(world: World) -> None:
    world.sms.fail = True
    response = world.login()
    assert (response.status_code, response.json()["otp"]) == (200, "failed")
    pending = response.json()["pending_token"]
    again = world.post("/auth/otp/send", {"pending_token": pending})
    assert (again.status_code, again.json()["code"]) == (503, "sms_unavailable")


def test_backup_code_works_once(world: World) -> None:
    code = _backup_code(world)
    assert re.fullmatch(r"[A-HJKMNP-Z2-9]{4}-[A-HJKMNP-Z2-9]{4}-[A-HJKMNP-Z2-9]{2}", code)
    assert world.last_event().action == "auth.backup_code_issued"

    typed = code.lower().replace("-", " ")
    assert world.verify(world.pending(), backup_code=typed).status_code == 200
    assert world.last_event().payload["method"] == "backup_code"

    response = world.verify(world.pending(), backup_code=code)
    assert (response.status_code, response.json()["code"]) == (401, "backup_code_invalid")
    event = world.last_event()
    assert (event.action, event.payload) == ("otp.failed", {"method": "backup_code", "attempt": 1})


def test_backup_code_expires_and_is_replaced(world: World) -> None:
    first = _backup_code(world)
    second = _backup_code(world)
    pending = world.pending()
    assert world.verify(pending, backup_code=first).status_code == 401
    left = world.rows(
        "SELECT extract(epoch FROM expires_at - now()) AS s FROM backup_codes "
        "WHERE revoked_at IS NULL"
    )
    assert 59 * 60 < left[0].s <= 60 * 60
    world.as_owner("UPDATE backup_codes SET expires_at = now() - interval '1 second'")
    assert world.verify(pending, backup_code=second).status_code == 401


def test_backup_code_still_needs_the_pin(world: World) -> None:
    _backup_code(world)
    response = world.login(pin=wrong(world.guard.pin))
    assert response.status_code == 401
    assert "pending_token" not in response.json()


def test_backup_code_belongs_to_one_guard(world: World) -> None:
    code = _backup_code(world)
    other = world.pending(world.add_guard())
    assert world.verify(other, backup_code=code).status_code == 401


def test_wrong_backup_codes_lock_the_account(world: World) -> None:
    code = _backup_code(world)
    pending = world.pending()
    codes = [world.verify(pending, backup_code="WRONG").json()["code"] for _ in range(5)]
    assert codes == ["backup_code_invalid"] * 4 + ["account_locked"]
    assert world.actions()[-1] == "auth.lockout"
    assert world.verify(pending, backup_code=code).json()["code"] == "account_locked"


def test_send_exactly_one_of_otp_and_backup_code(world: World) -> None:
    pending = world.pending()
    assert world.verify(pending).status_code == 422
    assert world.verify(pending, otp="123456", backup_code="K7M2").status_code == 422
