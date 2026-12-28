"""The API may add and change guards, for the admin screens, but never an admin.

Until now only the owner role (app.cli) could. Nobody gets DELETE: a guard is switched off.
A shift can now also be ended by an admin.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-28
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# An unset or empty app.tenant_id gives NULL, which matches no rows.
CURRENT_TENANT = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"
APP_ROLE = "visitorpass_app"

# Exactly what app.services.admin_guards writes. The other columns of a new guard are defaults.
# The app role can already update the PIN and the lockout columns (0002).
INSERTED = "id, tenant_id, site_id, role, user_code, name, mobile, pin_hash, must_change_pin"
UPDATED = "name, mobile, site_id, status"


def upgrade() -> None:
    # users_tenant_isolation (0002) already checks the client for every command. These two are
    # restrictive: a row must pass them as well, whatever another policy allows later.
    op.execute(
        f"""
        CREATE POLICY users_app_insert ON users
            AS RESTRICTIVE FOR INSERT TO {APP_ROLE}
            WITH CHECK (tenant_id = {CURRENT_TENANT} AND role = 'guard')
        """
    )
    op.execute(
        f"""
        CREATE POLICY users_app_update ON users
            AS RESTRICTIVE FOR UPDATE TO {APP_ROLE}
            USING (tenant_id = {CURRENT_TENANT})
            WITH CHECK (tenant_id = {CURRENT_TENANT})
        """
    )
    # Grants and policies cannot tell these columns of an admin from a guard's, and admin
    # sign-in updates the lockout columns of an admin's row. So a trigger keeps the rest of it.
    # It does not run as its owner, so current_user is whoever sent the UPDATE.
    op.execute(
        """
        CREATE FUNCTION users_block_admin_change() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'only the owner role may change an admin'
                USING ERRCODE = 'insufficient_privilege';
        END
        $$
        """
    )
    op.execute(
        f"""
        CREATE TRIGGER users_app_keeps_admins
            BEFORE UPDATE OF {UPDATED} ON users
            FOR EACH ROW
            WHEN (OLD.role <> 'guard' AND current_user = '{APP_ROLE}')
            EXECUTE FUNCTION users_block_admin_change()
        """
    )
    op.execute(f"GRANT INSERT ({INSERTED}) ON users TO {APP_ROLE}")
    op.execute(f"GRANT UPDATE ({UPDATED}) ON users TO {APP_ROLE}")

    op.execute("ALTER TABLE shifts DROP CONSTRAINT shifts_ended_how_check")
    op.execute(
        "ALTER TABLE shifts ADD CONSTRAINT shifts_ended_how_check "
        "CHECK (ended_how IN ('guard', 'logout', 'expired', 'admin'))"
    )


def downgrade() -> None:
    """Fails, changing nothing, if an admin has ended a shift: 0008 cannot hold it."""
    # Row-level security is forced on the owner too, so counting the shifts would find none.
    # Adding the constraint looks at every row.
    op.execute(
        """
        DO $$
        BEGIN
            ALTER TABLE shifts DROP CONSTRAINT shifts_ended_how_check;
            ALTER TABLE shifts ADD CONSTRAINT shifts_ended_how_check
                CHECK (ended_how IN ('guard', 'logout', 'expired'));
        EXCEPTION WHEN check_violation THEN
            RAISE EXCEPTION 'cannot go back to 0008: some shifts were ended by an admin'
                USING ERRCODE = 'check_violation';
        END
        $$
        """
    )
    op.execute(f"REVOKE UPDATE ({UPDATED}) ON users FROM {APP_ROLE}")
    op.execute(f"REVOKE INSERT ({INSERTED}) ON users FROM {APP_ROLE}")
    op.execute("DROP TRIGGER users_app_keeps_admins ON users")
    op.execute("DROP FUNCTION users_block_admin_change()")
    op.execute("DROP POLICY users_app_update ON users")
    op.execute("DROP POLICY users_app_insert ON users")
