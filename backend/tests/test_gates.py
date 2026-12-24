"""GET /gates: the gates a guard may start a shift at, and nothing else."""

import uuid

import pytest
from sqlalchemy import Engine

from app.services import provisioning
from tests.helpers import World


def _names(world: World, token: str) -> list[str]:
    response = world.get("/gates", token)
    assert response.status_code == 200, response.text
    return [gate["name"] for gate in response.json()]


def test_lists_the_sites_active_gates_with_id_and_name_only(world: World) -> None:
    token = world.sign_in()["access_token"]
    response = world.get("/gates", token)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == [
        {"id": str(world.other_gate_id), "name": "Back gate"},
        {"id": str(world.gate_id), "name": "Main gate"},
    ]


def test_every_listed_gate_can_start_a_shift(world: World) -> None:
    token = world.sign_in()["access_token"]
    for gate in world.get("/gates", token).json():
        assert world.post("/shifts/start", {"gate_id": gate["id"]}, token).status_code == 200
        assert world.post("/shifts/end", token=token).status_code == 200


def test_a_disabled_gate_is_hidden(world: World) -> None:
    token = world.sign_in()["access_token"]
    world.as_owner("UPDATE gates SET status = 'inactive' WHERE id = :g", g=world.gate_id)
    assert _names(world, token) == ["Back gate"]


def test_a_disabled_site_has_no_gates(world: World) -> None:
    token = world.sign_in()["access_token"]
    world.as_owner("UPDATE sites SET status = 'inactive' WHERE id = :s", s=world.site_id)
    assert _names(world, token) == []


def test_another_sites_gates_are_hidden(world: World) -> None:
    site = provisioning.create_site(world.owner_engine, world.tenant_id, name="Other plant")
    provisioning.create_gate(world.owner_engine, world.tenant_id, site_id=site, name="Far gate")
    assert _names(world, world.sign_in()["access_token"]) == ["Back gate", "Main gate"]


def test_another_tenants_gates_are_hidden(world: World, owner_engine: Engine) -> None:
    code = f"x-{uuid.uuid4().hex[:12]}"
    other = provisioning.create_tenant(owner_engine, code=code, name="Other tenant")
    site = provisioning.create_site(owner_engine, other, name="Plant")
    provisioning.create_gate(owner_engine, other, site_id=site, name="Foreign gate")
    assert _names(world, world.sign_in()["access_token"]) == ["Back gate", "Main gate"]


@pytest.mark.parametrize("path", ["/gates", "/me"])
def test_only_a_full_guard_token_is_accepted(world: World, path: str) -> None:
    pending = world.pending()
    new_guard = world.sign_in(world.add_guard(settled=False))
    assert new_guard["must_change_pin"] is True
    cases = [
        (None, 401, "not_authenticated"),
        (pending, 401, "not_authenticated"),
        (new_guard["refresh_token"], 401, "not_authenticated"),
        (new_guard["access_token"], 403, "pin_change_required"),
        (world.admin_token(), 403, "forbidden"),
    ]
    for token, status, code in cases:
        response = world.get(path, token)
        assert (response.status_code, response.json()["code"]) == (status, code)


@pytest.mark.parametrize("path", ["/gates", "/me"])
def test_reading_writes_no_audit_rows(world: World, path: str) -> None:
    token = world.sign_in()["access_token"]
    before = world.actions()
    assert world.get(path, token).status_code == 200
    assert world.actions() == before
