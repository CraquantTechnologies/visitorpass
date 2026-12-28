"""Visitor entry tables. Policies and grants are in the Alembic migrations 0003 and 0004."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, Index, LargeBinary, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.auth import _TS, _UUID, E164, _tenant_fk, _TenantRow
from app.models.base import Base

OVERRIDE_REASONS = "('sms_not_received', 'phone_off_or_no_signal', 'other')"
_FORCE_OUT_REASONS = "('left_unseen', 'otp_not_possible', 'duplicate_entry', 'other')"
_OTP_STATUSES = "('verified', 'overridden', 'failed', 'not_required')"


class Host(_TenantRow, Base):
    __tablename__ = "hosts"
    __table_args__ = (
        CheckConstraint(f"mobile ~ '{E164}'", name="hosts_mobile_check"),
        UniqueConstraint("tenant_id", "id", name="hosts_tenant_id_id_key"),
        _tenant_fk("hosts_site_fkey", "site_id", "sites"),
    )

    name: Mapped[str] = mapped_column(Text)
    mobile: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(Text)
    department: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(server_default=text("true"))
    # Empty means every site of the client.
    site_id: Mapped[uuid.UUID | None] = mapped_column(_UUID)


class Visitor(_TenantRow, Base):
    """A profile. Several people can share a mobile, so (tenant_id, mobile) is not unique."""

    __tablename__ = "visitors"
    __table_args__ = (
        CheckConstraint(f"mobile ~ '{E164}'", name="visitors_mobile_check"),
        UniqueConstraint("tenant_id", "id", name="visitors_tenant_id_id_key"),
        Index("visitors_mobile_idx", "tenant_id", "mobile"),
    )

    mobile: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    company: Mapped[str | None] = mapped_column(Text)
    last_visit_at: Mapped[datetime | None] = mapped_column(_TS)


class PhotoUpload(_TenantRow, Base):
    """The id is the token POST /visits takes. It works once, for the guard who uploaded."""

    __tablename__ = "photo_uploads"
    __table_args__ = (
        CheckConstraint("size_bytes > 0", name="photo_uploads_size_check"),
        UniqueConstraint("tenant_id", "storage_path", name="photo_uploads_storage_path_key"),
        _tenant_fk("photo_uploads_user_fkey", "user_id", "users"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(_UUID)
    storage_path: Mapped[str] = mapped_column(Text)
    content_type: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int]
    expires_at: Mapped[datetime] = mapped_column(_TS)
    used_at: Mapped[datetime | None] = mapped_column(_TS)


class Visit(_TenantRow, Base):
    """One row per entry. visitor_name and visitor_company are this visit's own snapshot."""

    __tablename__ = "visits"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending_approval', 'approved', 'checked_in', 'checked_out', "
            "'rejected', 'cancelled', 'expired')",
            name="visits_status_check",
        ),
        CheckConstraint(
            "approval_method IN ('none', 'guard_phone', 'guard_in_person', 'guard_other', "
            "'host_link')",
            name="visits_approval_method_check",
        ),
        CheckConstraint(f"otp_status_in IN {_OTP_STATUSES}", name="visits_otp_status_in_check"),
        CheckConstraint(f"otp_status_out IN {_OTP_STATUSES}", name="visits_otp_status_out_check"),
        CheckConstraint(
            f"otp_override_reason IN {OVERRIDE_REASONS}", name="visits_override_reason_check"
        ),
        CheckConstraint(
            "otp_status_in <> 'overridden' "
            "OR (otp_override_reason IS NOT NULL AND otp_override_note IS NOT NULL)",
            name="visits_override_check",
        ),
        CheckConstraint("(id_type IS NULL) = (id_last4 IS NULL)", name="visits_id_check"),
        CheckConstraint("id_last4 ~ '^[A-Z0-9]{4}$'", name="visits_id_last4_check"),
        CheckConstraint(
            "status NOT IN ('checked_in', 'checked_out') OR check_in_at IS NOT NULL",
            name="visits_check_in_check",
        ),
        CheckConstraint(
            "check_out_method IN ('mobile_lookup', 'force_out')",
            name="visits_check_out_method_check",
        ),
        CheckConstraint(
            "(status = 'checked_out') = (check_out_at IS NOT NULL) "
            "AND (status = 'checked_out') = (check_out_method IS NOT NULL)",
            name="visits_check_out_check",
        ),
        CheckConstraint(
            f"force_out_reason IN {_FORCE_OUT_REASONS}", name="visits_force_out_reason_check"
        ),
        CheckConstraint(
            "(check_out_method IS NOT DISTINCT FROM 'force_out') = (force_out_reason IS NOT NULL) "
            "AND (force_out_reason IS DISTINCT FROM 'other' OR force_out_note IS NOT NULL)",
            name="visits_force_out_check",
        ),
        CheckConstraint(
            f"otp_out_override_reason IN {OVERRIDE_REASONS}",
            name="visits_override_out_reason_check",
        ),
        CheckConstraint(
            "otp_status_out IS DISTINCT FROM 'overridden' "
            "OR (otp_out_override_reason IS NOT NULL AND otp_out_override_note IS NOT NULL "
            "AND photo_out_path IS NOT NULL)",
            name="visits_override_out_check",
        ),
        UniqueConstraint("tenant_id", "id", name="visits_tenant_id_id_key"),
        UniqueConstraint("tenant_id", "photo_path", name="visits_photo_path_key"),
        UniqueConstraint("tenant_id", "photo_out_path", name="visits_photo_out_path_key"),
        _tenant_fk("visits_visitor_fkey", "visitor_id", "visitors"),
        _tenant_fk("visits_site_fkey", "site_id", "sites"),
        _tenant_fk("visits_gate_fkey", "gate_id", "gates"),
        _tenant_fk("visits_shift_fkey", "shift_id", "shifts"),
        _tenant_fk("visits_host_fkey", "host_id", "hosts"),
        _tenant_fk("visits_check_out_by_fkey", "check_out_by", "users"),
        _tenant_fk("visits_check_out_gate_fkey", "check_out_gate_id", "gates"),
        _tenant_fk("visits_check_out_shift_fkey", "check_out_shift_id", "shifts"),
        Index("visits_check_in_at_idx", "tenant_id", text("check_in_at DESC")),
        Index(
            "visits_site_check_in_idx",
            "tenant_id",
            "site_id",
            text("check_in_at DESC"),
            text("id DESC"),
        ),
        Index("visits_visitor_idx", "tenant_id", "visitor_id", text("check_in_at DESC")),
        Index(
            "visits_check_out_at_idx",
            "tenant_id",
            "check_out_at",
            postgresql_where=text("status = 'checked_out'"),
        ),
        Index(
            "visits_on_site_idx",
            "tenant_id",
            "site_id",
            postgresql_where=text("status = 'checked_in'"),
        ),
        # A visitor can be inside a site only once (decision 0011).
        Index(
            "visits_open_visitor_key",
            "tenant_id",
            "site_id",
            "visitor_id",
            unique=True,
            postgresql_where=text("status = 'checked_in'"),
        ),
    )

    visitor_id: Mapped[uuid.UUID] = mapped_column(_UUID)
    visitor_name: Mapped[str] = mapped_column(Text)
    visitor_company: Mapped[str | None] = mapped_column(Text)
    site_id: Mapped[uuid.UUID] = mapped_column(_UUID)
    gate_id: Mapped[uuid.UUID] = mapped_column(_UUID)
    shift_id: Mapped[uuid.UUID] = mapped_column(_UUID)
    # Plain text: the list of types is checked by the app, not by the database.
    visitor_type: Mapped[str] = mapped_column(Text)
    purpose: Mapped[str] = mapped_column(Text)
    host_id: Mapped[uuid.UUID | None] = mapped_column(_UUID)
    status: Mapped[str] = mapped_column(Text)
    approval_method: Mapped[str] = mapped_column(Text)
    otp_status_in: Mapped[str] = mapped_column(Text)
    otp_status_out: Mapped[str | None] = mapped_column(Text)
    otp_verified_at: Mapped[datetime | None] = mapped_column(_TS)
    otp_override_reason: Mapped[str | None] = mapped_column(Text)
    otp_override_note: Mapped[str | None] = mapped_column(Text)
    photo_path: Mapped[str] = mapped_column(Text)
    id_type: Mapped[str | None] = mapped_column(Text)
    id_last4: Mapped[str | None] = mapped_column(Text)
    consent_version: Mapped[str] = mapped_column(Text)
    consent_at: Mapped[datetime] = mapped_column(_TS)
    check_in_at: Mapped[datetime | None] = mapped_column(_TS)
    check_out_at: Mapped[datetime | None] = mapped_column(_TS)
    check_out_by: Mapped[uuid.UUID | None] = mapped_column(_UUID)
    check_out_method: Mapped[str | None] = mapped_column(Text)
    force_out_reason: Mapped[str | None] = mapped_column(Text)
    force_out_note: Mapped[str | None] = mapped_column(Text)
    # The exit. gate_id and shift_id stay those of the entry.
    check_out_gate_id: Mapped[uuid.UUID | None] = mapped_column(_UUID)
    check_out_shift_id: Mapped[uuid.UUID | None] = mapped_column(_UUID)
    otp_out_verified_at: Mapped[datetime | None] = mapped_column(_TS)
    otp_out_override_reason: Mapped[str | None] = mapped_column(Text)
    otp_out_override_note: Mapped[str | None] = mapped_column(Text)
    photo_out_path: Mapped[str | None] = mapped_column(Text)


class IdempotencyKey(_TenantRow, Base):
    """A finished gate action, so a retry gets the same answer. The response holds no names."""

    __tablename__ = "idempotency_keys"
    __table_args__ = (
        CheckConstraint(
            "octet_length(request_hash) = 32", name="idempotency_keys_request_hash_check"
        ),
        UniqueConstraint("tenant_id", "user_id", "key", name="idempotency_keys_user_key"),
        _tenant_fk("idempotency_keys_user_fkey", "user_id", "users"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(_UUID)
    key: Mapped[str] = mapped_column(Text)
    request_hash: Mapped[bytes] = mapped_column(LargeBinary)
    response: Mapped[dict[str, Any]] = mapped_column(JSONB)
    expires_at: Mapped[datetime] = mapped_column(_TS)
