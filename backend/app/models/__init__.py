"""Import every model module here so Alembic can see its tables."""

from app.models.audit import AuditEvent
from app.models.auth import (
    AuthSession,
    BackupCode,
    Gate,
    GuardDevice,
    OtpChallenge,
    Shift,
    User,
)
from app.models.base import Base
from app.models.tenancy import Site, Tenant

__all__ = [
    "AuditEvent",
    "AuthSession",
    "BackupCode",
    "Base",
    "Gate",
    "GuardDevice",
    "OtpChallenge",
    "Shift",
    "Site",
    "Tenant",
    "User",
]
