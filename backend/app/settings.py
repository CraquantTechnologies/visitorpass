"""Application settings, read from environment variables only."""

import os
from functools import lru_cache
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, SecretStr, model_validator

# Marks the example secrets in .env.example, which are public.
PLACEHOLDER_PREFIX = "placeholder-"

Secret = Annotated[SecretStr, Field(min_length=32)]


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
    sms_backend: Literal["console"] = "console"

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

    @model_validator(mode="after")
    def _check_secrets_and_sms(self) -> Self:
        secrets = (self.jwt_secret.get_secret_value(), self.otp_hmac_key.get_secret_value())
        if secrets[0] == secrets[1]:
            raise ValueError("JWT_SECRET and OTP_HMAC_KEY must be different")
        if self.app_env != "local":
            if any(s.startswith(PLACEHOLDER_PREFIX) for s in secrets):
                raise ValueError("the placeholder secrets are allowed only with APP_ENV=local")
            if self.sms_backend == "console":
                raise ValueError("SMS_BACKEND=console is allowed only with APP_ENV=local")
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
