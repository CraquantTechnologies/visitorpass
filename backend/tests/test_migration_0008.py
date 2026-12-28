"""Migration 0008 on a scratch database: what the app role may do with hosts, down and up again."""

import uuid
from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import ProgrammingError

from alembic import command
from app.db import tenant_session
from tests.conftest import DatabaseUrls
from tests.test_migration_0004 import VERSION, Scratch

INSERTED = {"id", "tenant_id", "name", "mobile", "email", "department", "site_id"}
UPDATED = {"name", "mobile", "email", "department", "active", "site_id"}
ISOLATION = "hosts_tenant_isolation PERMISSIVE ALL {public}"
APP_POLICIES = {
    "hosts_app_insert RESTRICTIVE INSERT {visitorpass_app}",
    "hosts_app_update RESTRICTIVE UPDATE {visitorpass_app}",
}


def _list(scratch: Scratch, sql: str) -> set[str]:
    return {item for item in str(scratch.one(sql)).split(",") if item}


def _columns(scratch: Scratch, right: str) -> set[str]:
    return _list(
        scratch,
        "SELECT coalesce(string_agg(column_name, ','), '') FROM information_schema.columns "  # noqa: S608
        "WHERE table_schema = 'public' AND table_name = 'hosts' "
        f"AND has_column_privilege('visitorpass_app', 'hosts', column_name::text, '{right}')",
    )


def _policies(scratch: Scratch) -> set[str]:
    return _list(
        scratch,
        "SELECT string_agg(concat_ws(' ', policyname, permissive, cmd, roles), ',') "
        "FROM pg_policies WHERE tablename = 'hosts'",
    )


def _check_before(scratch: Scratch) -> None:
    assert scratch.one(VERSION) == "0007"
    assert _columns(scratch, "INSERT") == _columns(scratch, "UPDATE") == set()
    assert _policies(scratch) == {ISOLATION}


def _check_after(scratch: Scratch) -> None:
    assert scratch.one(VERSION) == "0008"
    assert _columns(scratch, "INSERT") == INSERTED
    assert _columns(scratch, "UPDATE") == UPDATED
    assert _policies(scratch) == {ISOLATION, *APP_POLICIES}
    can_delete = "SELECT has_table_privilege('visitorpass_app', 'hosts', 'DELETE, TRUNCATE')"
    assert scratch.one(can_delete) is False


def _begin(urls: DatabaseUrls) -> Scratch:
    scratch = Scratch(urls)
    command.upgrade(scratch.config, "0007")
    scratch.run("INSERT INTO hosts (tenant_id, name) VALUES (:t, 'Asha')")
    return scratch


def test_down_and_up_again(scratch_database: DatabaseUrls) -> None:
    scratch = _begin(scratch_database)
    _check_before(scratch)
    command.upgrade(scratch.config, "0008")
    _check_after(scratch)
    command.downgrade(scratch.config, "0007")
    _check_before(scratch)
    # Reading them is an older right, and stays.
    assert scratch.one("SELECT has_table_privilege('visitorpass_app', 'hosts', 'SELECT')") is True
    assert scratch.one("SELECT count(*) FROM hosts") == 1

    command.upgrade(scratch.config, "0008")
    _check_after(scratch)
    # The models match the newest schema.
    command.check(scratch.config)


@pytest.fixture
def scratch_app(scratch_database: DatabaseUrls) -> Iterator[Engine]:
    engine = create_engine(scratch_database.app_url)
    yield engine
    # Before the database is dropped: the owner may not end the app role's connections.
    engine.dispose()


def test_they_hold_even_if_the_first_policy_is_opened(
    scratch_database: DatabaseUrls, scratch_app: Engine
) -> None:
    scratch = _begin(scratch_database)
    command.upgrade(scratch.config, "0008")
    # A later mistake that lets every client see and write every host.
    scratch.run("CREATE POLICY mistake ON hosts FOR ALL USING (true) WITH CHECK (true)")
    another = uuid.uuid4()
    with tenant_session(another, engine=scratch_app) as session:
        assert session.execute(text("SELECT count(*) FROM hosts")).scalar_one() == 1
        changed = session.execute(text("UPDATE hosts SET name = 'Taken' RETURNING id")).all()
        assert changed == []
    with pytest.raises(ProgrammingError, match="row-level security"):
        with tenant_session(another, engine=scratch_app) as session:
            session.execute(
                text("INSERT INTO hosts (tenant_id, name) VALUES (:t, 'x')"),
                {"t": scratch.tenant_id},
            )
    assert scratch.one("SELECT string_agg(name, ',') FROM hosts") == "Asha"
    # For its own client the app role can write.
    with tenant_session(scratch.tenant_id, engine=scratch_app) as session:
        session.execute(
            text("INSERT INTO hosts (tenant_id, name) VALUES (:t, 'Bina')"),
            {"t": scratch.tenant_id},
        )
    assert scratch.one("SELECT count(*) FROM hosts") == 2
