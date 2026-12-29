"""The admin's visitor register, and closing a visit from it.

The rules live in app.services.admin_visits and app.services.checkout.
"""

import json
import uuid
from typing import Annotated, ClassVar, Self

from fastapi import APIRouter, Depends, Response
from pydantic import AfterValidator, BaseModel, Field, StringConstraints, model_validator

from app.errors import unwrap
from app.routes.days import REPORT_DAYS, Day, check_days
from app.routes.deps import Admin, EngineDep, PhotoStoreDep, no_store
from app.routes.fields import IdempotencyKey, Search, csv_response, no_control_characters
from app.routes.paging import BodyCursor, decode_cursor, encode_cursor
from app.routes.visits import VisitorType
from app.security import request_digest
from app.services import admin_filters, admin_visits, checkout

router = APIRouter(prefix="/admin", tags=["admin register"], dependencies=[Depends(no_store)])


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
        else:
            check_days(self.date_from, self.date_to, self.max_days)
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
    max_days: ClassVar[int] = REPORT_DAYS

    date_from: Day
    date_to: Day


class AdminForceOutIn(BaseModel):
    reason_code: checkout.ForceOutReason
    # As long as a guard's. The service refuses a missing or blank one with a code of its own.
    note: (
        Annotated[
            str,
            StringConstraints(strip_whitespace=True, max_length=500),
            AfterValidator(no_control_characters),
        ]
        | None
    ) = None

    def digest(self, visit_id: uuid.UUID) -> bytes:
        fields = [str(visit_id), self.reason_code, self.note]
        return request_digest("admin_force_out", json.dumps(fields))


class RegisterOut(BaseModel):
    visits: list[admin_visits.RegisterLine]
    next_cursor: str | None


@router.get("/filters")
def filters(claims: Admin, engine: EngineDep) -> admin_filters.Choices:
    return admin_filters.choices(engine, claims.tenant_id)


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
    return csv_response(unwrap(admin_visits.export_visits(engine, claims, body.wanted())))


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


@router.post("/visits/{visit_id}/force-out")
def force_out(
    visit_id: uuid.UUID,
    body: AdminForceOutIn,
    idempotency_key: IdempotencyKey,
    claims: Admin,
    engine: EngineDep,
) -> checkout.ClosedVisit:
    """Close an open visit without the visitor. There is no undo."""
    return unwrap(
        checkout.force_out_by_admin(
            engine,
            claims,
            visit_id,
            key=idempotency_key,
            request_hash=body.digest(visit_id),
            reason=body.reason_code,
            note=body.note,
        )
    )
