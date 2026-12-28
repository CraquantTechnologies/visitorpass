"""Indexes for the admin's register, dashboard, reports and audit screen. No table changes.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-27
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Before a live client, build such indexes with CONCURRENTLY: these stop writes meanwhile.
INDEXES = {
    # The register, its export and the reports, with a site filter.
    "visits_site_check_in_idx": "visits (tenant_id, site_id, check_in_at DESC, id DESC)",
    # The register, searched by a full mobile.
    "visits_visitor_idx": "visits (tenant_id, visitor_id, check_in_at DESC)",
    # The average time inside, and overrides at the exit.
    "visits_check_out_at_idx": "visits (tenant_id, check_out_at) WHERE status = 'checked_out'",
    # The audit trail by date.
    "audit_events_occurred_at_idx": "audit_events (tenant_id, occurred_at, seq)",
    # The timeline of a visit.
    "audit_events_entity_idx": "audit_events (tenant_id, entity_type, entity_id, seq)",
}


def upgrade() -> None:
    for name, columns in INDEXES.items():
        op.execute(f"CREATE INDEX {name} ON {columns}")


def downgrade() -> None:
    for name in INDEXES:
        op.execute(f"DROP INDEX {name}")
