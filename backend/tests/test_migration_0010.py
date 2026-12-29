"""Migration 0010 on a scratch database: the app role may change a client's settings only."""

import json
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import ProgrammingError

from alembic import command
from app.db import tenant_session
from app.services.tenant_settings import SETTING_NAMES
from tests.conftest import DatabaseUrls
from tests.test_migration_0004 import VERSION, Scratch

POLICIES = (
    "SELECT string_agg(concat_ws(' ', policyname, permissive, cmd, roles), ',') "
    "FROM pg_policies WHERE tablename = 'tenants'"
)
APP_POLICY = "tenants_app_update RESTRICTIVE UPDATE {visitorpass_app}"
TRIGGERS = (
    "SELECT coalesce(string_agg(tgname, ','), '') FROM pg_trigger "
    "WHERE tgrelid = 'tenants'::regclass AND NOT tgisinternal"
)
FUNCTION = "SELECT count(*) FROM pg_proc WHERE proname = 'tenants_block_other_settings'"
STORED = "SELECT settings FROM tenants"
# plan stands for a key that only the operator may change.
SETTINGS = {"otp_at_check_in": True, "guard_session_hours": 8, "plan": "trial"}
VALUES: dict[str, Any] = {
    "otp_at_check_in": False,
    "otp_at_check_out": True,
    "allowed_country_codes": ["+91", "+971"],
    "approval_expiry_minutes": 45,
    "guard_session_hours": 12,
}


def _columns(scratch: Scratch, right: str) -> set[str]:
    found = scratch.one(
        "SELECT coalesce(string_agg(column_name, ','), '') FROM information_schema.columns "  # noqa: S608
        "WHERE table_schema = 'public' AND table_name = 'tenants' "
        f"AND has_column_privilege('visitorpass_app', 'tenants', column_name::text, '{right}')"
    )
    return set(filter(None, str(found).split(",")))


def _policies(scratch: Scratch) -> set[str]:
    return set(str(scratch.one(POLICIES)).split(","))


def _check_rights(scratch: Scratch, updated: set[str]) -> None:
    assert _columns(scratch, "UPDATE") == updated
    assert _columns(scratch, "INSERT") == set()
    whole_table = "SELECT has_table_privilege('visitorpass_app', 'tenants', '{}')"
    for right in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
        assert scratch.one(whole_table.format(right)) is False


def _check_before(scratch: Scratch, policies: set[str]) -> None:
    assert scratch.one(VERSION) == "0009"
    _check_rights(scratch, set())
    assert _policies(scratch) == policies
    assert (scratch.one(TRIGGERS), scratch.one(FUNCTION)) == ("", 0)


def _check_after(scratch: Scratch, policies: set[str]) -> None:
    assert scratch.one(VERSION) == "0010"
    _check_rights(scratch, {"settings"})
    assert _policies(scratch) == policies | {APP_POLICY}
    assert (scratch.one(TRIGGERS), scratch.one(FUNCTION)) == ("tenants_app_keeps_settings", 1)


def _store(engine: Engine, tenant_id: uuid.UUID, target: uuid.UUID, settings: object) -> int:
    """Write the settings of the target client as this client, and say how many rows changed."""
    with tenant_session(tenant_id, engine=engine) as session:
        changed = session.execute(
            text("UPDATE tenants SET settings = CAST(:s AS jsonb) WHERE id = :id RETURNING id"),
            {"s": json.dumps(settings), "id": target},
        )
        return len(changed.all())


@pytest.fixture
def scratch(scratch_database: DatabaseUrls) -> Iterator[Scratch]:
    """At 0009, with one client that has settings."""
    scratch = Scratch(scratch_database)
    command.upgrade(scratch.config, "0009")
    assert _store(scratch.engine, scratch.tenant_id, scratch.tenant_id, SETTINGS) == 1
    yield scratch
    scratch.engine.dispose()


@pytest.fixture
def scratch_app(scratch_database: DatabaseUrls) -> Iterator[Engine]:
    engine = create_engine(scratch_database.app_url)
    yield engine
    # Before the database is dropped: the owner may not end the app role's connections.
    engine.dispose()


def test_down_and_up_again(scratch: Scratch) -> None:
    policies = _policies(scratch)
    _check_before(scratch, policies)
    command.upgrade(scratch.config, "0010")
    _check_after(scratch, policies)
    command.downgrade(scratch.config, "0009")
    _check_before(scratch, policies)
    assert scratch.one(STORED) == SETTINGS

    command.upgrade(scratch.config, "0010")
    _check_after(scratch, policies)
    assert scratch.one(STORED) == SETTINGS
    # The models match the newest schema.
    command.check(scratch.config)


def test_other_clients_are_safe_even_if_the_first_policy_is_opened(
    scratch: Scratch, scratch_app: Engine
) -> None:
    command.upgrade(scratch.config, "0010")
    # A later mistake that lets every client see and write every client.
    scratch.run("CREATE POLICY mistake ON tenants FOR ALL USING (true) WITH CHECK (true)")
    another, changed = uuid.uuid4(), SETTINGS | {"guard_session_hours": 1}
    with tenant_session(another, engine=scratch_app) as session:
        assert session.execute(text("SELECT count(*) FROM tenants")).scalar_one() == 1
    assert _store(scratch_app, another, scratch.tenant_id, changed) == 0
    assert scratch.one(STORED) == SETTINGS
    # For its own client it can.
    assert _store(scratch_app, scratch.tenant_id, scratch.tenant_id, changed) == 1

    # It was the new policy that stopped it.
    scratch.run("DROP POLICY tenants_app_update ON tenants")
    assert _store(scratch_app, another, scratch.tenant_id, SETTINGS) == 1


@pytest.mark.parametrize("name", SETTING_NAMES)
def test_the_app_role_can_change_each_setting_of_the_admin_screens(
    scratch: Scratch, scratch_app: Engine, name: str
) -> None:
    command.upgrade(scratch.config, "0010")
    tenant_id, changed = scratch.tenant_id, SETTINGS | {name: VALUES[name]}
    assert _store(scratch_app, tenant_id, tenant_id, changed) == 1
    assert scratch.one(STORED) == changed
    without = {key: value for key, value in changed.items() if key != name}
    assert _store(scratch_app, tenant_id, tenant_id, without) == 1
    assert scratch.one(STORED) == without


def test_every_other_key_is_for_the_owner_role_only(scratch: Scratch, scratch_app: Engine) -> None:
    command.upgrade(scratch.config, "0010")
    tenant_id = scratch.tenant_id
    without_plan = {key: value for key, value in SETTINGS.items() if key != "plan"}
    refusals: tuple[object, ...] = (
        SETTINGS | {"plan": "paid"},
        SETTINGS | {"retention_days": 1},
        # Together with a setting that is allowed.
        SETTINGS | {"plan": "paid", "guard_session_hours": 1},
        without_plan,
        {},
        [],
    )
    for refused in refusals:
        with pytest.raises(ProgrammingError, match="only the owner role may change this setting"):
            _store(scratch_app, tenant_id, tenant_id, refused)
        assert scratch.one(STORED) == SETTINGS
    assert _store(scratch.engine, tenant_id, tenant_id, SETTINGS | {"plan": "paid"}) == 1
