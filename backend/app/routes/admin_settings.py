"""The admin's settings of the client. The rules live in app.services.tenant_settings."""

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from app.errors import unwrap
from app.routes.deps import Admin, EngineDep, no_store
from app.services import tenant_settings
from app.services.guards import Actor
from app.settings import get_settings

router = APIRouter(
    prefix="/admin/settings", tags=["admin settings"], dependencies=[Depends(no_store)]
)


class SettingsOut(BaseModel):
    settings: dict[str, tenant_settings.SettingInfo]
    # Set by the operator for every client, so the screen only shows it.
    display_utc_offset_minutes: int


class SettingChangeIn(BaseModel):
    """Any JSON value: the service checks them and says what is wrong."""

    model_config = ConfigDict(extra="forbid")

    value: Any = Field(...)
    # What the admin saw. Another value in the database means that somebody else changed it.
    expected_value: Any = Field(...)


class ChangedOut(BaseModel):
    changed: list[str]


@router.get("")
def view_settings(claims: Admin, engine: EngineDep) -> SettingsOut:
    return SettingsOut(
        settings=tenant_settings.describe_settings(engine, claims.tenant_id),
        display_utc_offset_minutes=get_settings().display_utc_offset_minutes,
    )


@router.patch("")
def change_settings(
    body: dict[str, SettingChangeIn], claims: Admin, engine: EngineDep
) -> ChangedOut:
    """All of them or none. Only settings that really change are written and audited."""
    changed = unwrap(
        tenant_settings.change_settings(
            engine,
            claims.tenant_id,
            {name: change.value for name, change in body.items()},
            expected={name: change.expected_value for name, change in body.items()},
            actor=Actor("admin", claims.user_id),
        )
    )
    return ChangedOut(changed=[change.name for change in changed])
