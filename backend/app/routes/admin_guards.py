"""The admin's guards: list, look at, add, change, switch off and on.

The rules live in app.services.admin_guards. PIN resets and backup codes are in app.routes.admin.
"""

import re
import uuid
from typing import Annotated, Self

from fastapi import APIRouter, Depends
from pydantic import AfterValidator, BaseModel, Field, model_validator

from app.errors import ApiError, unwrap
from app.routes.deps import Admin, EngineDep, no_store
from app.routes.fields import Mobile
from app.routes.hosts import SearchIn
from app.services import admin_guards
from app.services.guards import Actor
from app.services.hosts import clean_name

router = APIRouter(prefix="/admin/users", tags=["admin guards"], dependencies=[Depends(no_store)])


def _user_code(value: str) -> str:
    """As sign-in takes it. The same rule as users_user_code_check."""
    code = value.strip().lower()
    if not re.fullmatch(r"[a-z0-9-]{2,20}", code):
        raise ValueError("2 to 20 of a-z, 0-9 and hyphen")
    return code


Name = Annotated[str, AfterValidator(clean_name)]
UserCode = Annotated[str, Field(max_length=64), AfterValidator(_user_code)]


class GuardSearchIn(SearchIn):
    site_id: uuid.UUID | None = None
    active: bool | None = None


class NewGuardIn(BaseModel):
    user_code: UserCode
    name: Name
    mobile: Mobile
    site_id: uuid.UUID
    # The admin has seen that another guard has this mobile.
    confirm_duplicate: bool = False


class NewGuardOut(BaseModel):
    """The PIN is shown once; only a hash is stored."""

    id: uuid.UUID
    temporary_pin: str


class GuardChangesIn(BaseModel):
    """Only the fields to change. None of them can be cleared."""

    name: Name | None = None
    mobile: Mobile | None = None
    site_id: uuid.UUID | None = None
    confirm_duplicate: bool = False
    # Only for another site: the admin has seen that no other guard of the old one is active.
    confirm_last_guard: bool = False

    @model_validator(mode="after")
    def _check_nulls(self) -> Self:
        for name in ("name", "mobile", "site_id"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} cannot be cleared")
        return self


class ChangedOut(BaseModel):
    changed: list[str]


class DisableIn(BaseModel):
    # The admin has seen that no other guard of this site is active.
    confirm_last_guard: bool = False


@router.post("/search")
def search_guards(body: GuardSearchIn, claims: Admin, engine: EngineDep) -> admin_guards.GuardPage:
    return admin_guards.search_guards(
        engine,
        claims.tenant_id,
        search=body.search.strip() if body.search else None,
        site_id=body.site_id,
        active=body.active,
        cursor=body.cursor,
        limit=body.limit,
    )


@router.get("/{user_id}")
def view_guard(user_id: uuid.UUID, claims: Admin, engine: EngineDep) -> admin_guards.GuardDetail:
    return unwrap(admin_guards.view_guard(engine, claims.tenant_id, user_id))


@router.post("", status_code=201)
def create_guard(body: NewGuardIn, claims: Admin, engine: EngineDep) -> NewGuardOut:
    guard = unwrap(
        admin_guards.create_guard(
            engine,
            claims.tenant_id,
            user_code=body.user_code,
            name=body.name,
            mobile=body.mobile.get_secret_value(),
            site_id=body.site_id,
            allow_duplicate=body.confirm_duplicate,
            actor=Actor("admin", claims.user_id),
        )
    )
    return NewGuardOut(id=guard.id, temporary_pin=guard.temporary_pin)


@router.patch("/{user_id}")
def update_guard(
    user_id: uuid.UUID, body: GuardChangesIn, claims: Admin, engine: EngineDep
) -> ChangedOut:
    changed = admin_guards.update_guard(
        engine,
        claims.tenant_id,
        user_id,
        admin_guards.GuardChanges(
            name=body.name,
            mobile=body.mobile.get_secret_value() if body.mobile else None,
            site_id=body.site_id,
        ),
        allow_duplicate=body.confirm_duplicate,
        confirm_last_guard=body.confirm_last_guard,
        actor=Actor("admin", claims.user_id),
    )
    return ChangedOut(changed=unwrap(changed))


@router.post("/{user_id}/disable", status_code=204)
def disable_guard(
    user_id: uuid.UUID, claims: Admin, engine: EngineDep, body: DisableIn | None = None
) -> None:
    refusal = admin_guards.disable_guard(
        engine,
        claims.tenant_id,
        user_id,
        confirm_last_guard=body is not None and body.confirm_last_guard,
        actor=Actor("admin", claims.user_id),
    )
    if refusal is not None:
        raise ApiError(refusal)


@router.post("/{user_id}/enable", status_code=204)
def enable_guard(user_id: uuid.UUID, claims: Admin, engine: EngineDep) -> None:
    refusal = admin_guards.enable_guard(
        engine, claims.tenant_id, user_id, actor=Actor("admin", claims.user_id)
    )
    if refusal is not None:
        raise ApiError(refusal)
