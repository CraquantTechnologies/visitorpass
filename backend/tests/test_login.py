"""PIN step: failures, lockout, temporary PINs."""

import uuid
from concurrent.futures import ThreadPoolExecutor

from tests.helpers import World, wrong


def test_login_sends_an_otp_and_opens_a_session(world: World) -> None:
    response = world.login()
    assert response.status_code == 200
    assert response.json()["otp"] == "sent"
    assert response.headers["cache-control"] == "no-store"
    assert world.sms.sent[0][0] == world.guard.mobile

    done = world.verify(response.json()["pending_token"], otp=world.sms.last_code)
    assert done.status_code == 200
    assert done.json()["must_change_pin"] is False
    assert world.actions()[-3:] == ["otp.sent", "otp.verified", "auth.login"]
    device = world.rows("SELECT id, device_uid FROM guard_devices")[0]
    assert device.device_uid == world.device
    assert world.last_event().payload == {"method": "sms", "device_id": str(device.id)}


def test_codes_are_matched_without_case(world: World) -> None:
    world.guard.user_code = world.guard.user_code.upper()
    assert world.login(tenant_code=f" {world.tenant_code.upper()} ").status_code == 200


def test_failed_login_keeps_its_counter_and_audit_row(world: World) -> None:
    response = world.login(pin=wrong(world.guard.pin))
    assert response.status_code == 401
    assert response.json()["code"] == "invalid_credentials"
    assert response.headers["content-type"] == "application/problem+json"

    assert world.rows("SELECT failed_attempts FROM users WHERE role = 'guard'")[0][0] == 1
    event = world.last_event()
    assert event.action == "auth.login_failed"
    assert event.actor_id == world.guard.user_id
    assert event.payload == {"reason_code": "wrong_pin", "attempt": 1}
    assert world.sms.sent == []


def test_unknown_user_and_unknown_tenant(world: World) -> None:
    world.guard.user_code = "nobody"
    response = world.login()
    assert (response.status_code, response.json()["code"]) == (401, "invalid_credentials")
    event = world.last_event()
    assert (event.action, event.actor_id) == ("auth.login_failed", None)
    assert event.payload == {"reason_code": "unknown_user"}

    before = len(world.actions())
    response = world.login(tenant_code="no-such-tenant")
    assert (response.status_code, response.json()["code"]) == (401, "invalid_credentials")
    assert len(world.actions()) == before


def test_admin_and_disabled_guard_cannot_use_guard_login(world: World) -> None:
    world.as_owner("UPDATE users SET status = 'disabled' WHERE id = :u", u=world.guard.user_id)
    assert world.login().json()["code"] == "invalid_credentials"
    assert world.last_event().payload == {"reason_code": "user_disabled"}
    world.guard.user_code = "admin"
    assert world.login().json()["code"] == "invalid_credentials"


def test_lockout_then_auto_unlock(world: World) -> None:
    bad = wrong(world.guard.pin)
    codes = [world.login(pin=bad).json()["code"] for _ in range(5)]
    assert codes == ["invalid_credentials"] * 4 + ["account_locked"]
    assert world.actions()[-2:] == ["auth.login_failed", "auth.lockout"]

    # The right PIN does not help while locked, and the attempt is recorded.
    response = world.login()
    assert (response.status_code, response.json()["code"]) == (401, "account_locked")
    assert world.last_event().payload == {"reason_code": "account_locked"}

    left = world.rows(
        "SELECT extract(epoch FROM locked_until - now()) AS s FROM users WHERE role = 'guard'"
    )[0].s
    assert 14 * 60 < left <= 15 * 60

    world.as_owner(
        "UPDATE users SET locked_until = now() - interval '1 second' WHERE id = :u",
        u=world.guard.user_id,
    )
    # A fresh set of tries: one wrong PIN does not lock again.
    assert world.login(pin=bad).json()["code"] == "invalid_credentials"
    assert world.login().status_code == 200


def test_parallel_wrong_pins_are_all_counted(world: World) -> None:
    bad = wrong(world.guard.pin)
    with ThreadPoolExecutor(5) as pool:
        list(pool.map(lambda _: world.login(pin=bad), range(5)))
    assert world.login().json()["code"] == "account_locked"


def test_successful_sign_in_clears_the_counter(world: World) -> None:
    for _ in range(4):
        world.login(pin=wrong(world.guard.pin))
    world.sign_in()
    assert world.rows("SELECT failed_attempts FROM users WHERE role = 'guard'")[0][0] == 0


def test_admin_reset_clears_lock_and_forces_a_pin_change(world: World) -> None:
    old_session = world.sign_in()
    old_pin = world.guard.pin
    for _ in range(5):
        world.login(pin=wrong(old_pin))

    response = world.post(
        f"/admin/users/{world.guard.user_id}/reset-pin", token=world.admin_token()
    )
    assert response.status_code == 200
    world.guard.pin = response.json()["temporary_pin"]
    event = world.last_event()
    assert (event.action, event.actor_type) == ("auth.pin_reset", "admin")
    assert event.actor_id == world.admin_id
    assert world.refresh(old_session["refresh_token"]).status_code == 401

    tokens = world.sign_in()
    assert tokens["must_change_pin"] is True
    restricted = tokens["access_token"]
    blocked = world.post("/shifts/start", {"gate_id": str(world.gate_id)}, token=restricted)
    assert (blocked.status_code, blocked.json()["code"]) == (403, "pin_change_required")

    def change(current: str, new: str, token: str) -> tuple[int, str | None]:
        r = world.post("/auth/change-pin", {"current_pin": current, "new_pin": new}, token=token)
        return r.status_code, r.json().get("code")

    new_pin = wrong(world.guard.pin)
    assert change(new_pin, new_pin, restricted) == (401, "invalid_credentials")
    assert change(world.guard.pin, world.guard.pin, restricted) == (400, "pin_unchanged")
    changed = world.post(
        "/auth/change-pin",
        {"current_pin": world.guard.pin, "new_pin": new_pin},
        token=restricted,
    )
    assert changed.status_code == 200
    assert world.last_event().action == "auth.pin_changed"
    started = world.post(
        "/shifts/start", {"gate_id": str(world.gate_id)}, token=changed.json()["access_token"]
    )
    assert started.status_code == 200

    assert world.login().json()["code"] == "invalid_credentials"  # the temporary PIN is gone
    world.guard.pin = new_pin
    assert world.sign_in()["must_change_pin"] is False


def test_change_pin_needs_a_live_session(world: World) -> None:
    """Otherwise a revoked phone could keep minting access tokens."""
    tokens = world.sign_in()
    assert world.post("/auth/logout", token=tokens["access_token"]).status_code == 204
    response = world.post(
        "/auth/change-pin",
        {"current_pin": world.guard.pin, "new_pin": wrong(world.guard.pin)},
        token=tokens["access_token"],
    )
    assert (response.status_code, response.json()["code"]) == (401, "session_ended")


def test_suspended_tenant_cannot_sign_in(world: World) -> None:
    pending = world.pending()
    world.as_owner("UPDATE tenants SET status = 'suspended' WHERE id = :t", t=world.tenant_id)
    assert world.login().json()["code"] == "invalid_credentials"
    assert world.verify(pending, otp=world.sms.last_code).status_code == 401


def test_tokens_of_the_wrong_kind_are_refused(world: World) -> None:
    pending = world.pending()
    tokens = world.verify(pending, otp=world.sms.last_code).json()
    gate = {"gate_id": str(uuid.uuid4())}
    for token in (pending, tokens["refresh_token"], "junk", tokens["access_token"] + "x"):
        assert world.post("/shifts/start", gate, token=token).status_code == 401
    assert world.verify(tokens["access_token"], otp="000000").status_code == 401
    assert world.refresh(tokens["access_token"]).status_code == 401
    assert world.post("/shifts/start", gate).status_code == 401
