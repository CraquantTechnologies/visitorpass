"""Append-only audit trail. Write only through app.services.audit.append_event."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    LargeBinary,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

CODE_PATTERN = "^[a-z][a-z0-9_.]{0,63}$"


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (
        UniqueConstraint("tenant_id", "seq", name="audit_events_tenant_id_seq_key"),
        # Foreign key checks bypass row-level security, so the site must be the same tenant's.
        ForeignKeyConstraint(
            ["tenant_id", "site_id"],
            ["sites.tenant_id", "sites.id"],
            name="audit_events_site_fkey",
        ),
        Index("audit_events_occurred_at_idx", "tenant_id", "occurred_at", "seq"),
        Index("audit_events_entity_idx", "tenant_id", "entity_type", "entity_id", "seq"),
        CheckConstraint("seq >= 1", name="audit_events_seq_check"),
        CheckConstraint(
            "actor_type IN ('guard', 'admin', 'host_link', 'system')",
            name="audit_events_actor_type_check",
        ),
        CheckConstraint(f"action ~ '{CODE_PATTERN}'", name="audit_events_action_check"),
        CheckConstraint(f"entity_type ~ '{CODE_PATTERN}'", name="audit_events_entity_type_check"),
        CheckConstraint("jsonb_typeof(payload) = 'object'", name="audit_events_payload_check"),
        CheckConstraint("octet_length(prev_hash) = 32", name="audit_events_prev_hash_check"),
        CheckConstraint("octet_length(hash) = 32", name="audit_events_hash_check"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"))
    seq: Mapped[int] = mapped_column(BigInteger)
    occurred_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True))
    actor_type: Mapped[str] = mapped_column(Text)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    action: Mapped[str] = mapped_column(Text)
    entity_type: Mapped[str] = mapped_column(Text)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    site_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    prev_hash: Mapped[bytes] = mapped_column(LargeBinary)
    hash: Mapped[bytes] = mapped_column(LargeBinary)
