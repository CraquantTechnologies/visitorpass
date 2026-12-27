"""Migration 0006 on a scratch database: down and up again, keeping users and guard sessions."""

import pytest
from sqlalchemy.exc import IntegrityError

from alembic import command
from tests.conftest import DatabaseUrls
from tests.test_migration_0004 import COLUMNS, VERSION, Scratch

TABLES = (
    "SELECT count(*) FROM pg_class "
    "WHERE relname IN ('admin_credentials', 'admin_recovery_codes') AND relkind = 'r'"
)
SESSION_COLUMNS = COLUMNS.replace("'visits'", "'sessions'")
SESSIONS_FORCED = "SELECT relforcerowsecurity FROM pg_class WHERE relname = 'sessions'"
CAN_CHANGE_DEVICE = (
    "SELECT has_column_privilege('visitorpass_app', 'sessions', 'device_id', 'UPDATE')"
)
ADMIN_SESSION = (
    "INSERT INTO sessions (tenant_id, family_id, user_id, token_hash, expires_at{column}) "
    "SELECT :t, gen_random_uuid(), id, decode(repeat('0a', 32), 'hex'), now(){value} "
    "FROM users WHERE role = 'admin'"
)


def test_down_and_up_again(scratch_database: DatabaseUrls) -> None:
    scratch = Scratch(scratch_database)
    command.upgrade(scratch.config, "0005")
    columns = scratch.one(SESSION_COLUMNS)
    scratch.run(
        # An admin with a site, as vp create-user allowed until now.
        "INSERT INTO users (tenant_id, role, user_code, name, site_id) "
        "SELECT :t, 'admin', 'boss', 'Asha', id FROM sites LIMIT 1",
        "INSERT INTO guard_devices (tenant_id, user_id, device_uid, last_seen_at) "
        "SELECT :t, id, gen_random_uuid(), now() FROM users WHERE role = 'guard' LIMIT 1",
        "INSERT INTO sessions (tenant_id, family_id, user_id, device_id, token_hash, expires_at) "
        "SELECT :t, gen_random_uuid(), user_id, id, decode(repeat('00', 32), 'hex'), now() "
        "FROM guard_devices",
    )

    command.upgrade(scratch.config, "0006")
    assert scratch.one("SELECT count(*) FROM sessions") == 1
    with pytest.raises(IntegrityError, match="sessions_kind_check"):
        scratch.run(ADMIN_SESSION.format(column="", value=""))
    scratch.run(
        ADMIN_SESSION.format(column=", last_used_at", value=", now()"),
        "INSERT INTO admin_credentials (tenant_id, user_id, password_hash, password_set_at, "
        "temporary_password_expires_at) SELECT :t, id, 'x', now(), now() FROM users "
        "WHERE role = 'admin'",
        "INSERT INTO admin_recovery_codes (tenant_id, user_id, code_hash) "
        "SELECT :t, user_id, decode(repeat('00', 32), 'hex') FROM admin_credentials",
    )
    assert scratch.one(CAN_CHANGE_DEVICE) is False

    command.downgrade(scratch.config, "0005")
    assert scratch.one(VERSION) == "0005"
    assert scratch.one(SESSION_COLUMNS) == columns
    assert scratch.one(TABLES) == 0
    # Only the admin's session is gone.
    assert scratch.one("SELECT count(*) FROM sessions WHERE device_id IS NOT NULL") == 1
    assert scratch.one("SELECT count(*) FROM users") == 3
    assert scratch.one(SESSIONS_FORCED) is True

    command.upgrade(scratch.config, "0006")
    assert (scratch.one(VERSION), scratch.one(TABLES)) == ("0006", 2)
    command.check(scratch.config)
