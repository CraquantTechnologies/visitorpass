"""Sign-in tables. Policies and grants are in the Alembic migrations 0002 and 0006.

Every foreign key is composite and starts with tenant_id, because foreign key checks bypass
row-level security.
"""

import uuid
from datetime import datetime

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
from sqlalchemy.dialects.postgresql import TIMESTAMP, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

_TS = TIMESTAMP(timezone=True)
_UUID = UUID(as_uuid=True)
# Any country. Which codes a client accepts is a setting, checked by app.mobile.
E164 = r"^\+[1-9][0-9]{7,14}$"


def _tenant_fk(name: str, column: str, target: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["tenant_id", column], [f"{target}.tenant_id", f"{target}.id"], name=name
    )


class _TenantRow:
    """The columns every tenant table starts with."""

    id: Mapped[uuid.UUID] = mapped_column(
        _UUID, primary_key=True, server_default=text("gen_random_uuid()")
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(_UUID, ForeignKey("tenants.id"))
    created_at: Mapped[datetime] = mapped_column(_TS, server_default=text("now()"))


class Gate(_TenantRow, Base):
    __tablename__ = "gates"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'inactive')", name="gates_status_check"),
        UniqueConstraint("tenant_id", "id", name="gates_tenant_id_id_key"),
        _tenant_fk("gates_site_fkey", "site_id", "sites"),
    )

    site_id: Mapped[uuid.UUID] = mapped_column(_UUID)
    name: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default=text("'active'"))


class User(_TenantRow, Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('guard', 'admin')", name="users_role_check"),
        CheckConstraint("status IN ('active', 'disabled')", name="users_status_check"),
        CheckConstraint("user_code ~ '^[a-z0-9-]{2,20}$'", name="users_user_code_check"),
        CheckConstraint(f"mobile ~ '{E164}'", name="users_mobile_check"),
        CheckConstraint("failed_attempts >= 0", name="users_failed_attempts_check"),
        CheckConstraint(
            "role <> 'guard' "
            "OR (site_id IS NOT NULL AND mobile IS NOT NULL AND pin_hash IS NOT NULL)",
            name="users_guard_fields_check",
        ),
        UniqueConstraint("tenant_id", "id", name="users_tenant_id_id_key"),
        UniqueConstraint("tenant_id", "user_code", name="users_tenant_id_user_code_key"),
        _tenant_fk("users_site_fkey", "site_id", "sites"),
    )

    site_id: Mapped[uuid.UUID | None] = mapped_column(_UUID)
    role: Mapped[str] = mapped_column(Text)
    user_code: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    mobile: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default=text("'active'"))
    pin_hash: Mapped[str | None] = mapped_column(Text)
    must_change_pin: Mapped[bool] = mapped_column(server_default=text("false"))
    failed_attempts: Mapped[int] = mapped_column(server_default=text("0"))
    locked_until: Mapped[datetime | None] = mapped_column(_TS)


class GuardDevice(_TenantRow, Base):
    """One row per guard and device. device_uid is the ID the app generated."""

    __tablename__ = "guard_devices"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="guard_devices_tenant_id_id_key"),
        UniqueConstraint(
            "tenant_id", "user_id", "device_uid", name="guard_devices_user_device_key"
        ),
        _tenant_fk("guard_devices_user_fkey", "user_id", "users"),
        _tenant_fk("guard_devices_revoked_by_fkey", "revoked_by", "users"),
        Index("guard_devices_device_uid_idx", "tenant_id", "device_uid"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(_UUID)
    device_uid: Mapped[uuid.UUID] = mapped_column(_UUID)
    last_seen_at: Mapped[datetime] = mapped_column(_TS)
    revoked_at: Mapped[datetime | None] = mapped_column(_TS)
    revoked_by: Mapped[uuid.UUID | None] = mapped_column(_UUID)


class Shift(_TenantRow, Base):
    __tablename__ = "shifts"
    __table_args__ = (
        CheckConstraint(
            "ended_how IN ('guard', 'logout', 'expired', 'admin')", name="shifts_ended_how_check"
        ),
        CheckConstraint("(ended_at IS NULL) = (ended_how IS NULL)", name="shifts_ended_check"),
        UniqueConstraint("tenant_id", "id", name="shifts_tenant_id_id_key"),
        _tenant_fk("shifts_user_fkey", "user_id", "users"),
        _tenant_fk("shifts_gate_fkey", "gate_id", "gates"),
        Index(
            "shifts_one_open_per_guard",
            "tenant_id",
            "user_id",
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(_UUID)
    gate_id: Mapped[uuid.UUID] = mapped_column(_UUID)
    started_at: Mapped[datetime] = mapped_column(_TS)
    ended_at: Mapped[datetime | None] = mapped_column(_TS)
    ended_how: Mapped[str | None] = mapped_column(Text)


class BackupCode(_TenantRow, Base):
    """Stands in for the OTP once. issued_by is empty when the command-line tool issued it."""

    __tablename__ = "backup_codes"
    __table_args__ = (
        CheckConstraint("octet_length(code_hash) = 32", name="backup_codes_code_hash_check"),
        _tenant_fk("backup_codes_user_fkey", "user_id", "users"),
        _tenant_fk("backup_codes_issued_by_fkey", "issued_by", "users"),
        Index(
            "backup_codes_one_live_per_user",
            "tenant_id",
            "user_id",
            unique=True,
            postgresql_where=text("used_at IS NULL AND revoked_at IS NULL"),
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(_UUID)
    code_hash: Mapped[bytes] = mapped_column(LargeBinary)
    issued_by: Mapped[uuid.UUID | None] = mapped_column(_UUID)
    expires_at: Mapped[datetime] = mapped_column(_TS)
    used_at: Mapped[datetime | None] = mapped_column(_TS)
    revoked_at: Mapped[datetime | None] = mapped_column(_TS)


class OtpChallenge(_TenantRow, Base):
    """One row per OTP sent, to a guard signing in or to a visitor at the gate.

    Only the newest one can be verified. For a visitor, user_id is the guard who asked for it,
    and used_at is when a visit used it up.
    """

    __tablename__ = "otp_challenges"
    __table_args__ = (
        CheckConstraint(
            "purpose IN ('guard_login', 'visitor_check_in', 'visitor_check_out')",
            name="otp_challenges_purpose_check",
        ),
        CheckConstraint(
            "override_reason IN ('sms_not_received', 'phone_off_or_no_signal', 'other')",
            name="otp_challenges_override_reason_check",
        ),
        CheckConstraint(
            "(overridden_at IS NULL) = (override_reason IS NULL) "
            "AND (overridden_at IS NULL) = (override_note IS NULL)",
            name="otp_challenges_override_check",
        ),
        CheckConstraint(
            "purpose <> 'guard_login' OR user_id IS NOT NULL", name="otp_challenges_user_check"
        ),
        CheckConstraint("octet_length(code_hmac) = 32", name="otp_challenges_code_hmac_check"),
        CheckConstraint("attempts >= 0", name="otp_challenges_attempts_check"),
        _tenant_fk("otp_challenges_user_fkey", "user_id", "users"),
        Index("otp_challenges_mobile_idx", "tenant_id", "mobile", "created_at"),
        Index("otp_challenges_device_idx", "tenant_id", "device_uid", "created_at"),
    )

    purpose: Mapped[str] = mapped_column(Text)
    user_id: Mapped[uuid.UUID | None] = mapped_column(_UUID)
    mobile: Mapped[str] = mapped_column(Text)
    device_uid: Mapped[uuid.UUID] = mapped_column(_UUID)
    code_hmac: Mapped[bytes] = mapped_column(LargeBinary)
    expires_at: Mapped[datetime] = mapped_column(_TS)
    attempts: Mapped[int] = mapped_column(server_default=text("0"))
    verified_at: Mapped[datetime | None] = mapped_column(_TS)
    used_at: Mapped[datetime | None] = mapped_column(_TS)
    overridden_at: Mapped[datetime | None] = mapped_column(_TS)
    override_reason: Mapped[str | None] = mapped_column(Text)
    override_note: Mapped[str | None] = mapped_column(Text)


class AuthSession(_TenantRow, Base):
    """One row per refresh token. All tokens from one sign-in share family_id.

    A guard's session has a device. An admin's has last_used_at instead.
    """

    __tablename__ = "sessions"
    __table_args__ = (
        CheckConstraint("octet_length(token_hash) = 32", name="sessions_token_hash_check"),
        CheckConstraint(
            "(rotated_at IS NULL) = (replaced_by IS NULL)", name="sessions_rotated_check"
        ),
        CheckConstraint(
            "(device_id IS NULL) = (last_used_at IS NOT NULL)", name="sessions_kind_check"
        ),
        UniqueConstraint("tenant_id", "id", name="sessions_tenant_id_id_key"),
        UniqueConstraint("tenant_id", "token_hash", name="sessions_token_hash_key"),
        _tenant_fk("sessions_user_fkey", "user_id", "users"),
        _tenant_fk("sessions_device_fkey", "device_id", "guard_devices"),
        _tenant_fk("sessions_replaced_by_fkey", "replaced_by", "sessions"),
        Index("sessions_family_idx", "tenant_id", "family_id"),
        Index("sessions_user_idx", "tenant_id", "user_id"),
    )

    family_id: Mapped[uuid.UUID] = mapped_column(_UUID)
    user_id: Mapped[uuid.UUID] = mapped_column(_UUID)
    device_id: Mapped[uuid.UUID | None] = mapped_column(_UUID)
    token_hash: Mapped[bytes] = mapped_column(LargeBinary)
    expires_at: Mapped[datetime] = mapped_column(_TS)
    rotated_at: Mapped[datetime | None] = mapped_column(_TS)
    replaced_by: Mapped[uuid.UUID | None] = mapped_column(_UUID)
    revoked_at: Mapped[datetime | None] = mapped_column(_TS)
    last_used_at: Mapped[datetime | None] = mapped_column(_TS)


class AdminCredential(_TenantRow, Base):
    """How an admin signs in. The authenticator's secret is computed, never stored."""

    __tablename__ = "admin_credentials"
    __table_args__ = (
        CheckConstraint(
            "must_change_password = (temporary_password_expires_at IS NOT NULL)",
            name="admin_credentials_temporary_check",
        ),
        CheckConstraint(
            "totp_enabled_at IS NULL OR totp_setup_id IS NOT NULL",
            name="admin_credentials_totp_check",
        ),
        CheckConstraint("code_failures >= 0", name="admin_credentials_code_failures_check"),
        UniqueConstraint("tenant_id", "user_id", name="admin_credentials_user_key"),
        _tenant_fk("admin_credentials_user_fkey", "user_id", "users"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(_UUID)
    password_hash: Mapped[str] = mapped_column(Text)
    must_change_password: Mapped[bool] = mapped_column(server_default=text("true"))
    password_set_at: Mapped[datetime] = mapped_column(_TS)
    temporary_password_expires_at: Mapped[datetime | None] = mapped_column(_TS)
    # The newest set-up. It counts only once totp_enabled_at is set.
    totp_setup_id: Mapped[uuid.UUID | None] = mapped_column(_UUID)
    totp_enabled_at: Mapped[datetime | None] = mapped_column(_TS)
    # The 30-second step of the last code used, so no code works twice.
    totp_last_step: Mapped[int | None] = mapped_column(BigInteger)
    # Wrong codes since the last completed sign-in. Wrong passwords count on the user.
    code_failures: Mapped[int] = mapped_column(server_default=text("0"))


class AdminRecoveryCode(_TenantRow, Base):
    """Stands in for the authenticator once."""

    __tablename__ = "admin_recovery_codes"
    __table_args__ = (
        CheckConstraint(
            "octet_length(code_hash) = 32", name="admin_recovery_codes_code_hash_check"
        ),
        UniqueConstraint("tenant_id", "user_id", "code_hash", name="admin_recovery_codes_code_key"),
        _tenant_fk("admin_recovery_codes_user_fkey", "user_id", "users"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(_UUID)
    code_hash: Mapped[bytes] = mapped_column(LargeBinary)
    used_at: Mapped[datetime | None] = mapped_column(_TS)
    revoked_at: Mapped[datetime | None] = mapped_column(_TS)
