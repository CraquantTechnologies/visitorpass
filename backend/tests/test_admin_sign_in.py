"""Admin sign-in step by step: password, first set-up, codes, recovery codes and locks."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest

from app import security
from app.db import tenant_session
from app.services import admins
from app.services.audit import verify_chain
from app.settings import get_settings
from tests.admin import PASSWORD, Admin, new_password, outcome
from tests.helpers import World

INVALID = (401, "invalid_credentials")


def _payloads(world: World, action: str) -> list[dict[str, Any]]:
    rows = world.rows("SELECT payload FROM audit_events WHERE action = :a ORDER BY seq", a=action)
    return [r.payload for r in rows]


def test_first_sign_in_then_a_normal_one(world: World) -> None:
    admin = Admin.begin(world)
    login = admin.login()
    assert login.headers["cache-control"] == "no-store"
    assert login.json()["next"] == "set_password"
    changed = admin.set_password(login.json()["pending_token"])
    assert changed.json()["next"] == "set_up_totp"
    confirmed = admin.confirm(admin.start(changed.json()["pending_token"]))
    assert len(set(admin.recovery_codes)) == 10
    tokens = admin.finish(confirmed.json()["pending_token"])
    assert set(tokens.json()) == {
        "access_token",
        "refresh_token",
        "token_type",
        "session_ends_at",
    }
    assert world.actions()[-4:] == [
        "auth.password_reset",
        "auth.password_changed",
        "auth.totp_enrolled",
        "auth.login",
    ]
    event = world.last_event()
    assert (event.actor_type, event.actor_id) == ("admin", world.admin_id)
    assert event.payload == {"method": "totp"}

    me = admin.me(tokens.json()["access_token"]).json()
    assert me.pop("session_ends_at") == tokens.json()["session_ends_at"]
    assert me == {
        "name": "Test Admin",
        "user_code": "admin",
        "tenant_name": "World",
        "recovery_codes_left": 10,
    }

    admin.pass_time()
    again = admin.login(tenant_code=f" {world.tenant_code.upper()} ", user_code="ADMIN")
    assert again.json()["next"] == "code"
    assert admin.verify(again.json()["pending_token"]).status_code == 200
    with tenant_session(world.tenant_id, engine=world.app_engine) as session:
        assert verify_chain(session, world.tenant_id) is None


def test_unknown_logins_and_wrong_passwords_look_the_same(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Same reply, and one password hash checked each time, so the time is about the same too."""
    admin = Admin.enrolled(world)
    checks: list[bool] = []
    verify_pin = security.verify_pin

    def counted(pin_hash: str | None, pin: str) -> bool:
        checks.append(pin_hash is not None)
        return verify_pin(pin_hash, pin)

    monkeypatch.setattr(security, "verify_pin", counted)
    replies = [
        admin.login("wrong password"),
        admin.login(user_code="nobody"),
        admin.login(user_code=world.guard.user_code),
        admin.login(tenant_code="no-such-tenant"),
    ]
    world.as_owner("UPDATE users SET status = 'disabled' WHERE role = 'admin'")
    replies.append(admin.login())
    world.as_owner("UPDATE users SET status = 'active' WHERE role = 'admin'")
    world.as_owner("UPDATE users SET locked_until = now() + interval '1 hour' WHERE role = 'admin'")
    replies += [admin.login(), admin.login("wrong password")]
    assert {(r.status_code, r.text) for r in replies} == {(401, replies[0].text)}
    assert outcome(replies[0]) == INVALID
    assert checks == [True, False, False, False, False, False, False]
    reasons = [p["reason_code"] for p in _payloads(world, "auth.login_failed")]
    assert reasons == [
        "wrong_password",
        "unknown_user",
        "unknown_user",
        "user_disabled",
        "account_locked",
        "account_locked",
    ]


def test_an_admin_without_credentials_cannot_sign_in(world: World) -> None:
    """One made before admin sign-in existed, until the operator resets the password."""
    admin = Admin(world, "anything at all")
    world.as_owner("DELETE FROM admin_credentials")
    assert outcome(admin.login()) == INVALID
    assert world.last_event().payload == {"reason_code": "no_password"}
    admin.password = new_password(world)
    assert admin.login().json()["next"] == "set_password"


def test_five_wrong_passwords_lock_for_fifteen_minutes(world: World) -> None:
    admin = Admin.enrolled(world)
    # The reply never says that the account is locked, because that would show that it exists.
    assert [outcome(admin.login("wrong")) for _ in range(5)] == [INVALID] * 5
    assert world.actions()[-2:] == ["auth.login_failed", "auth.lockout"]
    assert outcome(admin.login()) == INVALID
    left = world.rows(
        "SELECT extract(epoch FROM locked_until - now()) AS s FROM users WHERE role = 'admin'"
    )[0].s
    assert 14 * 60 < left <= 15 * 60
    admin.unlock()
    assert outcome(admin.login("wrong")) == INVALID
    assert admin.sign_in()
    assert admin.row().failed_attempts == 0


def test_parallel_wrong_passwords_are_all_counted(world: World) -> None:
    admin = Admin.enrolled(world)
    with ThreadPoolExecutor(5) as pool:
        list(pool.map(lambda _: admin.login("wrong"), range(5)))
    assert outcome(admin.login()) == INVALID
    assert world.last_event().payload == {"reason_code": "account_locked"}


def test_a_temporary_password_expires(world: World) -> None:
    admin = Admin.begin(world)
    left = world.rows(
        "SELECT extract(epoch FROM temporary_password_expires_at - now()) AS s "
        "FROM admin_credentials"
    )[0].s
    assert 72 * 3600 - 60 < left <= 72 * 3600
    pending = admin.pending()
    world.as_owner("UPDATE admin_credentials SET temporary_password_expires_at = now()")
    assert outcome(admin.login()) == (401, "temporary_password_expired")
    assert outcome(admin.set_password(pending)) == (401, "temporary_password_expired")


def test_new_password_rules(world: World) -> None:
    admin = Admin.begin(world)
    pending, temporary = admin.pending(), admin.password
    refused = admin.set_password(pending, "too short")
    assert outcome(refused) == (400, "password_too_weak")
    assert refused.json()["reason"] == "too_short"
    refused = admin.set_password(pending, f"my {world.tenant_code} password")
    assert refused.json()["reason"] == "contains_name"
    assert outcome(admin.set_password(pending, temporary)) == (400, "password_unchanged")
    assert admin.set_password(pending).status_code == 200
    # The token was for the temporary password, which is gone.
    assert outcome(admin.set_password(pending, "another long one")) == (
        401,
        "pending_token_expired",
    )
    assert outcome(admin.login(temporary)) == INVALID


def test_a_password_typed_in_another_unicode_form_works(world: World) -> None:
    admin = Admin.begin(world)
    assert admin.set_password(admin.pending(), "caf\u00e9 by the river").status_code == 200
    assert admin.login("cafe\u0301 by the river").status_code == 200


def test_steps_cannot_be_skipped(world: World) -> None:
    admin = Admin.begin(world)
    wrong_step = (409, "wrong_step")
    pending = admin.pending()
    assert outcome(admin.post("totp/start", {"pending_token": pending})) == wrong_step
    assert outcome(admin.verify(pending, code="123456")) == wrong_step
    assert outcome(admin.finish(pending)) == wrong_step

    pending = admin.set_password(pending).json()["pending_token"]
    assert outcome(admin.verify(pending, code="123456")) == wrong_step
    # Not started, then started but without a right code.
    assert outcome(admin.confirm(pending, "123456")) == wrong_step
    started = admin.start(pending)
    assert outcome(admin.finish(pending)) == wrong_step
    assert outcome(admin.finish(started)) == wrong_step
    assert outcome(admin.confirm(started, admin.wrong_code())) == (401, "totp_invalid")
    assert admin.row().totp_enabled_at is None


def test_the_password_alone_cannot_replace_an_authenticator(world: World) -> None:
    admin = Admin.enrolled(world)
    pending = admin.pending()
    for step in ("totp/start", "totp/finish"):
        assert outcome(admin.post(step, {"pending_token": pending})) == (409, "wrong_step")
    assert outcome(admin.confirm(pending)) == (409, "wrong_step")
    assert outcome(admin.set_password(pending, "another long one")) == (409, "wrong_step")


def test_closing_the_page_at_the_recovery_codes_starts_the_set_up_again(world: World) -> None:
    admin = Admin.begin(world)
    pending = admin.set_password(admin.pending()).json()["pending_token"]
    unfinished = admin.confirm(admin.start(pending)).json()["pending_token"]
    old_codes, old_secret = admin.recovery_codes, admin.secret

    assert admin.login().json()["next"] == "set_up_totp"
    started = admin.start(admin.pending())
    assert admin.secret != old_secret
    # Another browser's half-finished set-up cannot be completed any more.
    assert outcome(admin.finish(unfinished)) == (409, "wrong_step")
    confirmed = admin.confirm(started)
    assert outcome(admin.finish(unfinished)) == (409, "wrong_step")
    finish = confirmed.json()["pending_token"]
    assert admin.finish(finish).status_code == 200
    assert outcome(admin.finish(finish)) == (409, "wrong_step")
    assert outcome(admin.verify(admin.pending(), recovery_code=old_codes[0])) == (
        401,
        "recovery_code_invalid",
    )


def test_a_code_works_once(world: World) -> None:
    admin = Admin.enrolled(world)
    pending, code = admin.pending(), admin.code()
    assert admin.verify(pending, code=code).status_code == 200
    assert outcome(admin.verify(admin.pending(), code=code)) == (401, "totp_invalid")


def test_one_code_opens_one_session_when_sent_twice_at_once(world: World) -> None:
    admin = Admin.enrolled(world)
    pending, code = admin.pending(), admin.code()
    with ThreadPoolExecutor(2) as pool:
        replies = list(pool.map(lambda _: admin.verify(pending, code=code), range(2)))
    assert sorted(r.status_code for r in replies) == [200, 401]


def test_recovery_codes_work_once_each(world: World) -> None:
    admin = Admin.enrolled(world)
    first, second = admin.recovery_codes[:2]
    tokens = admin.verify(admin.pending(), recovery_code=first)
    assert tokens.status_code == 200
    assert world.actions()[-2:] == ["auth.recovery_code_used", "auth.login"]
    assert world.last_event().payload == {"method": "recovery_code"}
    assert admin.me(tokens.json()["access_token"]).json()["recovery_codes_left"] == 9

    again = admin.verify(admin.pending(), recovery_code=first)
    assert outcome(again) == (401, "recovery_code_invalid")
    # Typed without care for case, spaces or hyphens.
    typed = second.lower().replace("-", " ")
    pending = admin.pending()
    with ThreadPoolExecutor(2) as pool:
        replies = list(pool.map(lambda _: admin.verify(pending, recovery_code=typed), range(2)))
    assert sorted(r.status_code for r in replies) == [200, 401]
    # The authenticator still works.
    assert admin.sign_in()


def test_wrong_codes_lock_and_twenty_need_the_operator(world: World) -> None:
    admin = Admin.enrolled(world)
    pending, wrong = admin.pending(), admin.wrong_code()
    seen = []
    for attempt in range(20):
        body = {"recovery_code": "AAAA-BBBB-CC"} if attempt % 2 else {"code": wrong}
        seen.append(admin.verify(pending, **body).json()["code"])
        admin.unlock()
    lock = ["totp_invalid", "recovery_code_invalid"]
    assert seen[:5] == [*lock, *lock, "account_locked"]
    assert [i for i, code in enumerate(seen) if code == "account_locked"] == [4, 9, 14]
    assert seen[19] == "account_blocked"
    assert world.last_event().payload == {"reason_code": "account_blocked"}

    assert outcome(admin.login()) == (401, "account_blocked")
    # Only someone who knows the password learns that.
    assert outcome(admin.login("wrong")) == INVALID
    admin.password = new_password(world)
    changed = admin.set_password(admin.pending(), "a fresh long password").json()
    # The authenticator stayed on through the password reset.
    assert changed["next"] == "code"
    assert admin.verify(changed["pending_token"]).status_code == 200


def test_a_completed_sign_in_clears_the_count_of_wrong_codes(world: World) -> None:
    admin = Admin.enrolled(world)
    for _ in range(3):
        admin.verify(admin.pending(), code=admin.wrong_code())
    assert (admin.row().code_failures, admin.row().failed_attempts) == (3, 3)
    # The password alone does not clear it.
    admin.pending()
    assert admin.row().code_failures == 3
    admin.sign_in()
    assert (admin.row().code_failures, admin.row().failed_attempts) == (0, 0)


def test_pending_tokens_end(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = Admin.enrolled(world)
    expired = (401, "pending_token_expired")
    assert outcome(admin.verify("not-a-token")) == expired
    # A guard's pending token is another kind.
    assert outcome(admin.verify(world.pending())) == expired
    guard_verify = world.verify(admin.pending(), otp="123456")
    assert outcome(guard_verify) == expired
    # A pending token is no access token.
    assert outcome(admin.me(admin.pending())) == (401, "not_authenticated")

    pending = admin.pending()
    admins.set_active(world.owner_engine, world.tenant_id, "admin", False)
    assert outcome(admin.verify(pending)) == expired
    admins.set_active(world.owner_engine, world.tenant_id, "admin", True)
    assert admin.verify(pending).status_code == 200
    admin.pass_time()

    pending = admin.pending()
    world.as_owner("UPDATE tenants SET status = 'suspended' WHERE id = :t", t=world.tenant_id)
    assert outcome(admin.verify(pending)) == expired
    world.as_owner("UPDATE tenants SET status = 'active' WHERE id = :t", t=world.tenant_id)

    monkeypatch.setattr(get_settings(), "admin_pending_token_minutes", -1)
    assert outcome(admin.verify(admin.pending())) == expired


def test_send_a_code_or_a_recovery_code(world: World) -> None:
    admin = Admin.enrolled(world)
    pending = admin.pending()
    both = admin.verify(pending, code="123456", recovery_code="AAAA")
    assert both.status_code == admin.post("verify", {"pending_token": pending}).status_code == 422


def test_guard_sign_in_does_not_take_an_admin(world: World) -> None:
    admin = Admin.enrolled(world)
    body = {
        "tenant_code": world.tenant_code,
        "user_code": "admin",
        "pin": "123456",
        "device_id": str(uuid.uuid4()),
    }
    assert outcome(world.post("/auth/login", body)) == INVALID
    assert admin.password == PASSWORD
