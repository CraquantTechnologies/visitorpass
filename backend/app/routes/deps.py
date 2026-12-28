"""What routes depend on: the engine, the providers and the signed-in caller."""

from typing import Annotated

from anyio import from_thread
from fastapi import Depends, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import Engine

from app.db import get_engine
from app.errors import ApiError, Refusal
from app.providers.photos import PhotoStore
from app.security import AccessClaims, decode_token
from app.services.admin_auth import check_session
from app.services.approvals import LinkMessage, record_delivery
from app.services.otp import OtpMessage
from app.services.photos import get_photo_store
from app.services.sms import SmsRoute, get_sms_provider, send_approval_link, send_otp

NOT_AUTHENTICATED = Refusal(401, "not_authenticated")
FORBIDDEN = Refusal(403, "forbidden")
PIN_CHANGE_REQUIRED = Refusal(403, "pin_change_required")

_bearer = HTTPBearer(auto_error=False)


def db_engine() -> Engine:
    return get_engine()


def sms_provider() -> SmsRoute:
    return get_sms_provider()


def photo_store() -> PhotoStore:
    return get_photo_store()


def deliver_otp(sms: SmsRoute, message: OtpMessage) -> bool:
    """Send after the transaction has committed, so no lock waits on the provider."""
    return from_thread.run(send_otp, sms, message.mobile, message.code)


def deliver_link(engine: Engine, sms: SmsRoute, message: LinkMessage) -> None:
    """Send a host's link after the reply, so a check-in never waits on the provider."""
    provider = from_thread.run(send_approval_link, sms, message.mobile, message.site, message.link)
    record_delivery(engine, message, provider)


def no_store(response: Response) -> None:
    """Keep tokens, PINs and codes out of every cache."""
    response.headers["Cache-Control"] = "no-store"


def current_claims(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> AccessClaims:
    claims = decode_token(AccessClaims, credentials.credentials) if credentials else None
    if claims is None:
        raise ApiError(NOT_AUTHENTICATED)
    return claims


def any_guard(claims: Annotated[AccessClaims, Depends(current_claims)]) -> AccessClaims:
    """A guard, including one who must still change a temporary PIN."""
    if claims.role != "guard":
        raise ApiError(FORBIDDEN)
    return claims


def require_guard(claims: Annotated[AccessClaims, Depends(any_guard)]) -> AccessClaims:
    if claims.scope != "full":
        raise ApiError(PIN_CHANGE_REQUIRED)
    return claims


EngineDep = Annotated[Engine, Depends(db_engine)]


def require_admin(
    claims: Annotated[AccessClaims, Depends(current_claims)], engine: EngineDep
) -> AccessClaims:
    """An admin whose session is still open. A guard's is looked up by the service instead,
    in the same transaction as the action (app.services.guards)."""
    if claims.role != "admin" or claims.scope != "full":
        raise ApiError(FORBIDDEN)
    refusal = check_session(engine, claims)
    if refusal is not None:
        raise ApiError(refusal)
    return claims


SmsDep = Annotated[SmsRoute, Depends(sms_provider)]
PhotoStoreDep = Annotated[PhotoStore, Depends(photo_store)]
AnyGuard = Annotated[AccessClaims, Depends(any_guard)]
Guard = Annotated[AccessClaims, Depends(require_guard)]
Admin = Annotated[AccessClaims, Depends(require_admin)]
