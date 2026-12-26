"""Settings each client can have, stored as JSON in tenants.settings.

Read them with load_settings inside the transaction of the action they affect, and never keep
them: a change applies at once to every visit (docs/design.md).
"""

import re
import uuid
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.db import tenant_session
from app.errors import Refusal
from app.mobile import (
    COUNTRY_CODE_PATTERN,
    DEFAULT_COUNTRY_CODES,
    CountryCodeError,
    MobileError,
    normalise_mobile,
)
from app.models import Tenant
from app.services.audit import append_event
from app.services.guards import SYSTEM

MOBILE_INVALID = Refusal(422, "mobile_invalid")
COUNTRY_CODE_NOT_ALLOWED = Refusal(422, "country_code_not_allowed")


def _country_codes(codes: tuple[str, ...]) -> tuple[str, ...]:
    if not all(re.fullmatch(COUNTRY_CODE_PATTERN, code, re.ASCII) for code in codes):
        raise ValueError("a country code is + and 1 to 3 digits")
    if len(set(codes)) != len(codes):
        raise ValueError("a country code is listed twice")
    return codes


class TenantSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    otp_at_check_in: bool = False
    otp_at_check_out: bool = False
    # The first one is used for a number typed without a code. At most 10, so that the list
    # fits in an audit code.
    allowed_country_codes: Annotated[
        tuple[str, ...], Field(min_length=1, max_length=10), AfterValidator(_country_codes)
    ] = DEFAULT_COUNTRY_CODES
    # How long a host has to answer. It is fixed for a link when the link is sent.
    approval_expiry_minutes: Annotated[int, Field(ge=5, le=1440)] = 30


SETTING_NAMES = tuple(TenantSettings.model_fields)


def load_settings(session: Session, tenant_id: uuid.UUID) -> TenantSettings:
    stored = session.scalars(select(Tenant.settings).where(Tenant.id == tenant_id)).one()
    return TenantSettings.model_validate(stored)


def resolve_mobile(session: Session, tenant_id: uuid.UUID, typed: str) -> str | Refusal:
    """The typed number as E.164, under the client's current country codes."""
    try:
        return normalise_mobile(typed, load_settings(session, tenant_id).allowed_country_codes)
    except CountryCodeError:
        return COUNTRY_CODE_NOT_ALLOWED
    except MobileError:
        return MOBILE_INVALID


def _audit_value(value: Any) -> int | str:
    """Audit payloads hold booleans, numbers and codes only, so ("+91", "+971") becomes 91.971."""
    if isinstance(value, int):  # booleans too
        return value
    return ".".join(code.removeprefix("+") for code in value)


def set_setting(engine: Engine, tenant_id: uuid.UUID, name: str, typed: str) -> tuple[Any, Any]:
    """Change one setting and return its old and new value. Raises ValueError.

    Runs as the owner role: the app role cannot change tenants. Setting the value it already
    has changes nothing and is not audited.
    """
    if name not in SETTING_NAMES:
        raise ValueError(f"unknown setting; use one of {', '.join(SETTING_NAMES)}")
    value: Any = typed.strip()
    if name == "allowed_country_codes":
        value = tuple(code.strip() for code in value.split(","))
    with tenant_session(tenant_id, engine=engine) as session:
        tenant = session.scalars(
            select(Tenant).where(Tenant.id == tenant_id).with_for_update(key_share=True)
        ).one()
        old = TenantSettings.model_validate(tenant.settings)
        try:
            new = TenantSettings.model_validate({**tenant.settings, name: value})
        except ValidationError:
            raise ValueError(f"not a valid value for {name}") from None
        old_value, new_value = getattr(old, name), getattr(new, name)
        if old_value != new_value:
            tenant.settings = {**tenant.settings, name: new.model_dump(mode="json")[name]}
            session.flush()
            append_event(
                session,
                tenant_id=tenant_id,
                actor_type=SYSTEM.type,
                actor_id=SYSTEM.id,
                action="settings.changed",
                entity_type="tenant",
                entity_id=tenant_id,
                payload={
                    "setting": name,
                    "old_value": _audit_value(old_value),
                    "new_value": _audit_value(new_value),
                },
            )
        return old_value, new_value
