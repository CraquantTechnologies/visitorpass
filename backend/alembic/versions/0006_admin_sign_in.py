"""Admin sign-in: passwords, authenticator set-up, recovery codes and admin sessions.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-26
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# An unset or empty app.tenant_id gives NULL, which matches no rows.
CURRENT_TENANT = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"
APP_ROLE = "visitorpass_app"

# As in 0002: every reference below is composite and starts with tenant_id, because foreign
# key checks bypass row-level security.
COMMON = """
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants (id),
            created_at timestamptz NOT NULL DEFAULT now(),
"""

# Table name to the app role's grants. Nobody gets DELETE. The app role cannot INSERT
# credentials, so no bug in the API can make somebody an admin.
GRANTS: dict[str, tuple[str, ...]] = {
    "admin_credentials": (
        "SELECT",
        "UPDATE (password_hash, must_change_password, password_set_at, "
        "temporary_password_expires_at, totp_setup_id, totp_enabled_at, totp_last_step, "
        "code_failures)",
    ),
    "admin_recovery_codes": ("SELECT", "INSERT", "UPDATE (used_at, revoked_at)"),
}


def upgrade() -> None:
    # The authenticator's secret is not stored: it is computed from totp_setup_id with
    # ADMIN_AUTH_KEY (docs/decisions/0013).
    op.execute(
        f"""
        CREATE TABLE admin_credentials ({COMMON}
            user_id uuid NOT NULL,
            password_hash text NOT NULL,
            must_change_password boolean NOT NULL DEFAULT true,
            password_set_at timestamptz NOT NULL,
            temporary_password_expires_at timestamptz,
            totp_setup_id uuid,
            totp_enabled_at timestamptz,
            totp_last_step bigint,
            code_failures integer NOT NULL DEFAULT 0,
            CONSTRAINT admin_credentials_temporary_check
                CHECK (must_change_password = (temporary_password_expires_at IS NOT NULL)),
            CONSTRAINT admin_credentials_totp_check
                CHECK (totp_enabled_at IS NULL OR totp_setup_id IS NOT NULL),
            CONSTRAINT admin_credentials_code_failures_check CHECK (code_failures >= 0),
            CONSTRAINT admin_credentials_user_key UNIQUE (tenant_id, user_id),
            CONSTRAINT admin_credentials_user_fkey FOREIGN KEY (tenant_id, user_id)
                REFERENCES users (tenant_id, id)
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE admin_recovery_codes ({COMMON}
            user_id uuid NOT NULL,
            code_hash bytea NOT NULL,
            used_at timestamptz,
            revoked_at timestamptz,
            CONSTRAINT admin_recovery_codes_code_hash_check CHECK (octet_length(code_hash) = 32),
            CONSTRAINT admin_recovery_codes_code_key UNIQUE (tenant_id, user_id, code_hash),
            CONSTRAINT admin_recovery_codes_user_fkey FOREIGN KEY (tenant_id, user_id)
                REFERENCES users (tenant_id, id)
        )
        """
    )
    for table, grants in GRANTS.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY {table}_tenant_isolation ON {table}
                FOR ALL
                USING (tenant_id = {CURRENT_TENANT})
                WITH CHECK (tenant_id = {CURRENT_TENANT})
            """
        )
        for grant in grants:
            op.execute(f"GRANT {grant} ON {table} TO {APP_ROLE}")

    # An admin has no guard device, and an admin's session also ends when it is not used. So a
    # session has either a device (guard) or a time of last use (admin).
    op.execute("ALTER TABLE sessions ALTER COLUMN device_id DROP NOT NULL")
    op.execute("ALTER TABLE sessions ADD COLUMN last_used_at timestamptz")
    op.execute(
        "ALTER TABLE sessions ADD CONSTRAINT sessions_kind_check "
        "CHECK ((device_id IS NULL) = (last_used_at IS NOT NULL))"
    )
    op.execute(f"GRANT UPDATE (last_used_at) ON sessions TO {APP_ROLE}")


def downgrade() -> None:
    """Loses every admin's password, authenticator set-up, recovery codes and session."""
    # Row-level security is forced on the owner too, so without this no row would be deleted.
    op.execute("ALTER TABLE sessions NO FORCE ROW LEVEL SECURITY")
    op.execute("DELETE FROM sessions WHERE device_id IS NULL")
    op.execute("ALTER TABLE sessions FORCE ROW LEVEL SECURITY")
    # Dropping the column also drops its grant and sessions_kind_check.
    op.execute("ALTER TABLE sessions DROP COLUMN last_used_at")
    op.execute("ALTER TABLE sessions ALTER COLUMN device_id SET NOT NULL")
    op.execute("DROP TABLE admin_recovery_codes")
    op.execute("DROP TABLE admin_credentials")
