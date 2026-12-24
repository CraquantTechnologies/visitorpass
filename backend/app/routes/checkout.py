"""Check-out, force-out and the on-site list. The rules live in app.services.checkout."""

import base64
import json
import uuid
from datetime import datetime
from typing import Annotated, Self

from fastapi import APIRouter, Depends, Query, Response
from pydantic import AfterValidator, BaseModel, model_validator

from app.errors import unwrap
from app.routes.deps import EngineDep, Guard, PhotoStoreDep, no_store
from app.routes.fields import IdempotencyKey, LongText, Mobile, Token
from app.security import request_digest
from app.services import checkout

router = APIRouter(tags=["check-out"], dependencies=[Depends(no_store)])


def _encode_cursor(start: tuple[datetime, uuid.UUID]) -> str:
    return base64.urlsafe_b64encode(f"{start[0].isoformat()} {start[1]}".encode()).decode()


def _decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        moment, visit_id = base64.urlsafe_b64decode(cursor).decode().split(" ")
        start = datetime.fromisoformat(moment), uuid.UUID(visit_id)
    except ValueError:
        raise ValueError("not a cursor") from None
    if start[0].tzinfo is None:
        raise ValueError("not a cursor")
    return start


def _is_cursor(cursor: str) -> str:
    _decode_cursor(cursor)
    return cursor


Cursor = Annotated[str, Query(max_length=200), AfterValidator(_is_cursor)]


class LookupIn(BaseModel):
    # In the body, not the URL: access logs print URLs, and mobiles must not be logged.
    mobile: Mobile
    otp_token: Token | None = None


class LookupOut(BaseModel):
    visits: list[checkout.ConfirmCard]


class CheckOutIn(BaseModel):
    mobile: Mobile
    otp_token: Token | None = None
    # A new photo, needed only after an override.
    photo_token: uuid.UUID | None = None

    def digest(self, visit_id: uuid.UUID) -> bytes:
        fields = [
            str(visit_id),
            self.mobile.get_secret_value(),
            self.otp_token.get_secret_value() if self.otp_token else None,
            str(self.photo_token) if self.photo_token else None,
        ]
        return request_digest("check_out", json.dumps(fields))


class ForceOutIn(BaseModel):
    reason_code: checkout.ForceOutReason
    note: LongText | None = None

    @model_validator(mode="after")
    def _other_needs_a_note(self) -> Self:
        if self.reason_code == "other" and self.note is None:
            raise ValueError("say what happened in the note")
        return self

    def digest(self, visit_id: uuid.UUID) -> bytes:
        return request_digest("force_out", json.dumps([str(visit_id), self.reason_code, self.note]))


class OnSiteOut(BaseModel):
    visits: list[checkout.InsideVisit]
    next_cursor: str | None
    total: int


@router.post("/checkout/lookup")
def lookup(body: LookupIn, claims: Guard, engine: EngineDep) -> LookupOut:
    result = checkout.lookup(
        engine,
        claims,
        body.mobile.get_secret_value(),
        body.otp_token.get_secret_value() if body.otp_token else None,
    )
    return LookupOut(visits=unwrap(result))


@router.get("/visits/on-site")
def on_site(
    claims: Guard,
    engine: EngineDep,
    cursor: Cursor | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> OnSiteOut:
    start = _decode_cursor(cursor) if cursor is not None else None
    page = unwrap(checkout.on_site(engine, claims, start=start, limit=limit))
    next_cursor = _encode_cursor(page.next_from) if page.next_from else None
    return OnSiteOut(visits=page.visits, next_cursor=next_cursor, total=page.total)


@router.get("/visits/{visit_id}/photo", response_class=Response)
def photo(visit_id: uuid.UUID, claims: Guard, engine: EngineDep, store: PhotoStoreDep) -> Response:
    data = unwrap(checkout.view_photo(engine, store, claims, visit_id))
    # A ready-made Response does not get the header that no_store sets.
    headers = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
    return Response(data, media_type="image/jpeg", headers=headers)


@router.post("/visits/{visit_id}/check-out")
def check_out(
    visit_id: uuid.UUID,
    body: CheckOutIn,
    idempotency_key: IdempotencyKey,
    claims: Guard,
    engine: EngineDep,
) -> checkout.ClosedVisit:
    return unwrap(
        checkout.check_out(
            engine,
            claims,
            visit_id,
            key=idempotency_key,
            request_hash=body.digest(visit_id),
            typed=body.mobile.get_secret_value(),
            otp_token=body.otp_token.get_secret_value() if body.otp_token else None,
            photo_token=body.photo_token,
        )
    )


@router.post("/visits/{visit_id}/force-out")
def force_out(
    visit_id: uuid.UUID,
    body: ForceOutIn,
    idempotency_key: IdempotencyKey,
    claims: Guard,
    engine: EngineDep,
) -> checkout.ClosedVisit:
    return unwrap(
        checkout.force_out(
            engine,
            claims,
            visit_id,
            key=idempotency_key,
            request_hash=body.digest(visit_id),
            reason=body.reason_code,
            note=body.note,
        )
    )
