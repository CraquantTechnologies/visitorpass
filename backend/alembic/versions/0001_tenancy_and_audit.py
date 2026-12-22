"""Tenants, sites and the audit chain, with row-level security and app-role grants.

See docs/decisions/0006-tenant-context-and-audit-chain.md.

Revision ID: 0001
Revises:
Create Date: 2026-12-22
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# An unset or empty app.tenant_id gives NULL, which matches no rows.
CURRENT_TENANT = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"
CODE_PATTERN = "^[a-z][a-z0-9_.]{0,63}$"
APP_ROLE = "visitorpass_app"


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE tenants (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            name text NOT NULL,
            status text NOT NULL DEFAULT 'active',
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT tenants_status_check CHECK (status IN ('active', 'suspended'))
        )
        """
    )
    op.execute(
        """
        CREATE TABLE sites (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants (id),
            name text NOT NULL,
            status text NOT NULL DEFAULT 'active',
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT sites_status_check CHECK (status IN ('active', 'inactive')),
            CONSTRAINT sites_tenant_id_id_key UNIQUE (tenant_id, id)
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE audit_events (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants (id),
            seq bigint NOT NULL,
            occurred_at timestamptz NOT NULL,
            actor_type text NOT NULL,
            actor_id uuid,
            action text NOT NULL,
            entity_type text NOT NULL,
            entity_id uuid,
            site_id uuid,
            payload jsonb NOT NULL DEFAULT '{{}}'::jsonb,
            prev_hash bytea NOT NULL,
            hash bytea NOT NULL,
            CONSTRAINT audit_events_tenant_id_seq_key UNIQUE (tenant_id, seq),
            -- Foreign key checks bypass row-level security, so the site must be the same tenant's.
            CONSTRAINT audit_events_site_fkey FOREIGN KEY (tenant_id, site_id)
                REFERENCES sites (tenant_id, id),
            CONSTRAINT audit_events_seq_check CHECK (seq >= 1),
            CONSTRAINT audit_events_actor_type_check
                CHECK (actor_type IN ('guard', 'admin', 'host_link', 'system')),
            CONSTRAINT audit_events_action_check CHECK (action ~ '{CODE_PATTERN}'),
            CONSTRAINT audit_events_entity_type_check CHECK (entity_type ~ '{CODE_PATTERN}'),
            CONSTRAINT audit_events_payload_check CHECK (jsonb_typeof(payload) = 'object'),
            CONSTRAINT audit_events_prev_hash_check CHECK (octet_length(prev_hash) = 32),
            CONSTRAINT audit_events_hash_check CHECK (octet_length(hash) = 32)
        )
        """
    )

    # Row-level security, forced so it applies to the table owner too.
    for table, column in (("tenants", "id"), ("sites", "tenant_id"), ("audit_events", "tenant_id")):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY {table}_tenant_isolation ON {table}
                FOR ALL
                USING ({column} = {CURRENT_TENANT})
                WITH CHECK ({column} = {CURRENT_TENANT})
            """
        )

    # The audit trail is append-only for every role, the owner included. The retention
    # purge (security slice) will need a controlled change to this trigger.
    op.execute(
        """
        CREATE FUNCTION audit_events_block_change() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'audit_events is append-only: % is not allowed', TG_OP
                USING ERRCODE = 'insufficient_privilege';
        END
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER audit_events_no_update_delete
            BEFORE UPDATE OR DELETE ON audit_events
            FOR EACH ROW EXECUTE FUNCTION audit_events_block_change()
        """
    )
    op.execute(
        """
        CREATE TRIGGER audit_events_no_truncate
            BEFORE TRUNCATE ON audit_events
            FOR EACH STATEMENT EXECUTE FUNCTION audit_events_block_change()
        """
    )

    # The app role gets only what it needs. Tenants are created by the owner role.
    op.execute(f"GRANT SELECT ON tenants TO {APP_ROLE}")
    op.execute(f"GRANT SELECT, INSERT ON sites TO {APP_ROLE}")
    op.execute(f"GRANT UPDATE (name, status) ON sites TO {APP_ROLE}")
    op.execute(f"GRANT SELECT, INSERT ON audit_events TO {APP_ROLE}")


def downgrade() -> None:
    op.execute("DROP TABLE audit_events")
    op.execute("DROP FUNCTION audit_events_block_change()")
    op.execute("DROP TABLE sites")
    op.execute("DROP TABLE tenants")
