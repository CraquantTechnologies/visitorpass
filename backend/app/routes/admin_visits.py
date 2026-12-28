"""The admin's visitor register. The rules live in app.services.admin_visits."""

import uuid
from datetime import date
from typing import Annotated, ClassVar, Self

from fastapi import APIRouter, Depends, Response
from pydantic import AfterValidator, BaseModel, Field, SecretStr, model_validator

from app.errors import unwrap
from app.routes.deps import Admin, EngineDep, PhotoStoreDep, no_store
from app.routes.fields import no_control_characters
from app.routes.hosts import SearchIn as HostSearchIn
from app.routes.paging import BodyCursor, decode_cursor, encode_cursor
from app.routes.visits import VisitorType
from app.services import admin_filters, admin_visits, hosts

router = APIRouter(prefix="/admin", tags=["admin register"], dependencies=[Depends(no_store)])


def _plain_text(value: SecretStr) -> SecretStr:
    no_control_characters(value.get_secret_value())
    return value


Day = Annotated[date, Field(ge=date(2000, 1, 1), le=date(2100, 12, 31))]
# SecretStr, because it can be a name or a mobile.
Search = Annotated[SecretStr, Field(max_length=100), AfterValidator(_plain_text)]


class FilterIn(BaseModel):
    """In the body, not the URL: access logs print URLs."""

    max_days: ClassVar[int] = 366

    # Both days are included. Only a search for a full mobile may leave them out.
    date_from: Day | None = None
    date_to: Day | None = None
    site_id: uuid.UUID | None = None
    gate_id: uuid.UUID | None = None
    status: admin_visits.Status | None = None
    visitor_type: VisitorType | None = None
    host_id: uuid.UUID | None = None
    approval: admin_visits.ApprovalFilter | None = None
    # Part of a name or company, the last 4 digits of a mobile, or a full mobile.
    search: Search | None = None

    @model_validator(mode="after")
    def _check_days(self) -> Self:
        if self.date_from is None or self.date_to is None:
            if self.date_from != self.date_to:
                raise ValueError("send both days or none")
        elif not 0 <= (self.date_to - self.date_from).days < self.max_days:
            raise ValueError(f"the days must be in order and at most {self.max_days}")
        return self

    def wanted(self) -> admin_visits.RegisterFilter:
        return admin_visits.RegisterFilter(
            date_from=self.date_from,
            date_to=self.date_to,
            site_id=self.site_id,
            gate_id=self.gate_id,
            status=self.status,
            visitor_type=self.visitor_type,
            host_id=self.host_id,
            approval=self.approval,
            search=self.search.get_secret_value().strip() if self.search else None,
        )


class VisitSearchIn(FilterIn):
    cursor: BodyCursor | None = None
    limit: Annotated[int, Field(ge=1, le=100)] = 50


class VisitExportIn(FilterIn):
    max_days: ClassVar[int] = 92

    date_from: Day
    date_to: Day


class RegisterOut(BaseModel):
    visits: list[admin_visits.RegisterLine]
    next_cursor: str | None


@router.get("/filters")
def filters(claims: Admin, engine: EngineDep) -> admin_filters.Choices:
    return admin_filters.choices(engine, claims.tenant_id)


@router.post("/hosts/search")
def search_hosts(body: HostSearchIn, claims: Admin, engine: EngineDep) -> hosts.AdminHostPage:
    search = body.search.strip() if body.search else None
    return hosts.search_all_hosts(
        engine, claims.tenant_id, search=search, cursor=body.cursor, limit=body.limit
    )


@router.post("/visits/search")
def search_visits(body: VisitSearchIn, claims: Admin, engine: EngineDep) -> RegisterOut:
    page = unwrap(
        admin_visits.search_visits(
            engine,
            claims.tenant_id,
            body.wanted(),
            start=decode_cursor(body.cursor),
            limit=body.limit,
        )
    )
    return RegisterOut(visits=page.visits, next_cursor=encode_cursor(page.next_from))


@router.post("/visits/export", response_class=Response)
def export_visits(body: VisitExportIn, claims: Admin, engine: EngineDep) -> Response:
    file = unwrap(admin_visits.export_visits(engine, claims, body.wanted()))
    # A ready-made Response does not get the header that no_store sets.
    headers = {
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "Content-Disposition": f'attachment; filename="{file.name}"',
    }
    return Response(file.data, media_type="text/csv; charset=utf-8", headers=headers)


@router.get("/visits/{visit_id}")
def view_visit(visit_id: uuid.UUID, claims: Admin, engine: EngineDep) -> admin_visits.VisitDetail:
    return unwrap(admin_visits.view_visit(engine, claims, visit_id))


@router.get("/visits/{visit_id}/photo/{which}", response_class=Response)
def view_photo(
    visit_id: uuid.UUID,
    which: admin_visits.Which,
    claims: Admin,
    engine: EngineDep,
    store: PhotoStoreDep,
) -> Response:
    data = unwrap(admin_visits.view_photo(engine, store, claims, visit_id, which))
    headers = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
    return Response(data, media_type="image/jpeg", headers=headers)
