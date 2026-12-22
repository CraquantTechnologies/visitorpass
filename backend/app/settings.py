"""Application settings, read from environment variables only."""

import os
from functools import lru_cache

from pydantic import BaseModel, SecretStr


class Settings(BaseModel):
    app_env: str
    # Restricted role used by the backend; subject to row-level security.
    database_url: SecretStr
    # Schema owner, used only by Alembic and the test setup. The running API does not need it.
    migration_database_url: SecretStr | None = None


@lru_cache
def get_settings() -> Settings:
    """Read settings once. Raises a validation error if a variable is missing."""
    values = {
        name: os.environ[name.upper()]
        for name in Settings.model_fields
        if name.upper() in os.environ
    }
    return Settings.model_validate(values)
