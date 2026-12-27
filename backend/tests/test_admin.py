"""Admin endpoints: roles, tenants and the device list."""

import uuid

import pytest

from app.services import provisioning
from tests.helpers import TenantRef, World, open_admin_session


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/admin/users/{id}/backup-code"),
        ("POST", "/admin/users/{id}/reset-pin"),
        ("GET", "/admin/devices"),
        ("POST", "/admin/devices/{id}/revoke"),
    ],
)
def test_admin_endpoints_need_an_admin(world: World, method: str, path: str) -> None:
    url = f"/api/v1{path.format(id=world.guard.user_id)}"
    assert world.client.request(method, url).status_code == 401
    guard_token = world.sign_in()["access_token"]
    headers = {"Authorization": f"Bearer {guard_token}"}
    response = world.client.request(method, url, headers=headers)
    assert (response.status_code, response.json()["code"]) == (403, "forbidden")


def test_guard_endpoints_refuse_an_admin(world: World) -> None:
    response = world.post(
        "/shifts/start", {"gate_id": str(world.gate_id)}, token=world.admin_token()
    )
    assert response.status_code == 403


def test_admin_cannot_reach_another_tenant(world: World, tenant_b: TenantRef) -> None:
    world.sign_in()
    device_id = world.rows("SELECT id FROM guard_devices")[0].id
    admin_b = provisioning.create_user(
        world.owner_engine,
        tenant_b.tenant_id,
        role="admin",
        user_code="admin",
        name="B",
        site_id=None,
        mobile=None,
    )
    token = open_admin_session(world.app_engine, tenant_b.tenant_id, admin_b.id)
    user = f"/admin/users/{world.guard.user_id}"
    assert world.post(f"{user}/reset-pin", token=token).status_code == 404
    assert world.post(f"{user}/backup-code", token=token).status_code == 404
    assert world.post(f"/admin/devices/{device_id}/revoke", token=token).status_code == 404
    assert world.get("/admin/devices", token).json() == {"items": [], "next_cursor": None}


def test_codes_are_only_for_guards(world: World) -> None:
    for action in ("reset-pin", "backup-code"):
        path = f"/admin/users/{world.admin_id}/{action}"
        response = world.post(path, token=world.admin_token())
        assert (response.status_code, response.json()["code"]) == (404, "user_not_found")


def test_device_list_pages(world: World) -> None:
    for _ in range(3):
        world.sign_in(device=uuid.uuid4())
    token = world.admin_token()
    first = world.get("/admin/devices?limit=2", token).json()
    assert len(first["items"]) == 2
    assert first["items"][0]["user_code"] == world.guard.user_code
    second = world.get(f"/admin/devices?limit=2&cursor={first['next_cursor']}", token).json()
    assert len(second["items"]) == 1
    assert second["next_cursor"] is None
    assert len({d["id"] for d in first["items"] + second["items"]}) == 3
