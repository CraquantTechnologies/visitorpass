"""Guard sign-in: tenant codes, gates, users, devices, shifts, codes, OTPs and sessions.

See docs/decisions/0007-guard-authentication.md.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-23
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# An unset or empty app.tenant_id gives NULL, which matches no rows.
CURRENT_TENANT = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"
APP_ROLE = "visitorpass_app"
OWNER_ROLE = "visitorpass_owner"

# Every table starts with these. Foreign key checks bypass row-level security, so every
# reference below is composite and starts with tenant_id: it cannot cross tenants.
COMMON = """
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants (id),
            created_at timestamptz NOT NULL DEFAULT now(),
"""

# Table name to the app role's grants. Nobody gets DELETE.
GRANTS: dict[str, tuple[str, ...]] = {
    "gates": ("SELECT",),
    "users": ("SELECT", "UPDATE (pin_hash, must_change_pin, failed_attempts, locked_until)"),
    "guard_devices": ("SELECT", "INSERT", "UPDATE (last_seen_at, revoked_at, revoked_by)"),
    "shifts": ("SELECT", "INSERT", "UPDATE (ended_at, ended_how)"),
    "backup_codes": ("SELECT", "INSERT", "UPDATE (used_at, revoked_at)"),
    "otp_challenges": ("SELECT", "INSERT", "UPDATE (attempts, verified_at)"),
    "sessions": ("SELECT", "INSERT", "UPDATE (rotated_at, replaced_by, revoked_at)"),
}


def upgrade() -> None:
    # Fails if a tenant already exists: its code must be chosen by a person.
    op.execute("ALTER TABLE tenants ADD COLUMN code text NOT NULL")
    op.execute("ALTER TABLE tenants ADD CONSTRAINT tenants_code_key UNIQUE (code)")
    op.execute(
        "ALTER TABLE tenants ADD CONSTRAINT tenants_code_check CHECK (code ~ '^[a-z0-9-]{3,20}$')"
    )

    op.execute(
        f"""
        CREATE TABLE gates ({COMMON}
            site_id uuid NOT NULL,
            name text NOT NULL,
            status text NOT NULL DEFAULT 'active',
            CONSTRAINT gates_status_check CHECK (status IN ('active', 'inactive')),
            CONSTRAINT gates_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT gates_site_fkey FOREIGN KEY (tenant_id, site_id)
                REFERENCES sites (tenant_id, id)
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE users ({COMMON}
            site_id uuid,
            role text NOT NULL,
            user_code text NOT NULL,
            name text NOT NULL,
            mobile text,
            status text NOT NULL DEFAULT 'active',
            pin_hash text,
            must_change_pin boolean NOT NULL DEFAULT false,
            failed_attempts integer NOT NULL DEFAULT 0,
            locked_until timestamptz,
            CONSTRAINT users_role_check CHECK (role IN ('guard', 'admin')),
            CONSTRAINT users_status_check CHECK (status IN ('active', 'disabled')),
            CONSTRAINT users_user_code_check CHECK (user_code ~ '^[a-z0-9-]{{2,20}}$'),
            CONSTRAINT users_mobile_check CHECK (mobile ~ '^\\+91[6-9][0-9]{{9}}$'),
            CONSTRAINT users_failed_attempts_check CHECK (failed_attempts >= 0),
            CONSTRAINT users_guard_fields_check CHECK (
                role <> 'guard'
                OR (site_id IS NOT NULL AND mobile IS NOT NULL AND pin_hash IS NOT NULL)
            ),
            CONSTRAINT users_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT users_tenant_id_user_code_key UNIQUE (tenant_id, user_code),
            CONSTRAINT users_site_fkey FOREIGN KEY (tenant_id, site_id)
                REFERENCES sites (tenant_id, id)
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE guard_devices ({COMMON}
            user_id uuid NOT NULL,
            device_uid uuid NOT NULL,
            last_seen_at timestamptz NOT NULL,
            revoked_at timestamptz,
            revoked_by uuid,
            CONSTRAINT guard_devices_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT guard_devices_user_device_key UNIQUE (tenant_id, user_id, device_uid),
            CONSTRAINT guard_devices_user_fkey FOREIGN KEY (tenant_id, user_id)
                REFERENCES users (tenant_id, id),
            CONSTRAINT guard_devices_revoked_by_fkey FOREIGN KEY (tenant_id, revoked_by)
                REFERENCES users (tenant_id, id)
        )
        """
    )
    op.execute("CREATE INDEX guard_devices_device_uid_idx ON guard_devices (tenant_id, device_uid)")
    op.execute(
        f"""
        CREATE TABLE shifts ({COMMON}
            user_id uuid NOT NULL,
            gate_id uuid NOT NULL,
            started_at timestamptz NOT NULL,
            ended_at timestamptz,
            ended_how text,
            CONSTRAINT shifts_ended_how_check
                CHECK (ended_how IN ('guard', 'logout', 'expired')),
            CONSTRAINT shifts_ended_check CHECK ((ended_at IS NULL) = (ended_how IS NULL)),
            CONSTRAINT shifts_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT shifts_user_fkey FOREIGN KEY (tenant_id, user_id)
                REFERENCES users (tenant_id, id),
            CONSTRAINT shifts_gate_fkey FOREIGN KEY (tenant_id, gate_id)
                REFERENCES gates (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX shifts_one_open_per_guard ON shifts (tenant_id, user_id) "
        "WHERE ended_at IS NULL"
    )
    op.execute(
        f"""
        CREATE TABLE backup_codes ({COMMON}
            user_id uuid NOT NULL,
            code_hash bytea NOT NULL,
            issued_by uuid,
            expires_at timestamptz NOT NULL,
            used_at timestamptz,
            revoked_at timestamptz,
            CONSTRAINT backup_codes_code_hash_check CHECK (octet_length(code_hash) = 32),
            CONSTRAINT backup_codes_user_fkey FOREIGN KEY (tenant_id, user_id)
                REFERENCES users (tenant_id, id),
            CONSTRAINT backup_codes_issued_by_fkey FOREIGN KEY (tenant_id, issued_by)
                REFERENCES users (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX backup_codes_one_live_per_user ON backup_codes (tenant_id, user_id) "
        "WHERE used_at IS NULL AND revoked_at IS NULL"
    )
    op.execute(
        f"""
        CREATE TABLE otp_challenges ({COMMON}
            purpose text NOT NULL,
            user_id uuid,
            mobile text NOT NULL,
            device_uid uuid NOT NULL,
            code_hmac bytea NOT NULL,
            expires_at timestamptz NOT NULL,
            attempts integer NOT NULL DEFAULT 0,
            verified_at timestamptz,
            CONSTRAINT otp_challenges_purpose_check CHECK (purpose IN ('guard_login')),
            CONSTRAINT otp_challenges_user_check
                CHECK (purpose <> 'guard_login' OR user_id IS NOT NULL),
            CONSTRAINT otp_challenges_code_hmac_check CHECK (octet_length(code_hmac) = 32),
            CONSTRAINT otp_challenges_attempts_check CHECK (attempts >= 0),
            CONSTRAINT otp_challenges_user_fkey FOREIGN KEY (tenant_id, user_id)
                REFERENCES users (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE INDEX otp_challenges_mobile_idx ON otp_challenges (tenant_id, mobile, created_at)"
    )
    op.execute(
        "CREATE INDEX otp_challenges_device_idx "
        "ON otp_challenges (tenant_id, device_uid, created_at)"
    )
    op.execute(
        f"""
        CREATE TABLE sessions ({COMMON}
            family_id uuid NOT NULL,
            user_id uuid NOT NULL,
            device_id uuid NOT NULL,
            token_hash bytea NOT NULL,
            expires_at timestamptz NOT NULL,
            rotated_at timestamptz,
            replaced_by uuid,
            revoked_at timestamptz,
            CONSTRAINT sessions_token_hash_check CHECK (octet_length(token_hash) = 32),
            CONSTRAINT sessions_rotated_check
                CHECK ((rotated_at IS NULL) = (replaced_by IS NULL)),
            CONSTRAINT sessions_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT sessions_token_hash_key UNIQUE (tenant_id, token_hash),
            CONSTRAINT sessions_user_fkey FOREIGN KEY (tenant_id, user_id)
                REFERENCES users (tenant_id, id),
            CONSTRAINT sessions_device_fkey FOREIGN KEY (tenant_id, device_id)
                REFERENCES guard_devices (tenant_id, id),
            CONSTRAINT sessions_replaced_by_fkey FOREIGN KEY (tenant_id, replaced_by)
                REFERENCES sessions (tenant_id, id)
        )
        """
    )
    op.execute("CREATE INDEX sessions_family_idx ON sessions (tenant_id, family_id)")
    op.execute("CREATE INDEX sessions_user_idx ON sessions (tenant_id, user_id)")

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

    # At login there is a tenant code but no tenant yet. Row-level security is forced on the
    # function's owner too, so the owner (never the app role) may read active tenants.
    op.execute(
        f"""
        CREATE POLICY tenants_owner_code_lookup ON tenants
            FOR SELECT TO {OWNER_ROLE}
            USING (status = 'active')
        """
    )
    op.execute(
        """
        CREATE FUNCTION tenant_id_for_code(p_code text) RETURNS uuid
        LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp
        AS $$
            SELECT id FROM public.tenants WHERE code = p_code AND status = 'active'
        $$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION tenant_id_for_code(text) FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION tenant_id_for_code(text) TO {APP_ROLE}")


def downgrade() -> None:
    op.execute("DROP FUNCTION tenant_id_for_code(text)")
    op.execute("DROP POLICY tenants_owner_code_lookup ON tenants")
    for table in (
        "sessions",
        "otp_challenges",
        "backup_codes",
        "shifts",
        "guard_devices",
        "users",
        "gates",
    ):
        op.execute(f"DROP TABLE {table}")
    op.execute("ALTER TABLE tenants DROP COLUMN code")
