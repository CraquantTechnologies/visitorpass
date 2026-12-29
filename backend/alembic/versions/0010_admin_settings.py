"""The API may change a client's settings, for the admin screens, and nothing else of a client.

Until now only the owner role (app.cli) could. No table changes.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-29
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# An unset or empty app.tenant_id gives NULL, which matches no rows.
CURRENT_TENANT = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"
APP_ROLE = "visitorpass_app"

# The settings of app.services.tenant_settings on this day. A new one for the admin screens needs
# a migration that adds it here, which is the point: other keys stay with the owner role.
KEYS = (
    "otp_at_check_in, otp_at_check_out, allowed_country_codes, approval_expiry_minutes, "
    "guard_session_hours"
)


def upgrade() -> None:
    # tenants_tenant_isolation (0001) already checks the client for every command. This one is
    # restrictive: a row must pass it as well, whatever another policy allows later.
    op.execute(
        f"""
        CREATE POLICY tenants_app_update ON tenants
            AS RESTRICTIVE FOR UPDATE TO {APP_ROLE}
            USING (id = {CURRENT_TENANT})
            WITH CHECK (id = {CURRENT_TENANT})
        """
    )
    # A grant covers the whole JSON column, so a trigger keeps its other keys.
    # It does not run as its owner, so current_user is whoever sent the UPDATE.
    op.execute(
        """
        CREATE FUNCTION tenants_block_other_settings() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'only the owner role may change this setting'
                USING ERRCODE = 'insufficient_privilege';
        END
        $$
        """
    )
    allowed = f"'{{{KEYS}}}'::text[]"
    op.execute(
        f"""
        CREATE TRIGGER tenants_app_keeps_settings
            BEFORE UPDATE OF settings ON tenants
            FOR EACH ROW
            WHEN (
                current_user = '{APP_ROLE}'
                AND (OLD.settings - {allowed}) IS DISTINCT FROM (NEW.settings - {allowed})
            )
            EXECUTE FUNCTION tenants_block_other_settings()
        """
    )
    op.execute(f"GRANT UPDATE (settings) ON tenants TO {APP_ROLE}")


def downgrade() -> None:
    """The settings stay as they are. The code of 0009 ignores the ones it does not know."""
    op.execute(f"REVOKE UPDATE (settings) ON tenants FROM {APP_ROLE}")
    op.execute("DROP TRIGGER tenants_app_keeps_settings ON tenants")
    op.execute("DROP FUNCTION tenants_block_other_settings()")
    op.execute("DROP POLICY tenants_app_update ON tenants")
