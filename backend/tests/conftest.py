"""Test database setup.

Creates a fresh database (default: the main database name plus "_test") as the owner role,
migrates it, and gives tests two engines: the restricted app role, which every isolation and
audit test runs as, and the owner role, used only to provision tenants and to tamper.
"""

import os
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import URL, Engine, create_engine, make_url, text

from alembic import command
from app.main import app
from app.providers.photos_local import LocalPhotoStore
from app.routes.deps import db_engine, photo_store, sms_provider
from app.services import provisioning
from tests.entry import Entry
from tests.helpers import FakeSms, TenantRef, World, add_guard, create_tenant

# Never the developer's own key, whatever .env holds.
os.environ["ADMIN_AUTH_KEY"] = "tests-only-admin-auth-key-" + "x" * 16

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _required_url(name: str) -> URL:
    value = os.environ.get(name)
    if not value:
        pytest.exit(f"{name} is not set; run the tests with `make test`", returncode=2)
    return make_url(value)


@dataclass(frozen=True)
class DatabaseUrls:
    owner_url: URL
    app_url: URL


@pytest.fixture(scope="session")
def test_database() -> DatabaseUrls:
    owner_main = _required_url("MIGRATION_DATABASE_URL")
    app_main = _required_url("DATABASE_URL")
    name = os.environ.get("TEST_DATABASE_NAME") or f"{owner_main.database}_test"
    # The database is dropped and recreated below, so never touch one not meant for tests.
    if not name.endswith("_test"):
        pytest.exit(f"refusing to use database {name!r}: its name must end in _test", 2)
    urls = fresh_database(owner_main, app_main, name)
    command.upgrade(alembic_config(urls.owner_url), "head")
    return urls


def alembic_config(owner_url: URL) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.attributes["database_url"] = owner_url.render_as_string(hide_password=False)
    return config


def fresh_database(owner_main: URL, app_main: URL, name: str) -> DatabaseUrls:
    """Drop and create a database for tests. It has no tables yet."""
    if not name.endswith("_test"):
        raise ValueError(f"refusing to drop database {name!r}")
    owner_url = owner_main.set(database=name)
    admin = create_engine(owner_main, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    admin.dispose()

    # Same database and schema privileges as docker/db-init/01-roles.sh gives the main one.
    setup = create_engine(owner_url, isolation_level="AUTOCOMMIT")
    with setup.connect() as conn:
        conn.execute(text(f'REVOKE ALL ON DATABASE "{name}" FROM PUBLIC'))
        conn.execute(text(f'GRANT CONNECT, TEMPORARY ON DATABASE "{name}" TO visitorpass_app'))
        conn.execute(text("REVOKE CREATE ON SCHEMA public FROM PUBLIC"))
        conn.execute(text("GRANT USAGE ON SCHEMA public TO visitorpass_app"))
    setup.dispose()
    return DatabaseUrls(owner_url=owner_url, app_url=app_main.set(database=name))


@pytest.fixture(scope="session")
def app_engine(test_database: DatabaseUrls) -> Iterator[Engine]:
    engine = create_engine(test_database.app_url, pool_size=10)
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def owner_engine(test_database: DatabaseUrls) -> Iterator[Engine]:
    engine = create_engine(test_database.owner_url)
    yield engine
    engine.dispose()


@pytest.fixture
def tenant_a(owner_engine: Engine) -> TenantRef:
    return create_tenant(owner_engine, "Tenant A")


@pytest.fixture
def tenant_b(owner_engine: Engine) -> TenantRef:
    return create_tenant(owner_engine, "Tenant B")


@pytest.fixture
def world(app_engine: Engine, owner_engine: Engine, tmp_path: Path) -> Iterator[World]:
    code = f"w-{uuid.uuid4().hex[:12]}"
    tenant_id = provisioning.create_tenant(owner_engine, code=code, name="World")
    site_id = provisioning.create_site(owner_engine, tenant_id, name="Plant")
    gates = [
        provisioning.create_gate(owner_engine, tenant_id, site_id=site_id, name=name)
        for name in ("Main gate", "Back gate")
    ]
    admin = provisioning.create_user(
        owner_engine,
        tenant_id,
        role="admin",
        user_code="admin",
        name="Test Admin",
        site_id=None,
        mobile=None,
    )
    sms = FakeSms()
    app.dependency_overrides[db_engine] = lambda: app_engine
    app.dependency_overrides[sms_provider] = lambda: sms
    app.dependency_overrides[photo_store] = lambda: LocalPhotoStore(tmp_path / "photos")
    with TestClient(app) as client:
        yield World(
            client=client,
            sms=sms,
            app_engine=app_engine,
            owner_engine=owner_engine,
            tenant_id=tenant_id,
            tenant_code=code,
            site_id=site_id,
            gate_id=gates[0],
            other_gate_id=gates[1],
            guard=add_guard(owner_engine, tenant_id, site_id),
            admin_id=admin.id,
        )
    app.dependency_overrides.clear()


@pytest.fixture
def scratch_database(test_database: DatabaseUrls) -> Iterator[DatabaseUrls]:
    """An empty database for testing migrations, dropped afterwards."""
    name = f"m{uuid.uuid4().hex[:12]}_test"
    urls = fresh_database(test_database.owner_url, test_database.app_url, name)
    yield urls
    admin = create_engine(test_database.owner_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    admin.dispose()


@pytest.fixture
def entry(world: World) -> Entry:
    """The world's guard, signed in with an open shift at the main gate."""
    return Entry.begin(world)
