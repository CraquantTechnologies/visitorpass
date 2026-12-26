"""Migration 0005 on a scratch database: down and up again, keeping hosts and visits."""

from alembic import command
from tests.conftest import DatabaseUrls
from tests.test_migration_0004 import COLUMNS, VERSION, Scratch

TABLES = "SELECT count(*) FROM pg_class WHERE relname IN ('visit_approvals', 'approval_links')"
FUNCTIONS = "SELECT count(*) FROM pg_proc WHERE proname = 'tenant_id_for_link'"
HOST_COLUMNS = COLUMNS.replace("'visits'", "'hosts'")


def test_down_and_up_again(scratch_database: DatabaseUrls) -> None:
    scratch = Scratch(scratch_database)
    command.upgrade(scratch.config, "0004")
    visits, hosts = scratch.one(COLUMNS), scratch.one(HOST_COLUMNS)
    scratch.visit(scratch.sites[0])
    scratch.run("INSERT INTO hosts (tenant_id, name) VALUES (:t, 'Asha')")

    command.upgrade(scratch.config, "0005")
    assert scratch.one("SELECT site_id IS NULL AND active FROM hosts") is True
    # Visits keep their columns: the approval is a separate record.
    assert scratch.one(COLUMNS) == visits
    scratch.run(
        "INSERT INTO visit_approvals (tenant_id, visit_id, host_id, state, expires_at) "
        "SELECT :t, v.id, h.id, 'pending', now() FROM visits v, hosts h",
        "INSERT INTO approval_links (tenant_id, approval_id, host_id, created_by, token_hash) "
        "SELECT :t, a.id, a.host_id, s.user_id, decode(repeat('00', 32), 'hex') "
        "FROM visit_approvals a JOIN visits v ON v.id = a.visit_id "
        "JOIN shifts s ON s.id = v.shift_id",
    )

    command.downgrade(scratch.config, "0004")
    assert scratch.one(VERSION) == "0004"
    assert scratch.one(HOST_COLUMNS) == hosts
    assert (scratch.one(TABLES), scratch.one(FUNCTIONS)) == (0, 0)
    assert scratch.one("SELECT count(*) FROM visits") == 1
    assert scratch.one("SELECT count(*) FROM hosts") == 1

    command.upgrade(scratch.config, "0005")
    assert scratch.one(VERSION) == "0005"
    command.check(scratch.config)
