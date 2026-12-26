"""Row-level security, grants, the link function, and other tenants and sites."""

import uuid

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError, ProgrammingError

from app.db import resolve_link_tenant, tenant_session
from app.security import token_hash
from tests.approval import Approval
from tests.entry import Entry, outcome
from tests.helpers import TenantRef
from tests.test_visit_isolation import _columns, foreign

__all__ = ["foreign"]

TABLES = ("visit_approvals", "approval_links")
UPDATABLE = {
    "visit_approvals": {"state", "approve_from", "note", "decided_at", "expires_at"},
    "approval_links": {"replaced_at", "used_at", "sms_status", "sms_provider"},
}


@pytest.fixture
def approval(entry: Entry) -> Approval:
    """With one request, so that both tables have a row."""
    approval = Approval.begin(entry)
    approval.ask()
    return approval


@pytest.mark.parametrize("table", TABLES)
def test_other_tenant_and_no_tenant_see_nothing(
    approval: Approval, tenant_b: TenantRef, table: str
) -> None:
    count = f"SELECT count(*) FROM {table}"  # noqa: S608
    engine = approval.world.app_engine
    assert approval.world.rows(count)[0][0] == 1
    with tenant_session(tenant_b.tenant_id, engine=engine) as session:
        assert session.execute(text(count)).scalar_one() == 0
    with engine.connect() as conn:
        assert conn.execute(text(count)).scalar_one() == 0


@pytest.mark.parametrize("table", TABLES)
def test_rls_is_forced_and_grants_are_narrow(approval: Approval, table: str) -> None:
    world = approval.world
    flags = world.rows(
        "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = :t", t=table
    )
    assert tuple(flags[0]) == (True, True)
    with pytest.raises(ProgrammingError, match="permission denied"):
        world.rows(f"DELETE FROM {table} RETURNING id")  # noqa: S608
    allowed = {
        column
        for column in _columns(world, table)
        if world.rows(
            "SELECT has_column_privilege('visitorpass_app', :t, :c, 'UPDATE')", t=table, c=column
        )[0][0]
    }
    assert allowed == UPDATABLE[table]


@pytest.mark.parametrize("table", TABLES)
def test_cannot_insert_for_another_tenant(
    approval: Approval, tenant_b: TenantRef, table: str
) -> None:
    names = ", ".join(c for c in _columns(approval.world, table) if c not in ("id", "tenant_id"))
    with pytest.raises(ProgrammingError, match="row-level security"):
        approval.world.rows(
            f"INSERT INTO {table} (tenant_id, {names}) "  # noqa: S608
            f"SELECT :b, {names} FROM {table} RETURNING id",
            b=tenant_b.tenant_id,
        )


def test_every_reference_starts_with_the_tenant(approval: Approval) -> None:
    rows = approval.world.rows(
        "SELECT conname, pg_get_constraintdef(oid) AS definition FROM pg_constraint "
        "WHERE contype = 'f' AND (conrelid::regclass::text = ANY(:tables) "
        "OR conname = 'hosts_site_fkey')",
        tables=list(TABLES),
    )
    assert len(rows) == 8
    for row in rows:
        assert row.definition.startswith(
            ("FOREIGN KEY (tenant_id, ", "FOREIGN KEY (tenant_id) REFERENCES tenants(id)")
        ), row.conname


def test_the_owner_policy_does_not_open_links_to_the_app_role(
    approval: Approval, foreign: Entry, tenant_b: TenantRef
) -> None:
    """The policy behind tenant_id_for_link lets the owner see every link, and only the owner."""
    policies = approval.world.rows(
        "SELECT policyname, roles::text, cmd FROM pg_policies WHERE tablename = 'approval_links'"
    )
    assert {tuple(p) for p in policies} == {
        ("approval_links_tenant_isolation", "{public}", "ALL"),
        ("approval_links_owner_lookup", "{visitorpass_owner}", "SELECT"),
    }
    engine = approval.world.app_engine
    theirs = token_hash(approval.sms.token)
    for query in (
        "SELECT count(*) FROM approval_links",
        "SELECT count(*) FROM approval_links WHERE token_hash = :hash",
        "SELECT count(*) FROM approval_links WHERE tenant_id <> :b",
    ):
        params = {"hash": theirs, "b": tenant_b.tenant_id}
        used = {k: v for k, v in params.items() if f":{k}" in query}
        with tenant_session(tenant_b.tenant_id, engine=engine) as session:
            assert session.execute(text(query), used).scalar_one() == 0
    with tenant_session(tenant_b.tenant_id, engine=engine) as session:
        changed = session.execute(
            text("UPDATE approval_links SET replaced_at = now() RETURNING id")
        ).all()
        assert changed == []
    assert approval.view().status_code == 200


def test_the_link_function(approval: Approval) -> None:
    world, hashed = approval.world, token_hash(approval.sms.token)
    assert resolve_link_tenant(hashed, engine=world.app_engine) == world.tenant_id
    assert resolve_link_tenant(token_hash("x"), engine=world.app_engine) is None
    world.as_owner("UPDATE tenants SET status = 'suspended'")
    assert resolve_link_tenant(hashed, engine=world.app_engine) is None


def test_the_link_function_is_locked_down(owner_engine: Engine) -> None:
    with owner_engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT prosecdef, proconfig, prorettype::regtype::text AS returns, proretset, "
                "ARRAY(SELECT grantee::regrole::text FROM aclexplode(proacl) "
                "WHERE grantee <> proowner) AS grantees "
                "FROM pg_proc WHERE proname = 'tenant_id_for_link'"
            )
        ).one()
    assert row.prosecdef is True
    assert row.proconfig == ["search_path=pg_catalog, pg_temp"]
    assert (row.returns, row.proretset) == ("uuid", False)
    assert row.grantees == ["visitorpass_app"]


def test_another_tenant_or_site_cannot_see_or_resend(approval: Approval, foreign: Entry) -> None:
    visit_id = approval.listed()[0]
    approval.a_minute_later()
    for entry in (foreign, Entry.at_another_site(approval.world)):
        other = Approval(entry, approval.host_id, approval.sms)
        assert other.listed() == []
        path = f"/visits/{visit_id}/approval"
        assert outcome(approval.world.get(path, entry.token)) == (404, "visit_not_found")
        assert outcome(other.resend(visit_id)) == (404, "visit_not_found")
    assert approval.world.post("/hosts/search", {}, foreign.token).json()["hosts"] == []
    assert outcome(foreign.visit(host_id=approval.host_id)) == (404, "host_not_found")
    assert approval.view().status_code == 200


def test_the_guard_endpoints_need_a_guard(approval: Approval) -> None:
    visit_id = approval.listed()[0]
    for path in ("/visits/approvals", f"/visits/{visit_id}/approval"):
        assert outcome(approval.world.get(path)) == (401, "not_authenticated")
        assert outcome(approval.world.get(path, approval.world.admin_token())) == (403, "forbidden")
    # The host's token is no sign-in.
    token = approval.sms.token
    assert outcome(approval.world.get("/visits/approvals", token)) == (401, "not_authenticated")


def test_a_request_cannot_reference_another_tenants_row(approval: Approval, foreign: Entry) -> None:
    theirs = foreign.visit().json()["id"]
    with pytest.raises(IntegrityError, match="visit_approvals_visit_fkey"):
        approval.world.rows(
            "INSERT INTO visit_approvals (tenant_id, visit_id, host_id, state, expires_at) "
            "SELECT tenant_id, :theirs, host_id, 'pending', now() FROM visit_approvals "
            "RETURNING id",
            theirs=uuid.UUID(theirs),
        )
