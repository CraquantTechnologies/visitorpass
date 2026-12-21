"""Application settings, read from environment variables only."""

import os
from functools import lru_cache

from pydantic import BaseModel, SecretStr


class Settings(BaseModel):
    app_env: str
    database_url: SecretStr


@lru_cache
def get_settings() -> Settings:
    """Read settings once. Raises a validation error if a variable is missing."""
    values = {
        name: os.environ[name.upper()]
        for name in Settings.model_fields
        if name.upper() in os.environ
    }
    return Settings.model_validate(values)
