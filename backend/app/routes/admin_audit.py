"""The admin's audit trail. The rules live in app.services.admin_audit."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field

from app.errors import unwrap
from app.routes.days import DaysIn
from app.routes.deps import Admin, EngineDep, no_store
from app.routes.fields import Search, csv_response
from app.routes.paging import SeqCursor, decode_seq_cursor, encode_cursor
from app.services import admin_audit

router = APIRouter(prefix="/admin/audit", tags=["admin audit"], dependencies=[Depends(no_store)])

# An action or an entity type, such as visit.checked_in.
Code = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_.]{0,63}$")]


class AuditFilterIn(DaysIn):
    """In the body, not the URL: the search can be a name, and access logs print URLs."""

    site_id: uuid.UUID | None = None
    action: Code | None = None
    entity_type: Code | None = None
    actor_type: admin_audit.ActorType | None = None
    actor_id: uuid.UUID | None = None
    # Part of the name of who acted, or a full id.
    search: Search | None = None

    def wanted(self) -> admin_audit.AuditFilter:
        return admin_audit.AuditFilter(
            date_from=self.date_from,
            date_to=self.date_to,
            site_id=self.site_id,
            action=self.action,
            entity_type=self.entity_type,
            actor_type=self.actor_type,
            actor_id=self.actor_id,
            search=self.search.get_secret_value().strip() if self.search else None,
        )


class AuditSearchIn(AuditFilterIn):
    cursor: SeqCursor | None = None
    limit: Annotated[int, Field(ge=1, le=100)] = 50


class AuditOut(BaseModel):
    events: list[admin_audit.AuditLine]
    next_cursor: str | None


class VerifyIn(BaseModel):
    # From the reply before. Without it a new run starts at the first event.
    position: Annotated[str, Field(max_length=2048)] | None = None


@router.post("/search")
def search_events(body: AuditSearchIn, claims: Admin, engine: EngineDep) -> AuditOut:
    page = admin_audit.search_events(
        engine,
        claims.tenant_id,
        body.wanted(),
        start=decode_seq_cursor(body.cursor),
        limit=body.limit,
    )
    return AuditOut(events=page.events, next_cursor=encode_cursor(page.next_from))


@router.post("/export", response_class=Response)
def export_events(body: AuditFilterIn, claims: Admin, engine: EngineDep) -> Response:
    return csv_response(unwrap(admin_audit.export_events(engine, claims, body.wanted())))


@router.post("/verify")
def verify(body: VerifyIn, claims: Admin, engine: EngineDep) -> admin_audit.Verification:
    return unwrap(admin_audit.verify_step(engine, claims, body.position))
