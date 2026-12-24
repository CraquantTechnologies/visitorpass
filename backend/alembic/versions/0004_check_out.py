"""Check-out, force-out, and one open visit per visitor and site.

See docs/decisions/0011-check-out-and-already-inside.md.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import context, op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = "visitorpass_app"
OVERRIDE_REASONS = "('sms_not_received', 'phone_off_or_no_signal', 'other')"
FORCE_OUT_REASONS = "('left_unseen', 'otp_not_possible', 'duplicate_entry', 'other')"

# All the app role may change on a visit. The snapshot of who came in stays as it was.
UPDATABLE = (
    "status, otp_status_out, otp_out_verified_at, otp_out_override_reason, otp_out_override_note, "
    "photo_out_path, check_out_at, check_out_by, check_out_gate_id, check_out_shift_id, "
    "check_out_method, force_out_reason, force_out_note"
)


def _stop_on_duplicates() -> None:
    """Refuse to run, changing nothing, while a visitor has two open visits at one site."""
    if context.is_offline_mode():
        return  # Only printing SQL. The index below refuses duplicates as well.
    # Row-level security is forced on the owner too, so a plain count would always be 0. The
    # ALTER also locks the table, so no visit is added between the count and the index.
    op.execute("ALTER TABLE visits NO FORCE ROW LEVEL SECURITY")
    people, visits = (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT count(*), coalesce(sum(n), 0) FROM ("
                "  SELECT count(*) AS n FROM visits WHERE status = 'checked_in'"
                "  GROUP BY tenant_id, site_id, visitor_id HAVING count(*) > 1"
                ") AS duplicates"
            )
        )
        .one()
    )
    op.execute("ALTER TABLE visits FORCE ROW LEVEL SECURITY")
    if people:
        raise RuntimeError(
            f"0004 stopped: {people} visitors have more than one open visit at the same site "
            f"({visits} open visits, {visits - people} to close). Nothing was changed. "
            "See docs/decisions/0011-check-out-and-already-inside.md."
        )


def upgrade() -> None:
    _stop_on_duplicates()
    op.execute(
        f"""
        ALTER TABLE visits
            ADD COLUMN check_out_gate_id uuid,
            ADD COLUMN check_out_shift_id uuid,
            ADD COLUMN otp_out_verified_at timestamptz,
            ADD COLUMN otp_out_override_reason text,
            ADD COLUMN otp_out_override_note text,
            ADD COLUMN photo_out_path text,
            ADD COLUMN force_out_note text,
            ADD CONSTRAINT visits_check_out_gate_fkey FOREIGN KEY (tenant_id, check_out_gate_id)
                REFERENCES gates (tenant_id, id),
            ADD CONSTRAINT visits_check_out_shift_fkey FOREIGN KEY (tenant_id, check_out_shift_id)
                REFERENCES shifts (tenant_id, id),
            ADD CONSTRAINT visits_photo_out_path_key UNIQUE (tenant_id, photo_out_path),
            ADD CONSTRAINT visits_check_out_check CHECK (
                (status = 'checked_out') = (check_out_at IS NOT NULL)
                AND (status = 'checked_out') = (check_out_method IS NOT NULL)
            ),
            ADD CONSTRAINT visits_force_out_reason_check
                CHECK (force_out_reason IN {FORCE_OUT_REASONS}),
            ADD CONSTRAINT visits_force_out_check CHECK (
                (check_out_method IS NOT DISTINCT FROM 'force_out')
                    = (force_out_reason IS NOT NULL)
                AND (force_out_reason IS DISTINCT FROM 'other' OR force_out_note IS NOT NULL)
            ),
            ADD CONSTRAINT visits_override_out_reason_check
                CHECK (otp_out_override_reason IN {OVERRIDE_REASONS}),
            ADD CONSTRAINT visits_override_out_check CHECK (
                otp_status_out IS DISTINCT FROM 'overridden'
                OR (otp_out_override_reason IS NOT NULL AND otp_out_override_note IS NOT NULL
                    AND photo_out_path IS NOT NULL)
            )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX visits_open_visitor_key ON visits (tenant_id, site_id, visitor_id) "
        "WHERE status = 'checked_in'"
    )
    op.execute(f"GRANT UPDATE ({UPDATABLE}) ON visits TO {APP_ROLE}")
    op.execute(
        """
        ALTER TABLE otp_challenges
            DROP CONSTRAINT otp_challenges_purpose_check,
            ADD CONSTRAINT otp_challenges_purpose_check
                CHECK (purpose IN ('guard_login', 'visitor_check_in', 'visitor_check_out'))
        """
    )


def downgrade() -> None:
    """Loses the check-out OTPs and the exit details that 0003 has no columns for."""
    op.execute("ALTER TABLE otp_challenges NO FORCE ROW LEVEL SECURITY")
    op.execute("DELETE FROM otp_challenges WHERE purpose = 'visitor_check_out'")
    op.execute("ALTER TABLE otp_challenges FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        ALTER TABLE otp_challenges
            DROP CONSTRAINT otp_challenges_purpose_check,
            ADD CONSTRAINT otp_challenges_purpose_check
                CHECK (purpose IN ('guard_login', 'visitor_check_in'))
        """
    )
    op.execute(f"REVOKE UPDATE ({UPDATABLE}) ON visits FROM {APP_ROLE}")
    op.execute("DROP INDEX visits_open_visitor_key")
    # Dropping a column also drops the constraints that name it.
    op.execute(
        """
        ALTER TABLE visits
            DROP CONSTRAINT visits_check_out_check,
            DROP CONSTRAINT visits_force_out_reason_check,
            DROP COLUMN force_out_note,
            DROP COLUMN photo_out_path,
            DROP COLUMN otp_out_override_note,
            DROP COLUMN otp_out_override_reason,
            DROP COLUMN otp_out_verified_at,
            DROP COLUMN check_out_shift_id,
            DROP COLUMN check_out_gate_id
        """
    )
