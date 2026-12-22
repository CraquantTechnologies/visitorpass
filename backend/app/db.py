"""Database access. All tenant data goes through tenant_session (docs/decisions/0006)."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session

from app.settings import get_settings


@lru_cache
def get_engine() -> Engine:
    """Engine for the restricted app role (DATABASE_URL), created on first use."""
    url = get_settings().database_url.get_secret_value()
    return create_engine(url, pool_pre_ping=True)


@contextmanager
def tenant_session(tenant_id: uuid.UUID, *, engine: Engine | None = None) -> Iterator[Session]:
    """Open one transaction with app.tenant_id set for it, then commit, or roll back on error.

    The setting is transaction-local (set_config(..., true) is SET LOCAL), so it ends with the
    transaction and never leaks to the next user of the pooled connection. Row-level security
    reads it; without it every tenant table returns no rows.
    """
    if not isinstance(tenant_id, uuid.UUID):
        raise TypeError("tenant_id must be a uuid.UUID")
    with Session(engine or get_engine()) as session, session.begin():
        session.execute(
            text("SELECT set_config('app.tenant_id', :tenant_id, true)"),
            {"tenant_id": str(tenant_id)},
        )
        yield session
