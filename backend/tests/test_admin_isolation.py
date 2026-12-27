"""Tenants and grants for the admin sign-in tables."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, ProgrammingError

from app.db import tenant_session
from app.services import provisioning
from tests.admin import Admin, outcome
from tests.helpers import TenantRef, World

TABLES = ("admin_credentials", "admin_recovery_codes")


@pytest.fixture
def admin(world: World) -> Admin:
    return Admin.enrolled(world)


@pytest.mark.parametrize("table", TABLES)
def test_other_tenant_and_no_tenant_see_nothing(
    world: World, admin: Admin, tenant_b: TenantRef, table: str
) -> None:
    count = f"SELECT count(*) FROM {table}"  # noqa: S608
    assert world.rows(count)[0][0] >= 1
    with tenant_session(tenant_b.tenant_id, engine=world.app_engine) as session:
        assert session.execute(text(count)).scalar_one() == 0
    with world.app_engine.connect() as conn:
        assert conn.execute(text(count)).scalar_one() == 0


@pytest.mark.parametrize("table", TABLES)
def test_rls_is_forced_and_rows_stay(world: World, admin: Admin, table: str) -> None:
    flags = world.rows(
        "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = :t", t=table
    )
    assert tuple(flags[0]) == (True, True)
    for sql in (
        f"DELETE FROM {table} RETURNING id",  # noqa: S608
        f"UPDATE {table} SET tenant_id = tenant_id RETURNING id",  # noqa: S608
        f"UPDATE {table} SET user_id = user_id RETURNING id",  # noqa: S608
    ):
        with pytest.raises(ProgrammingError, match="permission denied"):
            world.rows(sql)


def test_the_api_cannot_make_an_admin(world: World) -> None:
    """The app role cannot give anybody credentials, whatever a bug in the API does."""
    with pytest.raises(ProgrammingError, match="permission denied"):
        world.rows(
            "INSERT INTO admin_credentials (tenant_id, user_id, password_hash, password_set_at) "
            "VALUES (:t, :u, 'x', now()) RETURNING id",
            t=world.tenant_id,
            u=world.guard.user_id,
        )


def test_rows_cannot_cross_tenants(world: World, admin: Admin, tenant_b: TenantRef) -> None:
    insert = (
        "INSERT INTO admin_recovery_codes (tenant_id, user_id, code_hash) "
        "VALUES (:t, :u, decode(repeat('00', 32), 'hex')) RETURNING id"
    )
    with pytest.raises(ProgrammingError, match="row-level security"):
        world.rows(insert, t=tenant_b.tenant_id, u=world.admin_id)
    with (
        pytest.raises(IntegrityError, match="admin_recovery_codes_user_fkey"),
        tenant_session(tenant_b.tenant_id, engine=world.app_engine) as session,
    ):
        session.execute(text(insert), {"t": tenant_b.tenant_id, "u": world.admin_id})


def test_two_clients_with_the_same_login(world: World, admin: Admin) -> None:
    """Their passwords, codes and sessions have nothing to do with each other."""
    code = f"o-{world.tenant_code[2:]}"
    other_id = provisioning.create_tenant(world.owner_engine, code=code, name="Other")
    made = provisioning.create_user(
        world.owner_engine,
        other_id,
        role="admin",
        user_code="admin",
        name="Other Admin",
        site_id=None,
        mobile=None,
    )
    assert made.temporary_password is not None
    assert outcome(admin.login(tenant_code=code)) == (401, "invalid_credentials")
    assert outcome(admin.login(made.temporary_password)) == (401, "invalid_credentials")
    assert admin.login(made.temporary_password, tenant_code=code).status_code == 200

    tokens = admin.sign_in()
    assert admin.me(tokens["access_token"]).json()["tenant_name"] == "World"
