"""Tenants and sites. The tables, policies and grants are created by the Alembic migration."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Tenant(Base):
    __tablename__ = "tenants"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'suspended')", name="tenants_status_check"),
        CheckConstraint("code ~ '^[a-z0-9-]{3,20}$'", name="tenants_code_check"),
        CheckConstraint("jsonb_typeof(settings) = 'object'", name="tenants_settings_check"),
        UniqueConstraint("code", name="tenants_code_key"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    name: Mapped[str] = mapped_column(Text)
    # Only what differs from the defaults. Read it through app.services.tenant_settings.
    settings: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    # What a guard types to sign in; app.db.resolve_tenant_code turns it into the id.
    code: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default=text("'active'"))
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()")
    )


class Site(Base):
    __tablename__ = "sites"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'inactive')", name="sites_status_check"),
        # Target of tenant-scoped foreign keys such as audit_events (tenant_id, site_id).
        UniqueConstraint("tenant_id", "id", name="sites_tenant_id_id_key"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"))
    name: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default=text("'active'"))
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()")
    )
