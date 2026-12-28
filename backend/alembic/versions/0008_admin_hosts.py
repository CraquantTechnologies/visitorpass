"""The API may add and change hosts, for the admin screens. No table changes.

Until now only the owner role (app.cli) could. Nobody gets DELETE: a host is switched off.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-28
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# An unset or empty app.tenant_id gives NULL, which matches no rows.
CURRENT_TENANT = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"
APP_ROLE = "visitorpass_app"

# Exactly what app.services.hosts writes. On a new host, active and created_at are defaults.
INSERTED = "id, tenant_id, name, mobile, email, department, site_id"
UPDATED = "name, mobile, email, department, active, site_id"


def upgrade() -> None:
    # hosts_tenant_isolation (0003) already checks the client for every command. These two are
    # restrictive: a row must pass them as well, whatever another policy allows later.
    op.execute(
        f"""
        CREATE POLICY hosts_app_insert ON hosts
            AS RESTRICTIVE FOR INSERT TO {APP_ROLE}
            WITH CHECK (tenant_id = {CURRENT_TENANT})
        """
    )
    op.execute(
        f"""
        CREATE POLICY hosts_app_update ON hosts
            AS RESTRICTIVE FOR UPDATE TO {APP_ROLE}
            USING (tenant_id = {CURRENT_TENANT})
            WITH CHECK (tenant_id = {CURRENT_TENANT})
        """
    )
    op.execute(f"GRANT INSERT ({INSERTED}) ON hosts TO {APP_ROLE}")
    op.execute(f"GRANT UPDATE ({UPDATED}) ON hosts TO {APP_ROLE}")


def downgrade() -> None:
    op.execute(f"REVOKE UPDATE ({UPDATED}) ON hosts FROM {APP_ROLE}")
    op.execute(f"REVOKE INSERT ({INSERTED}) ON hosts FROM {APP_ROLE}")
    op.execute("DROP POLICY hosts_app_update ON hosts")
    op.execute("DROP POLICY hosts_app_insert ON hosts")
