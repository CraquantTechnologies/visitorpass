"""Migration 0004 on a scratch database: duplicates, and down and up again."""

import uuid

import pytest
from alembic.config import Config
from sqlalchemy import Connection, Engine, create_engine, text

from alembic import command
from app.db import tenant_session
from tests.conftest import DatabaseUrls, alembic_config

VERSION = "SELECT version_num FROM alembic_version"
FORCED = "SELECT relforcerowsecurity FROM pg_class WHERE relname IN ('visits', 'otp_challenges')"
COLUMNS = (
    "SELECT string_agg(column_name, ',' ORDER BY column_name) FROM information_schema.columns "
    "WHERE table_name = 'visits'"
)


class Scratch:
    """A database at 0003 with one client: two sites and one visitor."""

    def __init__(self, urls: DatabaseUrls) -> None:
        self.config: Config = alembic_config(urls.owner_url)
        self.engine: Engine = create_engine(urls.owner_url)
        self.tenant_id, self.visitor_id = uuid.uuid4(), uuid.uuid4()
        self.sites = [uuid.uuid4(), uuid.uuid4()]
        command.upgrade(self.config, "0003")
        self.run(
            "INSERT INTO tenants (id, name, code) VALUES (:t, 'Scratch', 'scratch')",
            "INSERT INTO visitors (id, tenant_id, mobile, name) "
            "VALUES (:visitor, :t, '+919876543210', 'Meera')",
        )
        for site in self.sites:
            self.run(
                "INSERT INTO sites (id, tenant_id, name) VALUES (:site, :t, 'S')",
                "INSERT INTO gates (id, tenant_id, site_id, name) VALUES (:site, :t, :site, 'G')",
                "INSERT INTO users (id, tenant_id, role, user_code, name, site_id, mobile, "
                "pin_hash) VALUES (:site, :t, 'guard', 'g-' || left(CAST(:site AS text), 8), 'R', "
                ":site, '+919876543211', 'x')",
                "INSERT INTO shifts (id, tenant_id, user_id, gate_id, started_at) "
                "VALUES (:site, :t, :site, :site, now())",
                site=site,
            )

    def run(self, *statements: str, **params: object) -> None:
        with tenant_session(self.tenant_id, engine=self.engine) as session:
            for statement in statements:
                used = {"t": self.tenant_id, "visitor": self.visitor_id} | params
                names = {k: v for k, v in used.items() if f":{k}" in statement}
                session.execute(text(statement), names)

    def one(self, sql: str) -> object:
        with tenant_session(self.tenant_id, engine=self.engine) as session:
            return session.execute(text(sql)).scalar_one()

    def forced(self) -> set[bool]:
        with self.engine.connect() as conn:
            return self._forced(conn)

    @staticmethod
    def _forced(conn: Connection) -> set[bool]:
        return set(conn.execute(text(FORCED)).scalars())

    def visit(self, site: uuid.UUID) -> None:
        self.run(
            "INSERT INTO visits (tenant_id, visitor_id, visitor_name, site_id, gate_id, shift_id, "
            "visitor_type, purpose, status, approval_method, otp_status_in, photo_path, "
            "consent_version, consent_at, check_in_at) VALUES (:t, :visitor, 'Meera', :site, "
            ":site, :site, 'visitor', 'x', 'checked_in', 'none', 'not_required', "
            "CAST(gen_random_uuid() AS text), 'v1', now(), now())",
            site=site,
        )


@pytest.fixture
def scratch(scratch_database: DatabaseUrls) -> Scratch:
    return Scratch(scratch_database)


# What decision 0011 gives for a development database.
CLEANUP = """
WITH ranked AS (
  SELECT id, row_number() OVER (
           PARTITION BY tenant_id, site_id, visitor_id ORDER BY check_in_at DESC, id) AS n
  FROM visits WHERE status = 'checked_in')
UPDATE visits v
SET status = 'checked_out', check_out_at = now(),
    check_out_method = 'force_out', force_out_reason = 'duplicate_entry'
FROM ranked r WHERE r.id = v.id AND r.n > 1
"""


def test_duplicates_stop_it_and_nothing_changes(scratch: Scratch) -> None:
    for _ in range(3):
        scratch.visit(scratch.sites[0])
    scratch.visit(scratch.sites[1])  # one per site is fine
    columns = scratch.one(COLUMNS)
    with pytest.raises(RuntimeError) as error:
        command.upgrade(scratch.config, "0004")
    assert "0004 stopped: 1 visitors have more than one open visit at the same site" in str(
        error.value
    )
    assert "(3 open visits, 2 to close). Nothing was changed." in str(error.value)
    assert "Meera" not in str(error.value) and "98765" not in str(error.value)
    assert scratch.one(VERSION) == "0003"
    assert scratch.one(COLUMNS) == columns
    assert scratch.one("SELECT count(*) FROM visits WHERE status = 'checked_in'") == 4
    assert scratch.forced() == {True}

    scratch.run(CLEANUP)
    command.upgrade(scratch.config, "0004")
    assert scratch.one(VERSION) == "0004"
    assert scratch.one("SELECT count(*) FROM visits WHERE status = 'checked_in'") == 2


def test_down_and_up_again(scratch: Scratch) -> None:
    columns = scratch.one(COLUMNS)
    scratch.visit(scratch.sites[0])
    command.upgrade(scratch.config, "0004")
    scratch.run(
        "INSERT INTO otp_challenges (tenant_id, purpose, mobile, device_uid, code_hmac, "
        "expires_at) SELECT :t, p, '+919876543210', gen_random_uuid(), "
        "decode(repeat('00', 32), 'hex'), now() "
        "FROM unnest(ARRAY['visitor_check_in', 'visitor_check_out']) AS p",
    )
    command.downgrade(scratch.config, "0003")
    assert scratch.one(COLUMNS) == columns
    assert scratch.one("SELECT count(*) FROM visits") == 1
    assert scratch.one("SELECT string_agg(purpose, ',') FROM otp_challenges") == "visitor_check_in"
    assert not scratch.one("SELECT has_any_column_privilege('visitorpass_app', 'visits', 'UPDATE')")
    assert scratch.forced() == {True}
    command.upgrade(scratch.config, "0004")
    assert scratch.one(VERSION) == "0004"


def test_models_and_migrations_agree(scratch: Scratch) -> None:
    command.upgrade(scratch.config, "head")
    command.check(scratch.config)
