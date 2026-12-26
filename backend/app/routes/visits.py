"""Visitor lookup and visit creation. The rules live in app.services.visits."""

import json
import re
import uuid
from typing import Annotated, Literal, Self

from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import AfterValidator, BaseModel, Field, SecretStr, model_validator

from app.errors import unwrap
from app.routes.deps import EngineDep, Guard, SmsDep, deliver_link, no_store
from app.routes.fields import IdempotencyKey, LongText, Mobile, ShortText, Token
from app.security import request_digest
from app.services import visits

router = APIRouter(tags=["visits"], dependencies=[Depends(no_store)])

VisitorType = Literal["visitor", "vendor", "contractor", "delivery", "interview", "other"]


def _id_last4(value: SecretStr) -> SecretStr:
    """Four letters or digits, in capitals. Checked first, since upper() can turn other
    characters into plain letters."""
    if not re.fullmatch(r"[A-Za-z0-9]{4}", value.get_secret_value()):
        raise ValueError("must be 4 letters or digits")
    return SecretStr(value.get_secret_value().upper())


class LookupIn(BaseModel):
    # In the body, not the URL: access logs print URLs, and mobiles must not be logged.
    mobile: Mobile
    otp_token: Token | None = None


class LookupOut(BaseModel):
    visitors: list[visits.VisitorProfile]


class VisitIn(BaseModel):
    mobile: Mobile
    # A profile from the lookup, or leave it out for a new person.
    visitor_id: uuid.UUID | None = None
    visitor_name: ShortText
    visitor_company: ShortText | None = None
    visitor_type: VisitorType
    purpose: LongText
    host_id: uuid.UUID | None = None
    # Letters only, so a full ID number cannot be typed here by mistake.
    id_type: Annotated[str, Field(pattern=r"^[a-z_]{2,30}$")] | None = None
    id_last4: Annotated[SecretStr, AfterValidator(_id_last4)] | None = None
    photo_token: uuid.UUID
    otp_token: Token | None = None
    consent_version: Annotated[str, Field(pattern=r"^[A-Za-z0-9._-]{1,32}$")]
    consent_accepted: Literal[True]

    @model_validator(mode="after")
    def _id_type_and_last4(self) -> Self:
        if (self.id_type is None) != (self.id_last4 is None):
            raise ValueError("send id_type and id_last4 together")
        return self

    def digest(self) -> bytes:
        """The same for the same request, however its JSON was laid out."""
        fields = {
            name: value.get_secret_value() if isinstance(value, SecretStr) else value
            for name, value in self
        }
        return request_digest("create_visit", json.dumps(fields, sort_keys=True, default=str))


@router.post("/visitors/lookup")
def lookup(body: LookupIn, claims: Guard, engine: EngineDep) -> LookupOut:
    result = visits.lookup_visitors(
        engine,
        claims,
        body.mobile.get_secret_value(),
        body.otp_token.get_secret_value() if body.otp_token else None,
    )
    return LookupOut(visitors=unwrap(result))


@router.post("/visits", status_code=201)
def create(
    body: VisitIn,
    idempotency_key: IdempotencyKey,
    claims: Guard,
    engine: EngineDep,
    sms: SmsDep,
    after: BackgroundTasks,
) -> visits.CreatedVisit:
    new = visits.NewVisit(
        mobile=body.mobile.get_secret_value(),
        visitor_id=body.visitor_id,
        visitor_name=body.visitor_name,
        visitor_company=body.visitor_company,
        visitor_type=body.visitor_type,
        purpose=body.purpose,
        host_id=body.host_id,
        id_type=body.id_type,
        id_last4=body.id_last4.get_secret_value() if body.id_last4 else None,
        photo_token=body.photo_token,
        otp_token=body.otp_token.get_secret_value() if body.otp_token else None,
        consent_version=body.consent_version,
    )
    created, message = unwrap(
        visits.create_visit(
            engine, claims, key=idempotency_key, request_hash=body.digest(), new=new
        )
    )
    if message is not None:
        after.add_task(deliver_link, engine, sms, message)
    return created
