"""The admin's hosts: list, look at, add and change. The rules live in app.services.hosts."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Self

from fastapi import APIRouter, Depends
from pydantic import AfterValidator, BaseModel, model_validator

from app.errors import ApiError
from app.mobile import CountryCodeError, MobileError
from app.routes.deps import Admin, EngineDep, no_store
from app.routes.fields import Mobile
from app.routes.hosts import SearchIn
from app.services import hosts
from app.services.approvals import HOST_NOT_FOUND
from app.services.guards import Actor
from app.services.tenant_settings import COUNTRY_CODE_NOT_ALLOWED, MOBILE_INVALID

router = APIRouter(prefix="/admin/hosts", tags=["admin hosts"], dependencies=[Depends(no_store)])

Name = Annotated[str, AfterValidator(hosts.clean_name)]
# An empty text means none.
Email = Annotated[str, AfterValidator(hosts.clean_email)]
Department = Annotated[str, AfterValidator(hosts.clean_department)]


class AdminSearchIn(SearchIn):
    # The hosts a visitor at this site can come to see: its own and those of every site.
    site_id: uuid.UUID | None = None
    active: bool | None = None


class NewHostIn(BaseModel):
    name: Name
    mobile: Mobile
    email: Email | None = None
    department: Department | None = None
    # Required, so that "every site" (null) is a choice and never something forgotten.
    site_id: uuid.UUID | None
    # The admin has seen that another host has this mobile.
    confirm_duplicate: bool = False


class NewHostOut(BaseModel):
    id: uuid.UUID


class HostChangesIn(BaseModel):
    """Only the fields to change. For email and department, null or an empty text clears them."""

    name: Name | None = None
    mobile: Mobile | None = None
    email: Email | None = None
    department: Department | None = None
    active: bool | None = None
    # null is every site.
    site_id: uuid.UUID | None = None
    confirm_duplicate: bool = False

    @model_validator(mode="after")
    def _check_nulls(self) -> Self:
        for name in ("name", "mobile", "active"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} cannot be cleared")
        return self

    def wanted(self) -> hosts.HostChanges:
        sent = self.model_fields_set
        return hosts.HostChanges(
            name=self.name,
            mobile=self.mobile.get_secret_value() if self.mobile else None,
            email=self.email or "" if "email" in sent else None,
            department=self.department or "" if "department" in sent else None,
            active=self.active,
            site_id=self.site_id,
            all_sites="site_id" in sent and self.site_id is None,
        )


class ChangedOut(BaseModel):
    changed: list[str]


@contextmanager
def _refusals() -> Iterator[None]:
    """Turn what the service raises into error codes. None of them repeats the number."""
    try:
        yield
    except hosts.HostRefused as exc:
        raise ApiError(exc.refusal) from None
    except CountryCodeError:
        raise ApiError(COUNTRY_CODE_NOT_ALLOWED) from None
    except MobileError:
        raise ApiError(MOBILE_INVALID) from None


@router.post("/search")
def search_hosts(body: AdminSearchIn, claims: Admin, engine: EngineDep) -> hosts.AdminHostPage:
    return hosts.search_all_hosts(
        engine,
        claims.tenant_id,
        search=body.search.strip() if body.search else None,
        site_id=body.site_id,
        active=body.active,
        cursor=body.cursor,
        limit=body.limit,
    )


@router.get("/{host_id}")
def view_host(host_id: uuid.UUID, claims: Admin, engine: EngineDep) -> hosts.AdminHostDetail:
    host = hosts.view_host(engine, claims.tenant_id, host_id)
    if host is None:
        raise ApiError(HOST_NOT_FOUND)
    return host


@router.post("", status_code=201)
def create_host(body: NewHostIn, claims: Admin, engine: EngineDep) -> NewHostOut:
    with _refusals():
        host_id = hosts.create_host(
            engine,
            claims.tenant_id,
            name=body.name,
            mobile=body.mobile.get_secret_value(),
            email=body.email,
            department=body.department,
            site_id=body.site_id,
            actor=Actor("admin", claims.user_id),
            checks=hosts.ScreenChecks(allow_duplicate=body.confirm_duplicate),
        )
    return NewHostOut(id=host_id)


@router.patch("/{host_id}")
def update_host(
    host_id: uuid.UUID, body: HostChangesIn, claims: Admin, engine: EngineDep
) -> ChangedOut:
    with _refusals():
        changed = hosts.update_host(
            engine,
            claims.tenant_id,
            host_id,
            body.wanted(),
            actor=Actor("admin", claims.user_id),
            checks=hosts.ScreenChecks(allow_duplicate=body.confirm_duplicate),
        )
    if changed is None:
        raise ApiError(HOST_NOT_FOUND)
    return ChangedOut(changed=changed)
