"""Settings each client can have, stored as JSON in tenants.settings.

Read them with load_settings inside the transaction of the action they affect, and never keep
them: a change applies at once to every visit (docs/design.md). change_settings is the only
function that writes them, for the admin screens and for app.cli.
"""

import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError
from pydantic_core import PydanticCustomError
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
from app.services.guards import SYSTEM, Actor

MOBILE_INVALID = Refusal(422, "mobile_invalid")
COUNTRY_CODE_NOT_ALLOWED = Refusal(422, "country_code_not_allowed")
SETTING_CHANGED = Refusal(409, "setting_changed")
SETTING_INVALID = Refusal(422, "setting_invalid")

# The smallest and largest number, or how many country codes. With 10, the list fits in an audit
# code.
LIMITS = {
    "allowed_country_codes": (1, 10),
    "approval_expiry_minutes": (5, 1440),
    "guard_session_hours": (1, 12),
}


def _country_codes(codes: tuple[str, ...]) -> tuple[str, ...]:
    if not all(re.fullmatch(COUNTRY_CODE_PATTERN, code, re.ASCII) for code in codes):
        raise PydanticCustomError("bad_code", "a country code is + and 1 to 3 digits")
    if len(set(codes)) != len(codes):
        raise PydanticCustomError("duplicate", "a country code is listed twice")
    return codes


class TenantSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    otp_at_check_in: bool = False
    otp_at_check_out: bool = False
    # The first one is used for a number typed without a code.
    allowed_country_codes: Annotated[
        tuple[str, ...],
        Field(
            min_length=LIMITS["allowed_country_codes"][0],
            max_length=LIMITS["allowed_country_codes"][1],
        ),
        AfterValidator(_country_codes),
    ] = DEFAULT_COUNTRY_CODES
    # How long a host has to answer. It is fixed for a link when the link is sent.
    approval_expiry_minutes: Annotated[
        int,
        Field(ge=LIMITS["approval_expiry_minutes"][0], le=LIMITS["approval_expiry_minutes"][1]),
    ] = 30
    # How long a guard stays signed in. It is fixed for a session when the guard signs in.
    guard_session_hours: Annotated[
        int,
        Field(ge=LIMITS["guard_session_hours"][0], le=LIMITS["guard_session_hours"][1]),
    ] = 6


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


@dataclass(frozen=True)
class SettingInfo:
    """One setting as the admin sees it. The limits are those of LIMITS, or null for yes or no."""

    value: bool | int | list[str]
    default: bool | int | list[str]
    minimum: int | None
    maximum: int | None


@dataclass(frozen=True)
class ChangedSetting:
    name: str
    old: Any
    new: Any


def describe_settings(engine: Engine, tenant_id: uuid.UUID) -> dict[str, SettingInfo]:
    with tenant_session(tenant_id, engine=engine) as session:
        current = load_settings(session, tenant_id).model_dump(mode="json")
    defaults = TenantSettings().model_dump(mode="json")
    return {
        name: SettingInfo(current[name], defaults[name], *LIMITS.get(name, (None, None)))
        for name in SETTING_NAMES
    }


# What pydantic calls a wrong value, in the words of the API. Anything else is a wrong type.
_REASONS = {
    "greater_than_equal": "out_of_range",
    "less_than_equal": "out_of_range",
    "too_short": "empty",
    "too_long": "too_many",
    "bad_code": "bad_code",
    "duplicate": "duplicate",
}


def _check_value(name: str, value: Any) -> str | None:
    """Why this JSON value cannot be the setting, or None. A number is not taken for yes or no."""
    if name not in SETTING_NAMES:
        return "unknown"
    if isinstance(value, list):
        value = tuple(value)
    try:
        TenantSettings.model_validate({name: value}, strict=True)
    except ValidationError as error:
        return _REASONS.get(error.errors()[0]["type"], "wrong_type")
    return None


def _same(one: Any, other: Any) -> bool:
    # In Python 1 == True.
    return type(one) is type(other) and one == other


def change_settings(
    engine: Engine,
    tenant_id: uuid.UUID,
    values: Mapping[str, Any],
    *,
    expected: Mapping[str, Any] | None = None,
    actor: Actor,
) -> list[ChangedSetting] | Refusal:
    """Change settings, all of them or none, and return those that really changed.

    The values are as in JSON. expected is what the caller saw, if they must not overwrite a
    change made since. A setting that already has the new value is left alone and not audited,
    whatever was expected: a request whose reply was lost can be sent again.
    """
    for name, value in values.items():
        reason = _check_value(name, value)
        if reason is not None:
            return replace(SETTING_INVALID, details={"setting": name, "reason": reason})

    with tenant_session(tenant_id, engine=engine) as session:
        # Held until the end, so changes to one client wait for each other. FOR NO KEY UPDATE, as
        # PostgreSQL calls it, leaves room for the foreign keys of what the gate writes. A plain
        # FOR UPDATE would not: a check-in holds the audit chain while it needs this row, and
        # this function takes them the other way round.
        tenant = session.scalars(
            select(Tenant).where(Tenant.id == tenant_id).with_for_update(key_share=True)
        ).one()
        current = TenantSettings.model_validate(tenant.settings).model_dump(mode="json")
        changed = [
            ChangedSetting(name, current[name], values[name])
            for name in SETTING_NAMES
            if name in values and not _same(current[name], values[name])
        ]
        for change in changed:
            if expected is not None and not _same(change.old, expected.get(change.name)):
                details = {"setting": change.name, "current_value": change.old}
                return replace(SETTING_CHANGED, details=details)
        if changed:
            tenant.settings = {**tenant.settings, **{c.name: c.new for c in changed}}
            session.flush()
        for change in changed:
            append_event(
                session,
                tenant_id=tenant_id,
                actor_type=actor.type,
                actor_id=actor.id,
                action="settings.changed",
                entity_type="tenant",
                entity_id=tenant_id,
                payload={
                    "setting": change.name,
                    "old_value": _audit_value(change.old),
                    "new_value": _audit_value(change.new),
                },
            )
        return changed


def set_setting(engine: Engine, tenant_id: uuid.UUID, name: str, typed: str) -> tuple[Any, Any]:
    """Change one setting from typed text, for app.cli, and return its old and new value.

    Raises ValueError. Overwrites whatever is there.
    """
    if name not in SETTING_NAMES:
        raise ValueError(f"unknown setting; use one of {', '.join(SETTING_NAMES)}")
    value: Any = typed.strip()
    if name == "allowed_country_codes":
        value = [code.strip() for code in value.split(",")]
    try:
        # Reads "true" and "45". change_settings then checks the value like any other.
        value = TenantSettings.model_validate({name: value}).model_dump(mode="json")[name]
    except ValidationError:
        raise ValueError(f"not a valid value for {name}") from None
    changed = change_settings(engine, tenant_id, {name: value}, actor=SYSTEM)
    if isinstance(changed, Refusal):
        raise ValueError(f"not a valid value for {name}")
    return (changed[0].old, changed[0].new) if changed else (value, value)
