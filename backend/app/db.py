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
    # hide_parameters keeps mobiles and hashes out of database error messages.
    return create_engine(url, pool_pre_ping=True, hide_parameters=True)


def resolve_tenant_code(code: str, *, engine: Engine | None = None) -> uuid.UUID | None:
    """Turn an active tenant's code into its id, or None (docs/decisions/0007).

    At login there is no tenant yet, so this and resolve_link_tenant are the only reads
    outside tenant_session. The database function returns the id and nothing else.
    """
    with (engine or get_engine()).begin() as conn:
        tenant_id = conn.execute(
            text("SELECT tenant_id_for_code(:code)"), {"code": code}
        ).scalar_one()
    return tenant_id if isinstance(tenant_id, uuid.UUID) else None


def resolve_link_tenant(token_hash: bytes, *, engine: Engine | None = None) -> uuid.UUID | None:
    """Turn the hash of a host's link into the id of its active tenant, or None.

    A host has no login, so the link is all there is. Replaced, used and expired links are
    found too; app.services.approvals refuses them.
    """
    with (engine or get_engine()).begin() as conn:
        tenant_id = conn.execute(
            text("SELECT tenant_id_for_link(:hash)"), {"hash": token_hash}
        ).scalar_one()
    return tenant_id if isinstance(tenant_id, uuid.UUID) else None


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
