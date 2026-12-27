"""The commands for admins: create, list, reset and disable."""

import re

import pytest

from app.cli import main
from app.services.guards import SYSTEM
from tests.admin import Admin, outcome
from tests.helpers import World

Capture = pytest.CaptureFixture[str]


def _run(world: World, *args: str, code: int = 0) -> int:
    command, *rest = args
    done = main([command, "--tenant", world.tenant_code, *rest], engine=world.owner_engine)
    assert done == code
    return done


def _password(output: str) -> str:
    match = re.search(r"^temporary password \(shown once\): (\S+)$", output, re.M)
    assert match is not None
    return match.group(1)


def test_create_an_admin_and_sign_in(world: World, capsys: Capture) -> None:
    _run(world, "create-user", "--role", "admin", "--code", "boss", "--name", "Asha")
    out = capsys.readouterr().out
    assert "it works for 72 hours" in out
    assert "PIN" not in out
    admin = Admin(world, _password(out), user_code="boss")
    assert admin.first_sign_in()["session_ends_at"]

    args = ("create-user", "--role", "admin", "--code", "b2", "--name", "B")
    _run(world, *args, "--site", str(world.site_id), code=1)
    assert "leave out --site" in capsys.readouterr().err


def test_list_admins(world: World, capsys: Capture) -> None:
    def line() -> str:
        capsys.readouterr()
        _run(world, "list-admins")
        lines = capsys.readouterr().out.splitlines()
        # Guards are not listed.
        assert len(lines) == 1
        return lines[0]

    start = f"{world.admin_id}  admin  Test Admin  active  "
    assert line() == start + "temporary password  authenticator off  0 recovery codes left"
    admin = Admin.enrolled(world)
    admin.verify(admin.pending(), recovery_code=admin.recovery_codes[0])
    assert line() == start + "password set  authenticator on  9 recovery codes left"
    for _ in range(5):
        admin.login("wrong")
    assert re.search(r"left  locked until \d{4}-\d\d-\d\d \d\d:\d\d UTC$", line())
    world.as_owner("UPDATE admin_credentials SET code_failures = 20")
    assert line().endswith("blocked after too many wrong codes")
    shown = line()
    for secret in (admin.password, *admin.recovery_codes, "argon2"):
        assert secret not in shown


def test_reset_password_keeps_the_authenticator(world: World, capsys: Capture) -> None:
    admin = Admin.enrolled(world)
    old = admin.password
    _run(world, "reset-admin-password", "--user", "admin")
    assert world.last_event().action == "auth.password_reset"
    assert (world.last_event().actor_type, world.last_event().actor_id) == (SYSTEM.type, None)
    assert outcome(admin.login(old)) == (401, "invalid_credentials")
    admin.password = _password(capsys.readouterr().out)
    changed = admin.set_password(admin.pending(), "another long password")
    assert changed.json()["next"] == "code"


def test_reset_totp_also_changes_the_password(world: World, capsys: Capture) -> None:
    admin = Admin.enrolled(world)
    old_password, old_codes, old_secret = admin.password, admin.recovery_codes, admin.secret
    _run(world, "reset-admin-totp", "--user", "admin")
    assert world.actions()[-2:] == ["auth.totp_reset", "auth.password_reset"]
    # Whoever knows the old password cannot register their own phone.
    assert outcome(admin.login(old_password)) == (401, "invalid_credentials")

    admin.password = _password(capsys.readouterr().out)
    admin.first_sign_in()
    assert admin.secret != old_secret
    refused = admin.verify(admin.pending(), recovery_code=old_codes[0])
    assert outcome(refused) == (401, "recovery_code_invalid")


def test_disable_and_enable(world: World, capsys: Capture) -> None:
    admin = Admin.enrolled(world)
    tokens = admin.sign_in()
    _run(world, "set-admin-active", "--user", "admin", "--active", "false")
    assert capsys.readouterr().out == "admin is now disabled\n"
    assert world.last_event().action == "user.disabled"
    assert outcome(admin.me(tokens["access_token"])) == (401, "session_ended")
    assert outcome(admin.login()) == (401, "invalid_credentials")

    before = len(world.actions())
    _run(world, "set-admin-active", "--user", "admin", "--active", "false")
    assert capsys.readouterr().out == "admin is already disabled\n"
    assert len(world.actions()) == before

    _run(world, "set-admin-active", "--user", "admin", "--active", "true")
    assert world.last_event().action == "user.enabled"
    # The old session stays closed.
    assert outcome(admin.me(tokens["access_token"])) == (401, "session_ended")
    assert admin.sign_in()


@pytest.mark.parametrize(
    "command",
    [("reset-admin-password",), ("reset-admin-totp",), ("set-admin-active", "--active", "false")],
)
def test_only_for_admins(world: World, capsys: Capture, command: tuple[str, ...]) -> None:
    for user in ("nobody", world.guard.user_code):
        _run(world, *command, "--user", user, code=1)
        assert "no admin has the login" in capsys.readouterr().err
