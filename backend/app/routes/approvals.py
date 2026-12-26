"""Host approval, for the guard and for the host. The rules live in app.services.approvals."""

import json
import uuid
from typing import Annotated, Self

from fastapi import APIRouter, BackgroundTasks, Depends, Query
from pydantic import AwareDatetime, BaseModel, Field, SecretStr, model_validator

from app.errors import unwrap
from app.routes.checkout import Cursor, _decode_cursor, _encode_cursor
from app.routes.deps import EngineDep, Guard, SmsDep, deliver_link, no_store
from app.routes.fields import IdempotencyKey, LongText
from app.security import request_digest
from app.services import approvals

router = APIRouter(tags=["approval"], dependencies=[Depends(no_store)])
# No login: the token in the body is the key. Never in the URL, because access logs print it.
host_router = APIRouter(
    prefix="/approval-link", tags=["host link"], dependencies=[Depends(no_store)]
)

LinkToken = Annotated[SecretStr, Field(min_length=1, max_length=64)]


class ApprovalsOut(BaseModel):
    approvals: list[approvals.ApprovalLine]
    next_cursor: str | None


class ViewIn(BaseModel):
    token: LinkToken


class DecideIn(BaseModel):
    token: LinkToken
    decision: approvals.Decision
    # With a time zone, so that "15:00" cannot mean two things.
    approve_from: AwareDatetime | None = None
    note: LongText | None = None

    @model_validator(mode="after")
    def _only_what_belongs_to_the_decision(self) -> Self:
        if (self.decision == "approve_from") != (self.approve_from is not None):
            raise ValueError("send approve_from with that decision only")
        if self.note is not None and self.decision != "reject":
            raise ValueError("a note is for a rejection only")
        return self


@router.get("/visits/approvals")
def list_approvals(
    claims: Guard,
    engine: EngineDep,
    state: approvals.State = "pending",
    cursor: Cursor | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> ApprovalsOut:
    start = _decode_cursor(cursor) if cursor is not None else None
    page = unwrap(approvals.list_approvals(engine, claims, state=state, start=start, limit=limit))
    next_cursor = _encode_cursor(page.next_from) if page.next_from else None
    return ApprovalsOut(approvals=page.approvals, next_cursor=next_cursor)


@router.get("/visits/{visit_id}/approval")
def status(visit_id: uuid.UUID, claims: Guard, engine: EngineDep) -> approvals.ApprovalStatus:
    return unwrap(approvals.approval_status(engine, claims, visit_id))


@router.post("/visits/{visit_id}/resend-link")
def resend(
    visit_id: uuid.UUID,
    idempotency_key: IdempotencyKey,
    claims: Guard,
    engine: EngineDep,
    sms: SmsDep,
    after: BackgroundTasks,
) -> approvals.ResentLink:
    digest = request_digest("resend_link", json.dumps([str(visit_id)]))
    resent, message = unwrap(
        approvals.resend_link(engine, claims, visit_id, key=idempotency_key, request_hash=digest)
    )
    if message is not None:
        after.add_task(deliver_link, engine, sms, message)
    return resent


@host_router.post("/view")
def view(body: ViewIn, engine: EngineDep) -> approvals.LinkView:
    return unwrap(approvals.view_link(engine, body.token.get_secret_value()))


@host_router.post("/decide")
def decide(body: DecideIn, engine: EngineDep) -> approvals.Decided:
    return unwrap(
        approvals.decide(
            engine,
            body.token.get_secret_value(),
            decision=body.decision,
            approve_from=body.approve_from,
            note=body.note,
        )
    )
