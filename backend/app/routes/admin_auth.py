"""Admin sign-in endpoints. The rules live in app.services.admin_auth."""

from datetime import datetime
from typing import Annotated, Literal, Self

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, SecretStr, model_validator

from app.errors import unwrap
from app.routes.deps import Admin, EngineDep, no_store
from app.routes.fields import SixDigits, Token
from app.services import admin_auth, sessions

router = APIRouter(prefix="/admin", tags=["admin sign-in"], dependencies=[Depends(no_store)])

# Longer than any allowed password. app.passwords has the rules for a new one.
Password = Annotated[SecretStr, Field(min_length=1, max_length=256)]


class LoginIn(BaseModel):
    tenant_code: str = Field(max_length=64)
    user_code: str = Field(max_length=64)
    password: Password


class PendingIn(BaseModel):
    pending_token: Token


class NewPasswordIn(PendingIn):
    new_password: Password


class CodeIn(PendingIn):
    code: SixDigits


class VerifyIn(PendingIn):
    code: SixDigits | None = None
    recovery_code: Annotated[SecretStr, Field(max_length=32)] | None = None

    @model_validator(mode="after")
    def _exactly_one(self) -> Self:
        if (self.code is None) == (self.recovery_code is None):
            raise ValueError("send either code or recovery_code")
        return self


class RefreshIn(BaseModel):
    refresh_token: Token


class PendingOut(BaseModel):
    pending_token: str
    next: admin_auth.NextStep


class TotpSetupOut(BaseModel):
    """Shown once, for the authenticator app."""

    pending_token: str
    secret: str
    otpauth_uri: str


class RecoveryCodesOut(BaseModel):
    """Shown once; only hashes are stored."""

    pending_token: str
    recovery_codes: list[str]


class TokensOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105
    session_ends_at: datetime


def _tokens(pair: sessions.TokenPair) -> TokensOut:
    return TokensOut(
        access_token=pair.access_token,
        refresh_token=pair.refresh_token,
        session_ends_at=pair.session_ends_at,
    )


def _pending(pending: admin_auth.Pending) -> PendingOut:
    return PendingOut(pending_token=pending.pending_token, next=pending.next)


@router.post("/auth/login")
def login(body: LoginIn, engine: EngineDep) -> PendingOut:
    result = admin_auth.login(
        engine,
        tenant_code=body.tenant_code.strip().lower(),
        user_code=body.user_code.strip().lower(),
        password=body.password.get_secret_value(),
    )
    return _pending(unwrap(result))


@router.post("/auth/password")
def set_password(body: NewPasswordIn, engine: EngineDep) -> PendingOut:
    result = admin_auth.set_password(
        engine, body.pending_token.get_secret_value(), body.new_password.get_secret_value()
    )
    return _pending(unwrap(result))


@router.post("/auth/totp/start")
def start_totp(body: PendingIn, engine: EngineDep) -> TotpSetupOut:
    setup = unwrap(admin_auth.start_totp(engine, body.pending_token.get_secret_value()))
    return TotpSetupOut(
        pending_token=setup.pending_token, secret=setup.secret, otpauth_uri=setup.otpauth_uri
    )


@router.post("/auth/totp/confirm")
def confirm_totp(body: CodeIn, engine: EngineDep) -> RecoveryCodesOut:
    result = admin_auth.confirm_totp(
        engine, body.pending_token.get_secret_value(), body.code.get_secret_value()
    )
    codes = unwrap(result)
    return RecoveryCodesOut(pending_token=codes.pending_token, recovery_codes=codes.recovery_codes)


@router.post("/auth/totp/finish")
def finish_totp(body: PendingIn, engine: EngineDep) -> TokensOut:
    """The recovery codes are saved. Only now is the authenticator turned on."""
    return _tokens(unwrap(admin_auth.finish_totp(engine, body.pending_token.get_secret_value())))


@router.post("/auth/verify")
def verify(body: VerifyIn, engine: EngineDep) -> TokensOut:
    result = admin_auth.verify(
        engine,
        body.pending_token.get_secret_value(),
        code=body.code.get_secret_value() if body.code else None,
        recovery_code=body.recovery_code.get_secret_value() if body.recovery_code else None,
    )
    return _tokens(unwrap(result))


@router.post("/auth/refresh")
def refresh(body: RefreshIn, engine: EngineDep) -> TokensOut:
    return _tokens(unwrap(admin_auth.refresh(engine, body.refresh_token.get_secret_value())))


@router.post("/auth/logout", status_code=204)
def logout(claims: Admin, engine: EngineDep) -> None:
    admin_auth.logout(engine, claims)


@router.get("/me")
def me(claims: Admin, engine: EngineDep) -> admin_auth.AdminStatus:
    return unwrap(admin_auth.status(engine, claims))
