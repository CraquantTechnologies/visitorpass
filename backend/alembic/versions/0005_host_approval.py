"""Host approval: a host's site, approval requests and their single-use links.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-26
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# An unset or empty app.tenant_id gives NULL, which matches no rows.
CURRENT_TENANT = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"
APP_ROLE = "visitorpass_app"
OWNER_ROLE = "visitorpass_owner"

# As in 0002: every reference below is composite and starts with tenant_id, because foreign
# key checks bypass row-level security.
COMMON = """
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants (id),
            created_at timestamptz NOT NULL DEFAULT now(),
"""

# Table name to the app role's grants. Nobody gets DELETE.
GRANTS: dict[str, tuple[str, ...]] = {
    "visit_approvals": (
        "SELECT",
        "INSERT",
        "UPDATE (state, approve_from, note, decided_at, expires_at)",
    ),
    "approval_links": (
        "SELECT",
        "INSERT",
        "UPDATE (replaced_at, used_at, sms_status, sms_provider)",
    ),
}


def upgrade() -> None:
    # Empty means the host is at every site of the client.
    op.execute(
        """
        ALTER TABLE hosts
            ADD COLUMN site_id uuid,
            ADD CONSTRAINT hosts_site_fkey FOREIGN KEY (tenant_id, site_id)
                REFERENCES sites (tenant_id, id)
        """
    )
    op.execute(
        f"""
        CREATE TABLE visit_approvals ({COMMON}
            visit_id uuid NOT NULL,
            host_id uuid NOT NULL,
            state text NOT NULL,
            approve_from timestamptz,
            note text,
            decided_at timestamptz,
            expires_at timestamptz NOT NULL,
            CONSTRAINT visit_approvals_state_check CHECK (
                state IN ('pending', 'approved', 'approved_from', 'rejected', 'expired')
            ),
            CONSTRAINT visit_approvals_approve_from_check
                CHECK ((state = 'approved_from') = (approve_from IS NOT NULL)),
            CONSTRAINT visit_approvals_note_check CHECK (note IS NULL OR state = 'rejected'),
            CONSTRAINT visit_approvals_decided_check CHECK (
                (state IN ('approved', 'approved_from', 'rejected')) = (decided_at IS NOT NULL)
            ),
            CONSTRAINT visit_approvals_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT visit_approvals_visit_key UNIQUE (tenant_id, visit_id),
            CONSTRAINT visit_approvals_visit_fkey FOREIGN KEY (tenant_id, visit_id)
                REFERENCES visits (tenant_id, id),
            CONSTRAINT visit_approvals_host_fkey FOREIGN KEY (tenant_id, host_id)
                REFERENCES hosts (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE INDEX visit_approvals_pending_idx ON visit_approvals (tenant_id, expires_at) "
        "WHERE state = 'pending'"
    )
    # One row per send. It holds no personal data: see the owner's policy below.
    op.execute(
        f"""
        CREATE TABLE approval_links ({COMMON}
            approval_id uuid NOT NULL,
            host_id uuid NOT NULL,
            created_by uuid NOT NULL,
            token_hash bytea NOT NULL,
            replaced_at timestamptz,
            used_at timestamptz,
            sms_status text NOT NULL DEFAULT 'queued',
            sms_provider text,
            CONSTRAINT approval_links_token_hash_check CHECK (octet_length(token_hash) = 32),
            CONSTRAINT approval_links_sms_status_check
                CHECK (sms_status IN ('queued', 'sent', 'failed')),
            CONSTRAINT approval_links_token_hash_key UNIQUE (token_hash),
            CONSTRAINT approval_links_approval_fkey FOREIGN KEY (tenant_id, approval_id)
                REFERENCES visit_approvals (tenant_id, id),
            CONSTRAINT approval_links_host_fkey FOREIGN KEY (tenant_id, host_id)
                REFERENCES hosts (tenant_id, id),
            CONSTRAINT approval_links_created_by_fkey FOREIGN KEY (tenant_id, created_by)
                REFERENCES users (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX approval_links_live_key ON approval_links (tenant_id, approval_id) "
        "WHERE replaced_at IS NULL AND used_at IS NULL"
    )
    op.execute(
        "CREATE INDEX approval_links_host_idx ON approval_links (tenant_id, host_id, created_at)"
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

    # A host has no login, so the link alone must lead to its tenant. As with
    # tenant_id_for_code in 0002, the function runs as the owner, on whom row-level security is
    # forced too, so the owner needs a policy. It is for the owner only: the app role still sees
    # its own tenant's links and nothing else.
    op.execute(
        f"""
        CREATE POLICY approval_links_owner_lookup ON approval_links
            FOR SELECT TO {OWNER_ROLE}
            USING (true)
        """
    )
    op.execute(
        """
        CREATE FUNCTION tenant_id_for_link(p_token_hash bytea) RETURNS uuid
        LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp
        AS $$
            SELECT t.id FROM public.approval_links l JOIN public.tenants t ON t.id = l.tenant_id
            WHERE l.token_hash = p_token_hash AND t.status = 'active'
        $$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION tenant_id_for_link(bytea) FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION tenant_id_for_link(bytea) TO {APP_ROLE}")


def downgrade() -> None:
    """Loses every approval request and decision, and which site a host belongs to."""
    op.execute("DROP FUNCTION tenant_id_for_link(bytea)")
    op.execute("DROP TABLE approval_links")
    op.execute("DROP TABLE visit_approvals")
    op.execute("ALTER TABLE hosts DROP COLUMN site_id")
