"""Migration 0009 on a scratch database: what the app role may do with users, and back again."""

import uuid
from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import IntegrityError, ProgrammingError

from alembic import command
from app.db import tenant_session
from tests.conftest import DatabaseUrls
from tests.test_migration_0004 import VERSION, Scratch

INSERTED = {
    *("id", "tenant_id", "site_id", "role", "user_code", "name", "mobile"),
    *("pin_hash", "must_change_pin"),
}
BEFORE = {"pin_hash", "must_change_pin", "failed_attempts", "locked_until"}
UPDATED = {"name", "mobile", "site_id", "status"}
ISOLATION = "users_tenant_isolation PERMISSIVE ALL {public}"
APP_POLICIES = {
    "users_app_insert RESTRICTIVE INSERT {visitorpass_app}",
    "users_app_update RESTRICTIVE UPDATE {visitorpass_app}",
}
TRIGGERS = (
    "SELECT coalesce(string_agg(tgname, ','), '') FROM pg_trigger "
    "WHERE tgrelid = 'users'::regclass AND NOT tgisinternal"
)
FUNCTION = "SELECT count(*) FROM pg_proc WHERE proname = 'users_block_admin_change'"
NEW_USER = (
    "INSERT INTO users (id, tenant_id, site_id, role, user_code, name, mobile, pin_hash, "
    "must_change_pin) VALUES (gen_random_uuid(), :t, :site, :role, :code, 'New', "
    "'+919876543212', 'x', true)"
)
CHANGES = ("name = 'Taken'", "mobile = '+919999999999'", "site_id = site_id", "status = 'disabled'")


def _list(scratch: Scratch, sql: str) -> set[str]:
    return {item for item in str(scratch.one(sql)).split(",") if item}


def _columns(scratch: Scratch, right: str) -> set[str]:
    return _list(
        scratch,
        "SELECT coalesce(string_agg(column_name, ','), '') FROM information_schema.columns "  # noqa: S608
        "WHERE table_schema = 'public' AND table_name = 'users' "
        f"AND has_column_privilege('visitorpass_app', 'users', column_name::text, '{right}')",
    )


def _policies(scratch: Scratch) -> set[str]:
    return _list(
        scratch,
        "SELECT string_agg(concat_ws(' ', policyname, permissive, cmd, roles), ',') "
        "FROM pg_policies WHERE tablename = 'users'",
    )


def _end_shift(scratch: Scratch, how: str) -> None:
    scratch.run(
        "UPDATE shifts SET ended_at = now(), ended_how = :how WHERE id = :site",
        how=how,
        site=scratch.sites[0],
    )


def _check_before(scratch: Scratch) -> None:
    assert scratch.one(VERSION) == "0008"
    assert _columns(scratch, "INSERT") == set()
    assert _columns(scratch, "UPDATE") == BEFORE
    assert _policies(scratch) == {ISOLATION}
    assert (scratch.one(TRIGGERS), scratch.one(FUNCTION)) == ("", 0)
    with pytest.raises(IntegrityError, match="shifts_ended_how_check"):
        _end_shift(scratch, "admin")


def _check_after(scratch: Scratch) -> None:
    assert scratch.one(VERSION) == "0009"
    assert _columns(scratch, "INSERT") == INSERTED
    assert _columns(scratch, "UPDATE") == BEFORE | UPDATED
    assert _policies(scratch) == {ISOLATION, *APP_POLICIES}
    assert (scratch.one(TRIGGERS), scratch.one(FUNCTION)) == ("users_app_keeps_admins", 1)
    can_delete = "SELECT has_table_privilege('visitorpass_app', 'users', 'DELETE, TRUNCATE')"
    assert scratch.one(can_delete) is False


@pytest.fixture
def scratch(scratch_database: DatabaseUrls) -> Iterator[Scratch]:
    """At 0008, with two guards, each on shift, and an admin."""
    scratch = Scratch(scratch_database)
    command.upgrade(scratch.config, "0008")
    scratch.run(
        "INSERT INTO users (tenant_id, role, user_code, name) VALUES (:t, 'admin', 'boss', 'Boss')"
    )
    yield scratch
    scratch.engine.dispose()


@pytest.fixture
def scratch_app(scratch_database: DatabaseUrls) -> Iterator[Engine]:
    engine = create_engine(scratch_database.app_url)
    yield engine
    # Before the database is dropped: the owner may not end the app role's connections.
    engine.dispose()


def _as_app(engine: Engine, tenant_id: uuid.UUID, sql: str, **params: object) -> int:
    """Run one statement as the app role and say how many rows it touched."""
    with tenant_session(tenant_id, engine=engine) as session:
        return len(session.execute(text(f"{sql} RETURNING id"), params).all())


def test_down_and_up_again(scratch: Scratch) -> None:
    _check_before(scratch)
    command.upgrade(scratch.config, "0009")
    _check_after(scratch)
    command.downgrade(scratch.config, "0008")
    _check_before(scratch)
    assert scratch.one("SELECT count(*) FROM users") == 3

    command.upgrade(scratch.config, "0009")
    _check_after(scratch)
    _end_shift(scratch, "admin")
    # The models match the newest schema.
    command.check(scratch.config)


def test_a_shift_ended_by_an_admin_stops_the_downgrade(scratch: Scratch) -> None:
    command.upgrade(scratch.config, "0009")
    _end_shift(scratch, "admin")
    with pytest.raises(
        IntegrityError, match="cannot go back to 0008: some shifts were ended by an admin"
    ):
        command.downgrade(scratch.config, "0008")
    _check_after(scratch)
    assert scratch.one("SELECT count(*) FROM shifts WHERE ended_how = 'admin'") == 1
    # The rule is still the new one.
    _end_shift(scratch, "admin")


def test_other_clients_are_safe_even_if_the_first_policy_is_opened(
    scratch: Scratch, scratch_app: Engine
) -> None:
    command.upgrade(scratch.config, "0009")
    # A later mistake that lets every client see and write every user.
    scratch.run("CREATE POLICY mistake ON users FOR ALL USING (true) WITH CHECK (true)")
    another, site = uuid.uuid4(), scratch.sites[0]
    with tenant_session(another, engine=scratch_app) as session:
        assert session.execute(text("SELECT count(*) FROM users")).scalar_one() == 3
    for change in CHANGES:
        assert _as_app(scratch_app, another, f"UPDATE users SET {change}") == 0  # noqa: S608
    guard = {"t": scratch.tenant_id, "site": site, "role": "guard", "code": "new"}
    with pytest.raises(ProgrammingError, match="row-level security"):
        _as_app(scratch_app, another, NEW_USER, **guard)
    assert scratch.one("SELECT count(*) FROM users WHERE name = 'R'") == 2
    # For its own client the app role can add a guard.
    assert _as_app(scratch_app, scratch.tenant_id, NEW_USER, **guard) == 1


def test_an_admin_is_out_of_reach_for_the_app_role_only(
    scratch: Scratch, scratch_app: Engine
) -> None:
    command.upgrade(scratch.config, "0009")
    tenant_id = scratch.tenant_id
    with pytest.raises(ProgrammingError, match="row-level security"):
        _as_app(
            scratch_app,
            tenant_id,
            NEW_USER,
            t=tenant_id,
            site=scratch.sites[0],
            role="admin",
            code="new",
        )
    for change in CHANGES:
        sql = f"UPDATE users SET {change} WHERE role = "  # noqa: S608
        with pytest.raises(ProgrammingError, match="only the owner role may change an admin"):
            _as_app(scratch_app, tenant_id, f"{sql}'admin'")
        assert _as_app(scratch_app, tenant_id, f"{sql}'guard'") == 2
    assert scratch.one("SELECT name || status FROM users WHERE role = 'admin'") == "Bossactive"
    # What admin sign-in writes when a password is wrong.
    lockout = "UPDATE users SET failed_attempts = 5, locked_until = now() WHERE role = 'admin'"
    assert _as_app(scratch_app, tenant_id, lockout) == 1
    # vp set-admin-active runs as the owner.
    scratch.run("UPDATE users SET status = 'disabled', name = 'Chief' WHERE role = 'admin'")
    assert scratch.one("SELECT name || status FROM users WHERE role = 'admin'") == "Chiefdisabled"
