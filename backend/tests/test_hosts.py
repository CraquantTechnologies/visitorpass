"""Hosts: the vp commands, their audit events, and the guard's list."""

import logging
import uuid
from typing import Any

import httpx
import pytest

from app.cli import main
from app.db import tenant_session
from app.services.audit import verify_chain
from tests.entry import Entry, outcome
from tests.helpers import TenantRef, World

MOBILE = "+919812345678"


def _vp(world: World, command: str, *args: str) -> int:
    return main([command, "--tenant", world.tenant_code, *args], engine=world.owner_engine)


def _add(world: World, name: str = "Asha Rao", *args: str) -> str:
    assert _vp(world, "create-host", "--name", name, "--mobile", "98123 45678", *args) == 0
    return str(world.rows("SELECT id FROM hosts ORDER BY created_at DESC LIMIT 1")[0].id)


def _search(entry: Entry, **body: Any) -> httpx.Response:
    return entry.world.post("/hosts/search", body, entry.token)


def _names(entry: Entry, **body: Any) -> list[str]:
    response = _search(entry, **body)
    assert response.status_code == 200, response.text
    return [h["name"] for h in response.json()["hosts"]]


def test_create_and_list(world: World, capsys: pytest.CaptureFixture[str]) -> None:
    args = ("--email", "asha@example.com", "--department", "Stores", "--site", str(world.site_id))
    host_id = _add(world, " Asha Rao ", *args)
    assert capsys.readouterr().out == f"host ID: {host_id}\n"
    host = world.rows("SELECT * FROM hosts")[0]
    assert (host.name, host.mobile, host.email) == ("Asha Rao", MOBILE, "asha@example.com")
    assert (host.department, host.active, host.site_id) == ("Stores", True, world.site_id)
    event = world.last_event()
    assert (event.action, event.actor_type, event.payload) == ("host.created", "system", {})
    assert (str(event.entity_id), event.site_id) == (host_id, world.site_id)

    assert _vp(world, "list-hosts") == 0
    line = capsys.readouterr().out
    assert host_id in line and "...5678" in line and "active" in line
    assert "12345678" not in line


@pytest.mark.parametrize(
    "args",
    [
        ("--name", "Asha", "--mobile", "12345"),
        ("--name", "Asha", "--mobile", "+971501234567"),
        ("--name", "  ", "--mobile", MOBILE),
        ("--name", "x" * 101, "--mobile", MOBILE),
        ("--name", "Asha", "--mobile", MOBILE, "--email", "nobody"),
        ("--name", "Asha", "--mobile", MOBILE, "--site", str(uuid.uuid4())),
    ],
)
def test_bad_hosts_are_refused(
    world: World, capsys: pytest.CaptureFixture[str], args: tuple[str, ...]
) -> None:
    before = world.actions()
    assert _vp(world, "create-host", *args) == 1
    assert "501234567" not in capsys.readouterr().err
    assert world.rows("SELECT id FROM hosts") == []
    assert world.actions() == before


def test_another_tenants_site_is_refused(world: World, tenant_b: TenantRef) -> None:
    site = str(tenant_b.site_id)
    assert _vp(world, "create-host", "--name", "A", "--mobile", MOBILE, "--site", site) == 1


def test_changes_are_audited_without_personal_data(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    host_id = _add(world)
    before = len(world.actions())
    changes = ("--name", "Asha Patil", "--mobile", "9812345679", "--email", "a@example.com")
    assert _vp(world, "update-host", "--host", host_id, *changes) == 0
    site = str(world.site_id)
    assert _vp(world, "update-host", "--host", host_id, "--site", site) == 0
    assert _vp(world, "update-host", "--host", host_id, "--all-sites", "--active", "false") == 0
    assert _vp(world, "update-host", "--host", host_id, "--active", "true", "--email", "") == 0
    # Nothing new is not an event.
    capsys.readouterr()
    assert _vp(world, "update-host", "--host", host_id, "--active", "true") == 0
    assert capsys.readouterr().out == "changed: nothing\n"

    events = world.rows("SELECT * FROM audit_events ORDER BY seq")[before:]
    assert {(e.entity_type, str(e.entity_id)) for e in events} == {("host", host_id)}
    assert [(e.action, e.payload) for e in events] == [
        ("host.updated", {"field": "name"}),
        ("host.updated", {"field": "mobile"}),
        ("host.updated", {"field": "email"}),
        ("host.updated", {"field": "site", "new_site_id": site}),
        ("host.disabled", {"field": "active", "old_value": True, "new_value": False}),
        ("host.updated", {"field": "site", "old_site_id": site}),
        ("host.updated", {"field": "email"}),
        ("host.updated", {"field": "active", "old_value": False, "new_value": True}),
    ]
    with tenant_session(world.tenant_id, engine=world.app_engine) as session:
        assert verify_chain(session, world.tenant_id) is None


def test_vp_asks_nothing_about_a_shared_mobile_or_a_closed_site(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    site = str(world.site_id)
    world.as_owner("UPDATE sites SET status = 'inactive'")
    first = _add(world, "Asha")
    second = _add(world, "Bina", "--site", site)  # the same mobile
    assert _vp(world, "update-host", "--host", first, "--site", site) == 0
    assert _vp(world, "update-host", "--host", second, "--mobile", "9812345679") == 0
    assert _vp(world, "update-host", "--host", second, "--mobile", MOBILE) == 0
    printed = capsys.readouterr()
    assert printed.out.splitlines() == [
        f"host ID: {first}",
        f"host ID: {second}",
        "changed: site_id",
        "changed: mobile",
        "changed: mobile",
    ]
    assert printed.err == ""
    assert {r.site_id for r in world.rows("SELECT site_id FROM hosts")} == {world.site_id}


def test_unknown_host(world: World, capsys: pytest.CaptureFixture[str]) -> None:
    assert _vp(world, "update-host", "--host", str(uuid.uuid4()), "--name", "x") == 1
    assert "no host with that ID" in capsys.readouterr().err


def test_the_guard_sees_active_hosts_of_the_site(entry: Entry) -> None:
    world = entry.world
    there = Entry.at_another_site(world)
    far = str(world.rows("SELECT id FROM sites WHERE name = 'Second plant'")[0].id)
    _add(world, "asha", "--department", "Stores", "--email", "asha@example.com")
    _add(world, "Bina", "--site", str(world.site_id))
    _add(world, "Chitra", "--site", far)
    _vp(world, "update-host", "--host", _add(world, "Dev"), "--active", "false")
    assert _names(entry) == ["asha", "Bina"]
    assert _names(there) == ["asha", "Chitra"]

    response = _search(entry)
    assert set(response.json()["hosts"][0]) == {"id", "name", "department"}
    assert "12345678" not in response.text and "asha@example.com" not in response.text
    assert response.headers["cache-control"] == "no-store"


def test_search_and_pages(entry: Entry) -> None:
    for name in ("Asha Rao", "Bina 100%", "Natasha", "Zoya"):
        _add(entry.world, name)
    assert _names(entry, search="ASHA") == ["Asha Rao", "Natasha"]
    assert _names(entry, search="%") == ["Bina 100%"]
    assert _names(entry, search="nobody") == []
    first = _search(entry, limit=3).json()
    assert [h["name"] for h in first["hosts"]] == ["Asha Rao", "Bina 100%", "Natasha"]
    second = _search(entry, limit=3, cursor=first["next_cursor"]).json()
    assert [h["name"] for h in second["hosts"]] == ["Zoya"]
    assert second["next_cursor"] is None
    for bad in ({"search": "\x00"}, {"search": "x" * 101}, {"limit": 0}, {"cursor": "x"}):
        assert outcome(_search(entry, **bad)) == (422, "validation_error")


def test_the_typed_text_is_in_no_log_line(
    entry: Entry, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    typed = ("9812345678", "Zebunnisa")
    for search in typed:
        assert _names(entry, search=search) == []
        refused = _search(entry, search=search * 20)
        assert outcome(refused) == (422, "validation_error")
        assert search not in refused.text
    printed = capfd.readouterr()
    output = caplog.text + printed.out + printed.err
    # The request itself was logged, so the check above looks at something.
    assert "/hosts/search" in output
    for search in typed:
        assert search not in output
    # There is no way left to put the text in a URL.
    assert outcome(entry.world.get("/hosts", entry.token)) == (404, "http_404")


def test_only_a_guard_may_list(entry: Entry, tenant_b: TenantRef) -> None:
    _add(entry.world)
    assert outcome(entry.world.post("/hosts/search", {})) == (401, "not_authenticated")
    refused = entry.world.post("/hosts/search", {}, entry.world.admin_token())
    assert outcome(refused) == (403, "forbidden")


def test_expiry_setting(world: World, capsys: pytest.CaptureFixture[str]) -> None:
    def change(value: str) -> int:
        return _vp(world, "set-setting", "--name", "approval_expiry_minutes", "--value", value)

    assert change("45") == 0
    assert capsys.readouterr().out == "approval_expiry_minutes: 30 -> 45\n"
    event = world.last_event()
    assert event.action == "settings.changed"
    assert event.payload == {"setting": "approval_expiry_minutes", "old_value": 30, "new_value": 45}
    events = len(world.actions())
    for bad in ("4", "1441", "soon", ""):
        assert change(bad) == 1
    assert len(world.actions()) == events
