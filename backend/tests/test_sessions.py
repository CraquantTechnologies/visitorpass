"""Refresh rotation, the retry grace, reuse, revoked devices, disabled users, session end."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any

import pytest

from app.security import utcnow
from tests.helpers import World


def _age_rotations(world: World, seconds: int) -> None:
    world.as_owner(
        "UPDATE sessions SET rotated_at = rotated_at - make_interval(secs => :s) "
        "WHERE rotated_at IS NOT NULL",
        s=seconds,
    )


def _live_rows(world: World) -> int:
    return int(world.rows("SELECT count(*) FROM sessions WHERE revoked_at IS NULL")[0][0])


def _assert_family_revoked(world: World, *tokens: str) -> None:
    assert _live_rows(world) == 0
    event = world.last_event()
    assert event.action == "auth.logout"
    assert event.payload["reason_code"] == "refresh_reuse"
    for token in tokens:
        assert world.refresh(token).json()["code"] == "session_ended"


def test_refresh_rotates_and_keeps_the_end_time(world: World) -> None:
    first = world.sign_in()
    second = world.refresh(first["refresh_token"])
    assert second.status_code == 200
    assert second.json()["refresh_token"] != first["refresh_token"]
    assert second.json()["session_ends_at"] == first["session_ends_at"]
    assert world.refresh(second.json()["refresh_token"]).status_code == 200


def _lasts(tokens: dict[str, Any], hours: int) -> bool:
    """Whether a session that began just now ends after this many hours."""
    left = datetime.fromisoformat(tokens["session_ends_at"]) - utcnow()
    return timedelta(hours=hours, minutes=-1) < left <= timedelta(hours=hours)


def test_a_session_lasts_six_hours_unless_the_client_chose(world: World) -> None:
    assert world.rows("SELECT settings FROM tenants")[0].settings == {}
    assert _lasts(world.sign_in(), 6)


@pytest.mark.parametrize(("before", "after"), [(6, 1), (1, 12)])
def test_a_new_session_length_counts_from_the_next_sign_in(
    world: World, before: int, after: int
) -> None:
    world.set("guard_session_hours", str(before))
    first = world.sign_in()
    assert _lasts(first, before)

    world.set("guard_session_hours", str(after))
    assert _lasts(world.sign_in(world.add_guard(), device=uuid.uuid4()), after)
    # The open session keeps its end, also through a refresh.
    second = world.refresh(first["refresh_token"]).json()
    assert second["session_ends_at"] == first["session_ends_at"]
    ends = {
        r.expires_at
        for r in world.rows(
            "SELECT expires_at FROM sessions WHERE user_id = :u", u=world.guard.user_id
        )
    }
    assert ends == {datetime.fromisoformat(first["session_ends_at"])}
    assert world.get("/me", second["access_token"]).status_code == 200
    # Signing in again takes the new length.
    assert _lasts(world.sign_in(), after)


def test_reuse_after_the_grace_revokes_the_family(world: World) -> None:
    """The successor was never used, but 31 seconds is too late for a retry."""
    first = world.sign_in()["refresh_token"]
    second = world.refresh(first).json()["refresh_token"]
    _age_rotations(world, 31)
    response = world.refresh(first)
    assert (response.status_code, response.json()["code"]) == (401, "session_ended")
    _assert_family_revoked(world, first, second)


def test_reuse_within_the_grace_revokes_the_family_if_the_successor_was_used(
    world: World,
) -> None:
    first = world.sign_in()["refresh_token"]
    second = world.refresh(first).json()["refresh_token"]
    third = world.refresh(second).json()["refresh_token"]
    assert world.refresh(first).status_code == 401
    _assert_family_revoked(world, first, second, third)


def test_retry_within_the_grace_replaces_the_unused_successor(world: World) -> None:
    first = world.sign_in()["refresh_token"]
    lost = world.refresh(first).json()["refresh_token"]
    _age_rotations(world, 25)
    retry = world.refresh(first)
    assert retry.status_code == 200
    # A second retry is still inside the window, which runs from the first rotation.
    again = world.refresh(first)
    assert again.status_code == 200
    current = again.json()["refresh_token"]
    assert len({first, lost, retry.json()["refresh_token"], current}) == 4
    assert world.refresh(current).status_code == 200


def test_repeated_retries_do_not_extend_the_grace(world: World) -> None:
    first = world.sign_in()["refresh_token"]
    world.refresh(first)
    _age_rotations(world, 20)
    assert world.refresh(first).status_code == 200
    _age_rotations(world, 20)
    assert world.refresh(first).status_code == 401
    _assert_family_revoked(world)


def test_the_replaced_successor_counts_as_reuse(world: World) -> None:
    """A thief who replays the old token in the window is found out by the real guard."""
    first = world.sign_in()["refresh_token"]
    guards_token = world.refresh(first).json()["refresh_token"]
    thiefs_token = world.refresh(first).json()["refresh_token"]
    assert world.refresh(guards_token).status_code == 401
    _assert_family_revoked(world, thiefs_token)


def test_parallel_refreshes_leave_one_current_token(world: World) -> None:
    first = world.sign_in()["refresh_token"]
    with ThreadPoolExecutor(4) as pool:
        responses = list(pool.map(lambda _: world.refresh(first), range(4)))
    assert [r.status_code for r in responses] == [200] * 4
    current = world.rows(
        "SELECT count(*) FROM sessions WHERE revoked_at IS NULL AND rotated_at IS NULL"
    )
    assert current[0][0] == 1


def test_session_ends_after_six_hours(world: World) -> None:
    tokens = world.sign_in()
    left = world.rows("SELECT extract(epoch FROM expires_at - now()) AS s FROM sessions")[0].s
    assert 6 * 3600 - 60 < left <= 6 * 3600
    world.as_owner("UPDATE sessions SET expires_at = now() - interval '1 second'")
    assert world.refresh(tokens["refresh_token"]).json()["code"] == "session_ended"


def test_disabled_user_is_refused_at_refresh(world: World) -> None:
    tokens = world.sign_in()
    world.as_owner("UPDATE users SET status = 'disabled' WHERE id = :u", u=world.guard.user_id)
    assert world.refresh(tokens["refresh_token"]).status_code == 401
    assert world.last_event().payload == {"reason_code": "user_disabled"}
    # Enabling the guard again does not bring the old session back.
    world.as_owner("UPDATE users SET status = 'active' WHERE id = :u", u=world.guard.user_id)
    assert world.refresh(tokens["refresh_token"]).status_code == 401


def test_suspended_tenant_is_refused_at_refresh(world: World) -> None:
    tokens = world.sign_in()
    world.as_owner("UPDATE tenants SET status = 'suspended' WHERE id = :t", t=world.tenant_id)
    assert world.refresh(tokens["refresh_token"]).status_code == 401


def test_revoked_device_is_refused_for_every_guard(world: World) -> None:
    colleague = world.add_guard()
    tokens = world.sign_in()
    colleague_tokens = world.sign_in(colleague)
    pending = world.pending()
    code = world.sms.last_code
    device_id = world.rows(
        "SELECT id FROM guard_devices WHERE user_id = :u", u=world.guard.user_id
    )[0].id

    path = f"/admin/devices/{device_id}/revoke"
    assert world.post(path, token=world.admin_token()).status_code == 204
    event = world.last_event()
    assert (event.action, event.entity_id) == ("device.revoked", device_id)
    before = len(world.actions())
    assert world.post(path, token=world.admin_token()).status_code == 204
    assert len(world.actions()) == before

    assert world.refresh(tokens["refresh_token"]).status_code == 401
    assert world.refresh(colleague_tokens["refresh_token"]).status_code == 401
    assert world.verify(pending, otp=code).json()["code"] == "device_revoked"
    for guard in (world.guard, colleague):
        response = world.login(guard)
        assert (response.status_code, response.json()["code"]) == (401, "device_revoked")
    # Another phone still works.
    assert world.login(device=uuid.uuid4()).status_code == 200


def test_refresh_checks_the_device_itself(world: World) -> None:
    """Even if a revoke had left the session row alone."""
    tokens = world.sign_in()
    world.as_owner("UPDATE guard_devices SET revoked_at = now()")
    assert world.refresh(tokens["refresh_token"]).json()["code"] == "device_revoked"


def test_new_sign_in_ends_the_other_session(world: World) -> None:
    old = world.sign_in()
    new = world.sign_in(device=uuid.uuid4())
    assert world.refresh(old["refresh_token"]).json()["code"] == "session_ended"
    assert world.refresh(new["refresh_token"]).status_code == 200


def test_logout_ends_the_session(world: World) -> None:
    tokens = world.sign_in()
    assert world.post("/auth/logout", token=tokens["access_token"]).status_code == 204
    assert world.last_event().action == "auth.logout"
    assert world.refresh(tokens["refresh_token"]).status_code == 401
    before = len(world.actions())
    assert world.post("/auth/logout", token=tokens["access_token"]).status_code == 204
    assert len(world.actions()) == before
