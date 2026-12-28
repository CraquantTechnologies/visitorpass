"""Application settings, read from environment variables only."""

import os
import re
from functools import lru_cache
from pathlib import Path
from string import Formatter
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    PositiveInt,
    SecretStr,
    model_validator,
)

# Marks the example secrets in .env.example, which are public.
PLACEHOLDER_PREFIX = "placeholder-"

Secret = Annotated[SecretStr, Field(min_length=32)]


def _header_value(value: SecretStr) -> SecretStr:
    # Anything else would fail only at the first SMS, with the key in the error.
    if not re.fullmatch(r"[!-~]+", value.get_secret_value()):
        raise ValueError("must be plain characters without spaces")
    return value


def placeholders(text: str) -> tuple[str, ...]:
    """The names in {brackets} in a message text, in order. Raises ValueError."""
    return tuple(name for _, name, _, _ in Formatter().parse(text) if name is not None)


ApiKey = Annotated[SecretStr, AfterValidator(_header_value)]
SenderId = Annotated[str, Field(pattern=r"^[A-Za-z0-9]{3,11}$")]
TemplateId = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]


class Settings(BaseModel):
    # A failed check must not print the value it failed on.
    model_config = ConfigDict(hide_input_in_errors=True)

    app_env: str
    # Restricted role used by the backend; subject to row-level security.
    database_url: SecretStr
    # Schema owner, used only by Alembic, app.cli and the test setup. The API does not need it.
    migration_database_url: SecretStr | None = None

    # Signs access, refresh and pending tokens. No default on purpose.
    jwt_secret: Secret
    # Keys the HMAC of OTPs and backup codes. No default on purpose.
    otp_hmac_key: Secret
    # Admins' authenticator secrets are computed from it, and it keys the HMAC of their recovery
    # codes (docs/decisions/0013). Changing it makes every admin set up again. No default.
    admin_auth_key: Secret

    # SMS. The fallback is tried when the primary fails. Keys and IDs come from the provider.
    sms_backend: Literal["console", "msg91", "fast2sms"] = "console"
    sms_fallback_backend: Literal["msg91", "fast2sms"] | None = None
    msg91_auth_key: ApiKey | None = None
    # Sent only if it is set.
    msg91_sender_id: SenderId | None = None
    msg91_template_otp_entry: TemplateId | None = None
    msg91_template_approval_request: TemplateId | None = None
    fast2sms_api_key: ApiKey | None = None
    fast2sms_sender_id: SenderId | None = None
    fast2sms_message_otp_entry: PositiveInt | None = None
    fast2sms_message_approval_request: PositiveInt | None = None
    # Must match the approved DLT texts. The providers send their own copy; from these the
    # console prints, and Fast2SMS takes the order of the values.
    sms_text_otp_entry: str = "Your VisitorPass code is {code}. Do not share it."
    sms_text_approval_request: str = (
        "A visitor is waiting for you at {site}. Approve or reject: {link}"
    )

    # Guard sign-in (docs/decisions/0007)
    pending_token_minutes: PositiveInt = 5
    access_token_minutes: PositiveInt = 15
    session_hours: PositiveInt = 6
    refresh_grace_seconds: int = Field(default=30, ge=0)
    pin_max_attempts: PositiveInt = 5
    lockout_minutes: PositiveInt = 15
    otp_ttl_minutes: PositiveInt = 5
    otp_max_attempts: PositiveInt = 3
    otp_sends_per_mobile_per_hour: PositiveInt = 5
    otp_sends_per_device_per_hour: PositiveInt = 10
    backup_code_ttl_minutes: PositiveInt = 60

    # Admin sign-in (docs/decisions/0013). The lockout numbers above apply to admins too.
    admin_pending_token_minutes: PositiveInt = 10
    admin_session_hours: PositiveInt = 8
    admin_idle_minutes: PositiveInt = 30
    # Wrong codes since the last completed sign-in, before only the operator can unlock.
    admin_max_code_failures: PositiveInt = 20
    temporary_password_hours: PositiveInt = 72

    # Visitor entry (docs/decisions/0009). Visitor OTPs have their own send limits, so a busy
    # gate cannot stop guards from signing in.
    visitor_otp_sends_per_mobile_per_hour: PositiveInt = 5
    visitor_otp_sends_per_device_per_hour: PositiveInt = 60
    visitor_otp_token_minutes: PositiveInt = 15
    override_after_sends: PositiveInt = 2
    override_after_seconds: PositiveInt = 60
    photo_backend: Literal["local"] = "local"
    # Relative to the folder the backend runs in.
    photo_dir: Path = Path("var/photos")
    photo_ttl_minutes: PositiveInt = 60
    idempotency_ttl_hours: PositiveInt = 24

    # Host approval. The page a host opens; the token follows it after a #.
    approval_link_base_url: str = "http://localhost:5173/a"
    approval_resend_after_seconds: PositiveInt = 60
    approval_links_per_visit: PositiveInt = 5
    # A flood of links to one person, whoever sends them.
    approval_links_per_host_per_hour: PositiveInt = 30

    # The admin's days, screens and CSV times (docs/decisions/0014). 330 is India, UTC+5:30.
    display_utc_offset_minutes: int = Field(default=330, ge=-720, le=840)

    @model_validator(mode="after")
    def _check_secrets_and_backends(self) -> Self:
        secrets = [
            key.get_secret_value()
            for key in (self.jwt_secret, self.otp_hmac_key, self.admin_auth_key)
        ]
        if len(set(secrets)) < len(secrets):
            raise ValueError("JWT_SECRET, OTP_HMAC_KEY and ADMIN_AUTH_KEY must be different")
        if self.app_env != "local":
            if any(s.startswith(PLACEHOLDER_PREFIX) for s in secrets):
                raise ValueError("the placeholder secrets are allowed only with APP_ENV=local")
            if self.sms_backend == "console":
                raise ValueError("SMS_BACKEND=console is allowed only with APP_ENV=local")
            if self.photo_backend == "local":
                raise ValueError("PHOTO_BACKEND=local is allowed only with APP_ENV=local")
            if not self.approval_link_base_url.startswith("https://"):
                raise ValueError("APPROVAL_LINK_BASE_URL must start with https://")
        if any(c in self.approval_link_base_url for c in "#? "):
            raise ValueError("APPROVAL_LINK_BASE_URL must be a plain address")
        return self

    @model_validator(mode="after")
    def _check_sms(self) -> Self:
        needed = {
            "msg91": (
                "msg91_auth_key",
                "msg91_template_otp_entry",
                "msg91_template_approval_request",
            ),
            "fast2sms": (
                "fast2sms_api_key",
                "fast2sms_sender_id",
                "fast2sms_message_otp_entry",
                "fast2sms_message_approval_request",
            ),
        }
        fallback = self.sms_fallback_backend
        if fallback is not None and self.sms_backend in ("console", fallback):
            raise ValueError("SMS_FALLBACK_BACKEND needs another real provider in SMS_BACKEND")
        for backend in (self.sms_backend, fallback):
            missing = [n.upper() for n in needed.get(backend or "", ()) if getattr(self, n) is None]
            if missing:
                raise ValueError(f"{backend} also needs {', '.join(missing)}")
        for name, expected in (
            ("sms_text_otp_entry", ["code"]),
            ("sms_text_approval_request", ["link", "site"]),
        ):
            if sorted(placeholders(getattr(self, name))) != expected:
                wanted = " and ".join(f"{{{e}}}" for e in expected)
                raise ValueError(f"{name.upper()} must hold {wanted} once each, and no other")
        return self


@lru_cache
def get_settings() -> Settings:
    """Read settings once. Raises a validation error if a variable is missing."""
    values = {
        name: os.environ[name.upper()]
        for name in Settings.model_fields
        if name.upper() in os.environ
    }
    return Settings.model_validate(values)
