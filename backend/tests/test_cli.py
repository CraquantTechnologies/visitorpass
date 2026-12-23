"""The set-up commands, run as the owner role."""

import re
import uuid

import pytest
from sqlalchemy import Engine

from app.cli import main
from app.db import tenant_session
from app.services.audit import verify_chain
from tests.helpers import GuardRef, World


def test_set_up_a_tenant_and_sign_in(
    world: World, owner_engine: Engine, capsys: pytest.CaptureFixture[str]
) -> None:
    def run(*args: str) -> str:
        assert main(args, engine=owner_engine) == 0
        return capsys.readouterr().out

    def value(output: str, label: str) -> str:
        match = re.search(rf"^{re.escape(label)}: (\S+)$", output, re.M)
        assert match is not None
        return match.group(1)

    code = f"cli-{uuid.uuid4().hex[:8]}"
    tenant_id = uuid.UUID(
        value(run("create-tenant", "--code", code, "--name", "Acme"), "tenant ID")
    )
    site = value(run("create-site", "--tenant", code, "--name", "Plant"), "site ID")
    run("create-gate", "--tenant", code, "--site", site, "--name", "Main")
    run("create-user", "--tenant", code, "--role", "admin", "--code", "boss", "--name", "Boss")
    out = run(
        *("create-user", "--tenant", code, "--role", "guard", "--code", "g1", "--name", "Guard"),
        *("--site", site, "--mobile", "98765 43210"),
    )
    first_pin = value(out, "temporary PIN (shown once)")

    world.tenant_code = code
    guard = GuardRef(uuid.UUID(value(out, "user ID")), "g1", first_pin, "+919876543210")
    assert world.sign_in(guard)["must_change_pin"] is True
    assert world.sms.sent[-1][0] == guard.mobile

    out = run("reset-pin", "--tenant", code, "--user", "g1")
    guard.pin = value(out, "temporary PIN (shown once)")
    backup = value(
        run("issue-backup-code", "--tenant", code, "--user", "g1"), "backup code (shown once)"
    )
    assert world.verify(world.pending(guard), backup_code=backup).status_code == 200

    with tenant_session(tenant_id, engine=world.app_engine) as session:
        assert verify_chain(session, tenant_id) is None
    world.tenant_id = tenant_id
    rows = world.rows("SELECT action FROM audit_events WHERE actor_type = 'system' ORDER BY seq")
    assert [r.action for r in rows] == [
        "tenant.created",
        "site.created",
        "gate.created",
        "user.created",
        "user.created",
        "auth.pin_reset",
        "auth.backup_code_issued",
    ]


def test_errors_are_short_and_name_the_rule(
    world: World, owner_engine: Engine, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail(*args: str) -> str:
        assert main(args, engine=owner_engine) == 1
        return capsys.readouterr().err

    assert "tenants_code_key" in fail(
        "create-tenant", "--code", world.tenant_code, "--name", "Again"
    )
    assert "no active tenant" in fail("create-site", "--tenant", "nope", "--name", "x")
    user = ("create-user", "--tenant", world.tenant_code, "--role", "guard", "--code", "g9")
    assert "needs --site and --mobile" in fail(*user, "--name", "x")
    bad = fail(*user, "--name", "x", "--site", str(world.site_id), "--mobile", "12345")
    assert "not an Indian mobile" in bad
    assert "12345" not in bad
    assert "no guard" in fail("reset-pin", "--tenant", world.tenant_code, "--user", "nobody")
