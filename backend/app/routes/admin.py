"""An admin's PIN resets, backup codes and guard devices.

The guards themselves are in app.routes.admin_guards, signing in is in app.routes.admin_auth.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from app.errors import ApiError, unwrap
from app.routes.deps import Admin, EngineDep, no_store
from app.security import AccessClaims
from app.services import devices, provisioning
from app.services.guards import Actor

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(no_store)])


class BackupCodeOut(BaseModel):
    """Shown once; only a hash is stored."""

    backup_code: str


class TemporaryPinOut(BaseModel):
    """Shown once; only a hash is stored."""

    temporary_pin: str


class DevicePage(BaseModel):
    items: list[devices.DeviceInfo]
    next_cursor: uuid.UUID | None


def _actor(claims: AccessClaims) -> Actor:
    return Actor("admin", claims.user_id)


@router.post("/users/{user_id}/backup-code")
def issue_backup_code(user_id: uuid.UUID, claims: Admin, engine: EngineDep) -> BackupCodeOut:
    result = provisioning.issue_backup_code(engine, claims.tenant_id, user_id, _actor(claims))
    return BackupCodeOut(backup_code=unwrap(result))


@router.post("/users/{user_id}/reset-pin")
def reset_pin(user_id: uuid.UUID, claims: Admin, engine: EngineDep) -> TemporaryPinOut:
    result = provisioning.reset_pin(engine, claims.tenant_id, user_id, _actor(claims))
    return TemporaryPinOut(temporary_pin=unwrap(result))


@router.get("/devices")
def list_devices(
    claims: Admin,
    engine: EngineDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    site_id: uuid.UUID | None = None,
    revoked: bool | None = None,
) -> DevicePage:
    items, next_cursor = devices.list_devices(
        engine,
        claims.tenant_id,
        limit=limit,
        cursor=cursor,
        user_id=user_id,
        site_id=site_id,
        revoked=revoked,
    )
    return DevicePage(items=items, next_cursor=next_cursor)


@router.post("/devices/{device_id}/revoke", status_code=204)
def revoke_device(device_id: uuid.UUID, claims: Admin, engine: EngineDep) -> None:
    refusal = devices.revoke_device(engine, claims.tenant_id, device_id, _actor(claims))
    if refusal is not None:
        raise ApiError(refusal)
