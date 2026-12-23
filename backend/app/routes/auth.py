"""Guard sign-in endpoints. The rules live in app.services.auth and app.services.sessions."""

import re
import uuid
from datetime import datetime
from typing import Annotated, Literal, Self

from anyio import from_thread
from fastapi import APIRouter, Depends
from pydantic import AfterValidator, BaseModel, Field, SecretStr, model_validator

from app.errors import ApiError, Refusal, unwrap
from app.providers.sms import SmsProvider
from app.routes.deps import AnyGuard, EngineDep, SmsDep, no_store
from app.services import auth, sessions
from app.services.otp import OtpMessage
from app.services.sms import send_otp

router = APIRouter(prefix="/auth", tags=["auth"], dependencies=[Depends(no_store)])

SMS_UNAVAILABLE = Refusal(503, "sms_unavailable")


def _six_digits(value: SecretStr) -> SecretStr:
    if not re.fullmatch(r"[0-9]{6}", value.get_secret_value()):
        raise ValueError("must be 6 digits")
    return value


# SecretStr keeps these out of reprs and tracebacks.
SixDigits = Annotated[SecretStr, AfterValidator(_six_digits)]
Token = Annotated[SecretStr, Field(max_length=2048)]


class LoginIn(BaseModel):
    tenant_code: str = Field(max_length=64)
    user_code: str = Field(max_length=64)
    pin: SixDigits
    device_id: uuid.UUID


class LoginOut(BaseModel):
    pending_token: str
    # rate_limited and failed still allow a backup code.
    otp: Literal["sent", "rate_limited", "failed"]


class OtpSendIn(BaseModel):
    pending_token: Token


class OtpSendOut(BaseModel):
    otp: Literal["sent"] = "sent"


class OtpVerifyIn(BaseModel):
    pending_token: Token
    otp: SixDigits | None = None
    backup_code: Annotated[SecretStr, Field(max_length=32)] | None = None

    @model_validator(mode="after")
    def _exactly_one(self) -> Self:
        if (self.otp is None) == (self.backup_code is None):
            raise ValueError("send either otp or backup_code")
        return self


class RefreshIn(BaseModel):
    refresh_token: Token


class TokensOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105
    session_ends_at: datetime
    must_change_pin: bool


class ChangePinIn(BaseModel):
    current_pin: SixDigits
    new_pin: SixDigits


class AccessOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105


def _deliver(sms: SmsProvider, message: OtpMessage) -> bool:
    """Send after the transaction has committed, so no lock waits on the provider."""
    return from_thread.run(send_otp, sms, message.mobile, message.code)


def _tokens(pair: sessions.TokenPair) -> TokensOut:
    return TokensOut(
        access_token=pair.access_token,
        refresh_token=pair.refresh_token,
        session_ends_at=pair.session_ends_at,
        must_change_pin=pair.must_change_pin,
    )


@router.post("/login")
def login(body: LoginIn, engine: EngineDep, sms: SmsDep) -> LoginOut:
    pending = unwrap(
        auth.login(
            engine,
            tenant_code=body.tenant_code.strip().lower(),
            user_code=body.user_code.strip().lower(),
            pin=body.pin.get_secret_value(),
            device_uid=body.device_id,
        )
    )
    if pending.message is None:
        return LoginOut(pending_token=pending.pending_token, otp="rate_limited")
    sent = _deliver(sms, pending.message)
    return LoginOut(pending_token=pending.pending_token, otp="sent" if sent else "failed")


@router.post("/otp/send")
def otp_send(body: OtpSendIn, engine: EngineDep, sms: SmsDep) -> OtpSendOut:
    message = unwrap(auth.resend_otp(engine, body.pending_token.get_secret_value()))
    if not _deliver(sms, message):
        raise ApiError(SMS_UNAVAILABLE)
    return OtpSendOut()


@router.post("/otp/verify")
def otp_verify(body: OtpVerifyIn, engine: EngineDep) -> TokensOut:
    result = auth.verify_login(
        engine,
        body.pending_token.get_secret_value(),
        otp=body.otp.get_secret_value() if body.otp else None,
        backup_code=body.backup_code.get_secret_value() if body.backup_code else None,
    )
    return _tokens(unwrap(result))


@router.post("/refresh")
def refresh(body: RefreshIn, engine: EngineDep) -> TokensOut:
    return _tokens(unwrap(sessions.refresh_session(engine, body.refresh_token.get_secret_value())))


@router.post("/logout", status_code=204)
def logout(claims: AnyGuard, engine: EngineDep) -> None:
    auth.logout(engine, claims)


@router.post("/change-pin")
def change_pin(body: ChangePinIn, claims: AnyGuard, engine: EngineDep) -> AccessOut:
    result = auth.change_pin(
        engine,
        claims,
        current_pin=body.current_pin.get_secret_value(),
        new_pin=body.new_pin.get_secret_value(),
    )
    return AccessOut(access_token=unwrap(result))
