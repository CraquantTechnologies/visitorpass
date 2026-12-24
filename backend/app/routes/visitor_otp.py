"""Visitor OTP endpoints. The rules live in app.services.visitor_otp."""

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.errors import ApiError, Refusal, unwrap
from app.routes.deps import EngineDep, Guard, SmsDep, deliver_otp, no_store
from app.routes.fields import LongText, Mobile, SixDigits
from app.services import visitor_otp

router = APIRouter(prefix="/otp", tags=["visitor otp"], dependencies=[Depends(no_store)])

SMS_UNAVAILABLE = Refusal(503, "visitor_sms_unavailable")


class SendIn(BaseModel):
    mobile: Mobile


class SendOut(BaseModel):
    otp: Literal["sent"] = "sent"


class VerifyIn(BaseModel):
    mobile: Mobile
    otp: SixDigits


class OverrideIn(BaseModel):
    mobile: Mobile
    reason_code: visitor_otp.OverrideReason
    note: LongText


class OtpTokenOut(BaseModel):
    otp_token: str
    overridden: bool


@router.post("/send")
def send(body: SendIn, claims: Guard, engine: EngineDep, sms: SmsDep) -> SendOut:
    message = unwrap(visitor_otp.send(engine, claims, body.mobile.get_secret_value()))
    if not deliver_otp(sms, message):
        raise ApiError(SMS_UNAVAILABLE)
    return SendOut()


@router.post("/verify")
def verify(body: VerifyIn, claims: Guard, engine: EngineDep) -> OtpTokenOut:
    result = visitor_otp.verify(
        engine, claims, body.mobile.get_secret_value(), body.otp.get_secret_value()
    )
    return OtpTokenOut(otp_token=unwrap(result), overridden=False)


@router.post("/override")
def override(body: OverrideIn, claims: Guard, engine: EngineDep) -> OtpTokenOut:
    result = visitor_otp.override(
        engine,
        claims,
        body.mobile.get_secret_value(),
        reason=body.reason_code,
        note=body.note,
    )
    return OtpTokenOut(otp_token=unwrap(result), overridden=True)
