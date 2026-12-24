"""Visitor entry: tenant settings, hosts, visitors, photos, visits and idempotency keys.

See docs/decisions/0009-visitor-entry.md.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-24
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# An unset or empty app.tenant_id gives NULL, which matches no rows.
CURRENT_TENANT = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"
APP_ROLE = "visitorpass_app"

# Any country. Which codes a client accepts is a setting, checked by app.mobile.
E164 = r"^\+[1-9][0-9]{7,14}$"
INDIAN = r"^\+91[6-9][0-9]{9}$"
OVERRIDE_REASONS = "('sms_not_received', 'phone_off_or_no_signal', 'other')"
OTP_STATUSES = "('verified', 'overridden', 'failed', 'not_required')"

# As in 0002: every reference below is composite and starts with tenant_id, because foreign
# key checks bypass row-level security.
COMMON = """
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants (id),
            created_at timestamptz NOT NULL DEFAULT now(),
"""

# Table name to the app role's grants. Nobody gets DELETE. Later slices add what they need.
GRANTS: dict[str, tuple[str, ...]] = {
    "hosts": ("SELECT",),
    "visitors": ("SELECT", "INSERT", "UPDATE (company, last_visit_at)"),
    "photo_uploads": ("SELECT", "INSERT", "UPDATE (used_at)"),
    "visits": ("SELECT", "INSERT"),
    "idempotency_keys": ("SELECT", "INSERT"),
}
OTP_COLUMNS = "used_at, overridden_at, override_reason, override_note"


def upgrade() -> None:
    # The app role already has SELECT on tenants; only the owner role can change settings.
    op.execute("ALTER TABLE tenants ADD COLUMN settings jsonb NOT NULL DEFAULT '{}'::jsonb")
    op.execute(
        "ALTER TABLE tenants ADD CONSTRAINT tenants_settings_check "
        "CHECK (jsonb_typeof(settings) = 'object')"
    )

    op.execute("ALTER TABLE users DROP CONSTRAINT users_mobile_check")
    op.execute(f"ALTER TABLE users ADD CONSTRAINT users_mobile_check CHECK (mobile ~ '{E164}')")

    op.execute(
        f"""
        ALTER TABLE otp_challenges
            ADD COLUMN used_at timestamptz,
            ADD COLUMN overridden_at timestamptz,
            ADD COLUMN override_reason text,
            ADD COLUMN override_note text,
            DROP CONSTRAINT otp_challenges_purpose_check,
            ADD CONSTRAINT otp_challenges_purpose_check
                CHECK (purpose IN ('guard_login', 'visitor_check_in')),
            ADD CONSTRAINT otp_challenges_override_reason_check
                CHECK (override_reason IN {OVERRIDE_REASONS}),
            ADD CONSTRAINT otp_challenges_override_check CHECK (
                (overridden_at IS NULL) = (override_reason IS NULL)
                AND (overridden_at IS NULL) = (override_note IS NULL)
            )
        """
    )
    op.execute(f"GRANT UPDATE ({OTP_COLUMNS}) ON otp_challenges TO {APP_ROLE}")

    op.execute(
        f"""
        CREATE TABLE hosts ({COMMON}
            name text NOT NULL,
            mobile text,
            email text,
            department text,
            active boolean NOT NULL DEFAULT true,
            CONSTRAINT hosts_mobile_check CHECK (mobile ~ '{E164}'),
            CONSTRAINT hosts_tenant_id_id_key UNIQUE (tenant_id, id)
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE visitors ({COMMON}
            mobile text NOT NULL,
            name text NOT NULL,
            company text,
            last_visit_at timestamptz,
            CONSTRAINT visitors_mobile_check CHECK (mobile ~ '{E164}'),
            CONSTRAINT visitors_tenant_id_id_key UNIQUE (tenant_id, id)
        )
        """
    )
    # Not unique: several people can share a mobile.
    op.execute("CREATE INDEX visitors_mobile_idx ON visitors (tenant_id, mobile)")
    op.execute(
        f"""
        CREATE TABLE photo_uploads ({COMMON}
            user_id uuid NOT NULL,
            storage_path text NOT NULL,
            content_type text NOT NULL,
            size_bytes integer NOT NULL,
            expires_at timestamptz NOT NULL,
            used_at timestamptz,
            CONSTRAINT photo_uploads_size_check CHECK (size_bytes > 0),
            CONSTRAINT photo_uploads_storage_path_key UNIQUE (tenant_id, storage_path),
            CONSTRAINT photo_uploads_user_fkey FOREIGN KEY (tenant_id, user_id)
                REFERENCES users (tenant_id, id)
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE visits ({COMMON}
            visitor_id uuid NOT NULL,
            visitor_name text NOT NULL,
            visitor_company text,
            site_id uuid NOT NULL,
            gate_id uuid NOT NULL,
            shift_id uuid NOT NULL,
            visitor_type text NOT NULL,
            purpose text NOT NULL,
            host_id uuid,
            status text NOT NULL,
            approval_method text NOT NULL,
            otp_status_in text NOT NULL,
            otp_status_out text,
            otp_verified_at timestamptz,
            otp_override_reason text,
            otp_override_note text,
            photo_path text NOT NULL,
            id_type text,
            id_last4 text,
            consent_version text NOT NULL,
            consent_at timestamptz NOT NULL,
            check_in_at timestamptz,
            check_out_at timestamptz,
            check_out_by uuid,
            check_out_method text,
            force_out_reason text,
            CONSTRAINT visits_status_check CHECK (status IN (
                'pending_approval', 'approved', 'checked_in', 'checked_out', 'rejected',
                'cancelled', 'expired'
            )),
            CONSTRAINT visits_approval_method_check CHECK (approval_method IN (
                'none', 'guard_phone', 'guard_in_person', 'guard_other', 'host_link'
            )),
            CONSTRAINT visits_otp_status_in_check CHECK (otp_status_in IN {OTP_STATUSES}),
            CONSTRAINT visits_otp_status_out_check CHECK (otp_status_out IN {OTP_STATUSES}),
            CONSTRAINT visits_override_reason_check
                CHECK (otp_override_reason IN {OVERRIDE_REASONS}),
            CONSTRAINT visits_override_check CHECK (
                otp_status_in <> 'overridden'
                OR (otp_override_reason IS NOT NULL AND otp_override_note IS NOT NULL)
            ),
            CONSTRAINT visits_id_check CHECK ((id_type IS NULL) = (id_last4 IS NULL)),
            CONSTRAINT visits_id_last4_check CHECK (id_last4 ~ '^[A-Z0-9]{{4}}$'),
            CONSTRAINT visits_check_in_check CHECK (
                status NOT IN ('checked_in', 'checked_out') OR check_in_at IS NOT NULL
            ),
            CONSTRAINT visits_check_out_method_check
                CHECK (check_out_method IN ('mobile_lookup', 'force_out')),
            CONSTRAINT visits_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT visits_photo_path_key UNIQUE (tenant_id, photo_path),
            CONSTRAINT visits_visitor_fkey FOREIGN KEY (tenant_id, visitor_id)
                REFERENCES visitors (tenant_id, id),
            CONSTRAINT visits_site_fkey FOREIGN KEY (tenant_id, site_id)
                REFERENCES sites (tenant_id, id),
            CONSTRAINT visits_gate_fkey FOREIGN KEY (tenant_id, gate_id)
                REFERENCES gates (tenant_id, id),
            CONSTRAINT visits_shift_fkey FOREIGN KEY (tenant_id, shift_id)
                REFERENCES shifts (tenant_id, id),
            CONSTRAINT visits_host_fkey FOREIGN KEY (tenant_id, host_id)
                REFERENCES hosts (tenant_id, id),
            CONSTRAINT visits_check_out_by_fkey FOREIGN KEY (tenant_id, check_out_by)
                REFERENCES users (tenant_id, id)
        )
        """
    )
    op.execute("CREATE INDEX visits_check_in_at_idx ON visits (tenant_id, check_in_at DESC)")
    op.execute(
        "CREATE INDEX visits_on_site_idx ON visits (tenant_id, site_id) WHERE status = 'checked_in'"
    )
    op.execute(
        f"""
        CREATE TABLE idempotency_keys ({COMMON}
            user_id uuid NOT NULL,
            key text NOT NULL,
            request_hash bytea NOT NULL,
            response jsonb NOT NULL,
            expires_at timestamptz NOT NULL,
            CONSTRAINT idempotency_keys_request_hash_check
                CHECK (octet_length(request_hash) = 32),
            CONSTRAINT idempotency_keys_user_key UNIQUE (tenant_id, user_id, key),
            CONSTRAINT idempotency_keys_user_fkey FOREIGN KEY (tenant_id, user_id)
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


def downgrade() -> None:
    """Loses all visit data and settings.

    Fails, changing nothing, if a user has a mobile that is not Indian: 0002 cannot hold it.
    """
    for table in ("idempotency_keys", "visits", "photo_uploads", "visitors", "hosts"):
        op.execute(f"DROP TABLE {table}")

    # Row-level security is forced on the owner too, so a plain DELETE would match no rows.
    op.execute("ALTER TABLE otp_challenges NO FORCE ROW LEVEL SECURITY")
    op.execute("DELETE FROM otp_challenges WHERE purpose <> 'guard_login'")
    op.execute("ALTER TABLE otp_challenges FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        ALTER TABLE otp_challenges
            DROP CONSTRAINT otp_challenges_override_check,
            DROP CONSTRAINT otp_challenges_override_reason_check,
            DROP CONSTRAINT otp_challenges_purpose_check,
            ADD CONSTRAINT otp_challenges_purpose_check CHECK (purpose IN ('guard_login')),
            DROP COLUMN override_note,
            DROP COLUMN override_reason,
            DROP COLUMN overridden_at,
            DROP COLUMN used_at
        """
    )
    op.execute("ALTER TABLE users DROP CONSTRAINT users_mobile_check")
    op.execute(f"ALTER TABLE users ADD CONSTRAINT users_mobile_check CHECK (mobile ~ '{INDIAN}')")
    op.execute("ALTER TABLE tenants DROP CONSTRAINT tenants_settings_check")
    op.execute("ALTER TABLE tenants DROP COLUMN settings")
