"""Every endpoint of the API checks a role, or is on the short list of open ones.

A new endpoint fails here until it asks for a guard or an admin. Add one to OPEN only if it
really needs no sign-in.
"""

import re
import uuid
from collections.abc import Iterator

from fastapi import APIRouter
from fastapi.routing import APIRoute

from app.main import API_PREFIX, app
from tests.helpers import World

OPEN = {
    ("GET", "/healthz"),
    *(
        ("POST", f"{API_PREFIX}{path}")
        for path in (
            "/auth/login",
            "/auth/otp/send",
            "/auth/otp/verify",
            "/auth/refresh",
            "/admin/auth/login",
            "/admin/auth/password",
            "/admin/auth/totp/start",
            "/admin/auth/totp/confirm",
            "/admin/auth/totp/finish",
            "/admin/auth/verify",
            "/admin/auth/refresh",
            "/approval-link/view",
            "/approval-link/decide",
        )
    ),
}


def _endpoints() -> list[tuple[str, str]]:
    return [
        (method.upper(), path)
        for path, methods in app.openapi()["paths"].items()
        for method in methods
    ]


def _routes(router: APIRouter) -> Iterator[APIRoute]:
    for route in router.routes:
        if isinstance(route, APIRoute):
            yield route
        elif isinstance(inner := getattr(route, "original_router", None), APIRouter):
            yield from _routes(inner)


def test_the_list_holds_every_route() -> None:
    """The API docs give the list below, so an endpoint hidden from them must not slip by."""
    routes = list(_routes(app.router))
    assert all(route.include_in_schema for route in routes)
    assert sum(len(route.methods or ()) for route in routes) == len(_endpoints())
    assert set(_endpoints()) >= OPEN


def test_every_endpoint_refuses_the_other_role_and_strangers(world: World) -> None:
    guard, admin = world.sign_in()["access_token"], world.admin_token()
    checked = 0
    for method, path in _endpoints():
        if (method, path) in OPEN:
            continue
        for_admins = path.startswith(f"{API_PREFIX}/admin/")
        wrong_role = guard if for_admins else admin
        url = re.sub(r"\{\w+\}", str(uuid.uuid4()), path)
        name = f"{method} {path}"
        assert world.client.request(method, url).status_code == 401, name
        headers = {"Authorization": f"Bearer {wrong_role}"}
        response = world.client.request(method, url, headers=headers)
        assert (response.status_code, response.json()["code"]) == (403, "forbidden"), name
        checked += 1
    assert checked >= 20
