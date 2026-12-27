"""Import every model module here so Alembic can see its tables."""

from app.models.approvals import ApprovalLink, VisitApproval
from app.models.audit import AuditEvent
from app.models.auth import (
    AdminCredential,
    AdminRecoveryCode,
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
from app.models.visits import Host, IdempotencyKey, PhotoUpload, Visit, Visitor

__all__ = [
    "AdminCredential",
    "AdminRecoveryCode",
    "ApprovalLink",
    "AuditEvent",
    "AuthSession",
    "BackupCode",
    "Base",
    "Gate",
    "GuardDevice",
    "Host",
    "IdempotencyKey",
    "OtpChallenge",
    "PhotoUpload",
    "Shift",
    "Site",
    "Tenant",
    "User",
    "Visit",
    "VisitApproval",
    "Visitor",
]
