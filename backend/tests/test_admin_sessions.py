"""Admin sessions: rotation, 8 hours in all, 30 minutes idle, and ending at once."""

import pytest

from app.services import admins
from tests.admin import Admin, new_password, outcome
from tests.helpers import World

ENDED = (401, "session_ended")


@pytest.fixture
def admin(world: World) -> Admin:
    return Admin.enrolled(world)


def _idle(world: World, minutes: int) -> None:
    world.as_owner(
        "UPDATE sessions SET last_used_at = now() - make_interval(mins => :m) "
        "WHERE last_used_at IS NOT NULL",
        m=minutes,
    )


def test_refresh_rotates_and_keeps_the_end_time(world: World, admin: Admin) -> None:
    first = admin.sign_in()
    second = admin.refresh(first["refresh_token"]).json()
    assert second["refresh_token"] != first["refresh_token"]
    assert second["session_ends_at"] == first["session_ends_at"]
    assert admin.me(second["access_token"]).status_code == 200
    left = world.rows(
        "SELECT extract(epoch FROM max(expires_at) - now()) AS s FROM sessions "
        "WHERE revoked_at IS NULL"
    )[0].s
    assert 8 * 3600 - 60 < left <= 8 * 3600


def test_reusing_an_old_token_ends_the_session(world: World, admin: Admin) -> None:
    first = admin.sign_in()
    second = admin.refresh(first["refresh_token"]).json()
    third = admin.refresh(second["refresh_token"]).json()
    assert outcome(admin.refresh(first["refresh_token"])) == ENDED
    assert world.last_event().payload == {"reason_code": "refresh_reuse"}
    assert outcome(admin.refresh(third["refresh_token"])) == ENDED
    assert outcome(admin.me(third["access_token"])) == ENDED


def test_a_lost_refresh_reply_can_be_retried(admin: Admin) -> None:
    first = admin.sign_in()
    admin.refresh(first["refresh_token"])
    retry = admin.refresh(first["refresh_token"])
    assert retry.status_code == 200
    assert admin.me(retry.json()["access_token"]).status_code == 200


def test_the_session_ends_when_idle(world: World, admin: Admin) -> None:
    tokens = admin.sign_in()
    _idle(world, 29)
    # A request keeps it open for another 30 minutes.
    assert admin.me(tokens["access_token"]).status_code == 200
    fresh = world.rows(
        "SELECT max(last_used_at) > now() - interval '1 minute' AS fresh FROM sessions"
    )
    assert fresh[0].fresh is True
    _idle(world, 29)
    refreshed = admin.refresh(tokens["refresh_token"]).json()
    assert admin.me(refreshed["access_token"]).status_code == 200

    _idle(world, 31)
    assert outcome(admin.me(refreshed["access_token"])) == ENDED
    assert outcome(admin.refresh(refreshed["refresh_token"])) == ENDED


def test_the_session_ends_after_eight_hours_even_if_used(world: World, admin: Admin) -> None:
    tokens = admin.sign_in()
    world.as_owner("UPDATE sessions SET expires_at = now() - interval '1 second'")
    assert outcome(admin.me(tokens["access_token"])) == ENDED
    assert outcome(admin.refresh(tokens["refresh_token"])) == ENDED


def test_a_new_sign_in_ends_the_other_one(admin: Admin) -> None:
    old, new = admin.sign_in(), admin.sign_in()
    assert outcome(admin.me(old["access_token"])) == ENDED
    assert admin.me(new["access_token"]).status_code == 200


def test_sign_out_counts_at_once(world: World, admin: Admin) -> None:
    tokens = admin.sign_in()
    path = "/admin/auth/logout"
    assert world.post(path, token=tokens["access_token"]).status_code == 204
    assert world.last_event().action == "auth.logout"
    assert outcome(admin.me(tokens["access_token"])) == ENDED
    assert outcome(admin.refresh(tokens["refresh_token"])) == ENDED
    before = len(world.actions())
    assert outcome(world.post(path, token=tokens["access_token"])) == ENDED
    assert len(world.actions()) == before


@pytest.mark.parametrize("how", ["disable", "password", "authenticator", "suspend"])
def test_the_operator_can_end_a_session_at_once(world: World, admin: Admin, how: str) -> None:
    tokens = admin.sign_in()
    match how:
        case "disable":
            admins.set_active(world.owner_engine, world.tenant_id, "admin", False)
        case "password":
            new_password(world)
        case "authenticator":
            admins.reset_password(world.owner_engine, world.tenant_id, "admin", reset_totp=True)
        case _:
            world.as_owner(
                "UPDATE tenants SET status = 'suspended' WHERE id = :t", t=world.tenant_id
            )
    assert outcome(admin.me(tokens["access_token"])) == ENDED
    assert outcome(admin.refresh(tokens["refresh_token"])) == ENDED


def test_a_status_change_alone_is_enough(world: World, admin: Admin) -> None:
    """Even if whoever disabled the admin had left the sessions alone."""
    tokens = admin.sign_in()
    world.as_owner("UPDATE users SET status = 'disabled' WHERE role = 'admin'")
    assert outcome(admin.me(tokens["access_token"])) == ENDED
    assert outcome(admin.refresh(tokens["refresh_token"])) == ENDED


def test_refresh_tokens_do_not_cross_roles(world: World, admin: Admin) -> None:
    guard, tokens = world.sign_in(), admin.sign_in()
    assert outcome(admin.refresh(guard["refresh_token"])) == ENDED
    assert outcome(world.refresh(tokens["refresh_token"])) == ENDED
    # Neither try harmed the real session.
    assert world.refresh(guard["refresh_token"]).status_code == 200
    assert admin.refresh(tokens["refresh_token"]).status_code == 200
