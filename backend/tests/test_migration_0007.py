"""Migration 0007 on a scratch database: down and up again, and the models match the schema."""

from alembic import command
from tests.conftest import DatabaseUrls
from tests.test_migration_0004 import VERSION, Scratch

INDEXES = (
    "SELECT count(*) FROM pg_indexes WHERE indexname IN ('visits_site_check_in_idx', "
    "'visits_visitor_idx', 'visits_check_out_at_idx', 'audit_events_occurred_at_idx', "
    "'audit_events_entity_idx')"
)
VALID = "SELECT bool_and(indisvalid) FROM pg_index"


def test_down_and_up_again(scratch_database: DatabaseUrls) -> None:
    scratch = Scratch(scratch_database)
    command.upgrade(scratch.config, "0006")
    scratch.visit(scratch.sites[0])
    assert scratch.one(INDEXES) == 0
    command.upgrade(scratch.config, "0007")
    assert scratch.one(INDEXES) == 5
    command.downgrade(scratch.config, "0006")
    assert (scratch.one(VERSION), scratch.one(INDEXES)) == ("0006", 0)
    assert scratch.one("SELECT count(*) FROM visits") == 1

    command.upgrade(scratch.config, "0007")
    assert (scratch.one(VERSION), scratch.one(INDEXES), scratch.one(VALID)) == ("0007", 5, True)
    command.check(scratch.config)
