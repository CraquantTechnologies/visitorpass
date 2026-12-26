"""Host approval tables. Policies and grants are in the Alembic migration 0005."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, Index, LargeBinary, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.auth import _TS, _UUID, _tenant_fk, _TenantRow
from app.models.base import Base


class VisitApproval(_TenantRow, Base):
    """What the host was asked about a visit, and the answer. It never blocks the visit."""

    __tablename__ = "visit_approvals"
    __table_args__ = (
        CheckConstraint(
            "state IN ('pending', 'approved', 'approved_from', 'rejected', 'expired')",
            name="visit_approvals_state_check",
        ),
        CheckConstraint(
            "(state = 'approved_from') = (approve_from IS NOT NULL)",
            name="visit_approvals_approve_from_check",
        ),
        CheckConstraint("note IS NULL OR state = 'rejected'", name="visit_approvals_note_check"),
        CheckConstraint(
            "(state IN ('approved', 'approved_from', 'rejected')) = (decided_at IS NOT NULL)",
            name="visit_approvals_decided_check",
        ),
        UniqueConstraint("tenant_id", "id", name="visit_approvals_tenant_id_id_key"),
        UniqueConstraint("tenant_id", "visit_id", name="visit_approvals_visit_key"),
        _tenant_fk("visit_approvals_visit_fkey", "visit_id", "visits"),
        _tenant_fk("visit_approvals_host_fkey", "host_id", "hosts"),
        Index(
            "visit_approvals_pending_idx",
            "tenant_id",
            "expires_at",
            postgresql_where=text("state = 'pending'"),
        ),
    )

    visit_id: Mapped[uuid.UUID] = mapped_column(_UUID)
    host_id: Mapped[uuid.UUID] = mapped_column(_UUID)
    state: Mapped[str] = mapped_column(Text)
    approve_from: Mapped[datetime | None] = mapped_column(_TS)
    note: Mapped[str | None] = mapped_column(Text)
    decided_at: Mapped[datetime | None] = mapped_column(_TS)
    expires_at: Mapped[datetime] = mapped_column(_TS)


class ApprovalLink(_TenantRow, Base):
    """One link sent to a host. The token itself is never stored. Holds no personal data."""

    __tablename__ = "approval_links"
    __table_args__ = (
        CheckConstraint("octet_length(token_hash) = 32", name="approval_links_token_hash_check"),
        CheckConstraint(
            "sms_status IN ('queued', 'sent', 'failed')", name="approval_links_sms_status_check"
        ),
        UniqueConstraint("token_hash", name="approval_links_token_hash_key"),
        _tenant_fk("approval_links_approval_fkey", "approval_id", "visit_approvals"),
        _tenant_fk("approval_links_host_fkey", "host_id", "hosts"),
        _tenant_fk("approval_links_created_by_fkey", "created_by", "users"),
        # Only one link of a request can still be used.
        Index(
            "approval_links_live_key",
            "tenant_id",
            "approval_id",
            unique=True,
            postgresql_where=text("replaced_at IS NULL AND used_at IS NULL"),
        ),
        Index("approval_links_host_idx", "tenant_id", "host_id", "created_at"),
    )

    approval_id: Mapped[uuid.UUID] = mapped_column(_UUID)
    host_id: Mapped[uuid.UUID] = mapped_column(_UUID)
    created_by: Mapped[uuid.UUID] = mapped_column(_UUID)
    token_hash: Mapped[bytes] = mapped_column(LargeBinary)
    replaced_at: Mapped[datetime | None] = mapped_column(_TS)
    used_at: Mapped[datetime | None] = mapped_column(_TS)
    sms_status: Mapped[str] = mapped_column(Text, server_default=text("'queued'"))
    sms_provider: Mapped[str | None] = mapped_column(Text)
