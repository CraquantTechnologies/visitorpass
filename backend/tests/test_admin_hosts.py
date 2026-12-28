"""The admin's hosts: list, look at, add, change and switch off (docs/decisions/0016)."""

import logging
import uuid
from dataclasses import dataclass
from typing import Any

import httpx
import pytest
from sqlalchemy import Row, event

from app.db import tenant_session
from app.services import hosts, provisioning
from app.services.audit import verify_chain
from tests.approval import HOST_MOBILE, Approval
from tests.entry import Entry, outcome
from tests.helpers import TenantRef, World, open_admin_session

TYPED = "98123 45678"  # HOST_MOBILE, as an admin types it
OTHER = "9812345679"
FOREIGN = "+971501234567"
EMAIL = "asha@example.com"


@dataclass
class HostAdmin:
    world: World
    token: str | None

    def search(self, **body: Any) -> httpx.Response:
        return self.world.post("/admin/hosts/search", body, self.token)

    def names(self, **body: Any) -> list[str]:
        response = self.search(**body)
        assert response.status_code == 200, response.text
        return [host["name"] for host in response.json()["hosts"]]

    def view(self, host_id: object) -> httpx.Response:
        return self.world.get(f"/admin/hosts/{host_id}", self.token)

    def create(self, **changes: Any) -> httpx.Response:
        body = {"name": "Asha Rao", "mobile": TYPED, "site_id": None} | changes
        return self.world.post("/admin/hosts", body, self.token)

    def add(self, name: str = "Asha Rao", **changes: Any) -> str:
        response = self.create(name=name, confirm_duplicate=True, **changes)
        assert response.status_code == 201, response.text
        return str(response.json()["id"])

    def change(self, host_id: object, **body: Any) -> httpx.Response:
        return self.world.patch(f"/admin/hosts/{host_id}", body, self.token)

    def changed(self, host_id: object, **body: Any) -> list[str]:
        response = self.change(host_id, **body)
        assert response.status_code == 200, response.text
        return list(response.json()["changed"])

    def row(self, host_id: object) -> Row[Any]:
        return self.world.rows("SELECT * FROM hosts WHERE id = :id", id=uuid.UUID(str(host_id)))[0]

    def events(self, start: int = 0) -> list[Row[Any]]:
        return self.world.rows("SELECT * FROM audit_events ORDER BY seq")[start:]


@pytest.fixture
def admin(world: World) -> HostAdmin:
    return HostAdmin(world, world.admin_token())


@pytest.fixture
def stranger(world: World, tenant_b: TenantRef) -> HostAdmin:
    """The admin of another client."""
    user = provisioning.create_user(
        *(world.owner_engine, tenant_b.tenant_id),
        role="admin",
        user_code="admin",
        name="Other Admin",
        site_id=None,
        mobile=None,
    )
    return HostAdmin(world, open_admin_session(world.app_engine, tenant_b.tenant_id, user.id))


def _site(world: World, name: str = "Second plant") -> str:
    return str(provisioning.create_site(world.owner_engine, world.tenant_id, name=name))


def _close_site(world: World, site_id: str) -> None:
    world.as_owner("UPDATE sites SET status = 'inactive' WHERE id = :id", id=uuid.UUID(site_id))


# Adding, looking and the list


def test_add_and_look(admin: HostAdmin) -> None:
    site = str(admin.world.site_id)
    response = admin.create(
        name=" Asha Rao ", email=f" {EMAIL} ", department=" Stores ", site_id=site
    )
    assert response.status_code == 201, response.text
    assert response.headers["cache-control"] == "no-store"
    host_id = response.json()["id"]
    row = admin.row(host_id)
    assert (row.name, row.mobile, row.email) == ("Asha Rao", HOST_MOBILE, EMAIL)
    assert (row.department, row.active, row.site_id) == ("Stores", True, admin.world.site_id)

    seen = admin.view(host_id)
    assert seen.json() == {
        "id": host_id,
        "name": "Asha Rao",
        "department": "Stores",
        "active": True,
        "site_id": site,
        "mobile_last4": "5678",
        "email": EMAIL,
    }
    assert seen.headers["cache-control"] == "no-store"
    assert outcome(admin.view(uuid.uuid4())) == (404, "host_not_found")
    assert outcome(admin.view("x")) == (422, "validation_error")


def test_the_list_gives_the_last_4_digits_only(admin: HostAdmin) -> None:
    world = admin.world
    host_id = admin.add(email=EMAIL)
    world.as_owner("INSERT INTO hosts (tenant_id, name) VALUES (:t, 'Bina')", t=world.tenant_id)
    response = admin.search()
    first, second = response.json()["hosts"]
    assert first == {
        "id": host_id,
        "name": "Asha Rao",
        "department": None,
        "active": True,
        "site_id": None,
        "mobile_last4": "5678",
    }
    assert (second["name"], second["mobile_last4"]) == ("Bina", None)
    assert HOST_MOBILE[3:] not in response.text and EMAIL not in response.text


def test_list_filters_and_pages(admin: HostAdmin) -> None:
    here, far = str(admin.world.site_id), _site(admin.world)
    admin.add("Asha")
    admin.add("Bina", site_id=here)
    admin.add("Chitra", site_id=far)
    admin.changed(admin.add("Dev", site_id=here), active=False)
    assert admin.names() == ["Asha", "Bina", "Chitra", "Dev"]
    # A site shows its own hosts and those of every site.
    assert admin.names(site_id=here) == ["Asha", "Bina", "Dev"]
    assert admin.names(site_id=far) == ["Asha", "Chitra"]
    assert admin.names(active=True) == ["Asha", "Bina", "Chitra"]
    assert admin.names(active=False) == ["Dev"]
    assert admin.names(site_id=here, active=True, search="BI") == ["Bina"]

    first = admin.search(site_id=here, limit=2).json()
    assert [h["name"] for h in first["hosts"]] == ["Asha", "Bina"]
    second = admin.search(site_id=here, limit=2, cursor=first["next_cursor"]).json()
    assert ([h["name"] for h in second["hosts"]], second["next_cursor"]) == (["Dev"], None)
    for bad in ({"site_id": "x"}, {"active": "perhaps"}, {"limit": 101}):
        assert outcome(admin.search(**bad)) == (422, "validation_error"), bad


# Who may


def test_another_clients_admin_finds_and_changes_nothing(
    admin: HostAdmin, stranger: HostAdmin, tenant_b: TenantRef
) -> None:
    host_id = admin.add(email=EMAIL)
    before, actions = admin.row(host_id), admin.world.actions()
    site = str(admin.world.site_id)
    filters: tuple[dict[str, Any], ...] = (
        {},
        {"search": "Asha"},
        {"site_id": site},
        {"active": True},
    )
    for wanted in filters:
        assert stranger.names(**wanted) == [], wanted
    assert stranger.search(cursor=host_id).json()["hosts"] == []
    assert outcome(stranger.view(host_id)) == (404, "host_not_found")
    changes: tuple[dict[str, Any], ...] = (
        *({"name": "Taken"}, {"active": False}, {"mobile": OTHER}, {"site_id": None}, {}),
    )
    for body in changes:
        assert outcome(stranger.change(host_id, **body)) == (404, "host_not_found"), body
    assert admin.row(host_id) == before
    assert admin.world.actions() == actions

    # Their own host may have the same mobile, and there is no hint of this one.
    created = stranger.create(site_id=str(tenant_b.site_id))
    assert created.status_code == 201, created.text
    assert outcome(admin.view(created.json()["id"])) == (404, "host_not_found")
    assert len(admin.names()) == 1


def test_only_an_admin_with_a_live_session(world: World) -> None:
    admin = HostAdmin(world, world.admin_token())
    host_id = admin.add()
    before, actions = admin.row(host_id), world.actions()

    def everything(token: str | None) -> set[tuple[int, str]]:
        caller = HostAdmin(world, token)
        return {
            outcome(response)
            for response in (
                caller.search(),
                caller.view(host_id),
                caller.create(),
                caller.change(host_id, name="Taken"),
            )
        }

    assert everything(None) == {(401, "not_authenticated")}
    assert world.actions() == actions
    assert everything(world.sign_in()["access_token"]) == {(403, "forbidden")}
    assert world.post("/admin/auth/logout", None, admin.token).status_code == 204
    actions = world.actions()
    assert everything(admin.token) == {(401, "session_ended")}
    assert world.actions() == actions
    assert admin.row(host_id) == before
    assert world.rows("SELECT count(*) FROM hosts")[0][0] == 1


# Mobiles


def test_a_mobile_in_use_is_a_question(admin: HostAdmin) -> None:
    first = admin.add()
    before = admin.world.actions()
    refused = admin.create(name="Bina", mobile=HOST_MOBILE)
    assert outcome(refused) == (409, "host_mobile_in_use")
    body = refused.json()
    assert (body["host_id"], body["host_name"], body["host_active"]) == (first, "Asha Rao", True)
    assert HOST_MOBILE[3:] not in refused.text
    assert admin.world.actions() == before
    assert admin.names() == ["Asha Rao"]
    assert admin.create(name="Bina", confirm_duplicate=True).status_code == 201
    assert admin.names() == ["Asha Rao", "Bina"]


def test_a_host_switched_off_counts_too(admin: HostAdmin) -> None:
    off = admin.add("Asha")
    admin.changed(off, active=False)
    body = admin.create(name="New").json()
    assert (body["code"], body["host_id"], body["host_active"]) == (
        "host_mobile_in_use",
        off,
        False,
    )
    # An active one is named first, whatever the names are.
    on = admin.add("Zoya")
    body = admin.create(name="New").json()
    assert (body["host_id"], body["host_name"], body["host_active"]) == (on, "Zoya", True)


def test_changing_a_mobile_asks_only_if_it_is_new_and_in_use(admin: HostAdmin) -> None:
    first, second = admin.add("Asha"), admin.add("Bina", mobile=OTHER)
    before = admin.row(second)
    refused = admin.change(second, mobile=TYPED, name="Bina Shah")
    assert outcome(refused) == (409, "host_mobile_in_use")
    assert refused.json()["host_id"] == first
    # Nothing of a refused change is kept.
    assert admin.row(second) == before
    assert admin.changed(second, mobile=TYPED, confirm_duplicate=True) == ["mobile"]
    # They share it now. The same number again is no change, and no question.
    assert admin.changed(second, mobile=HOST_MOBILE, name="Bina Shah") == ["name"]
    assert admin.changed(second, active=False) == ["active"]
    assert admin.changed(second, active=True) == ["active"]


def test_bad_mobiles(admin: HostAdmin) -> None:
    host_id = admin.add()
    before = admin.world.actions()
    for mobile, answer in (
        ("12345", (422, "mobile_invalid")),
        ("Asha", (422, "mobile_invalid")),
        (FOREIGN, (422, "country_code_not_allowed")),
        ("", (422, "validation_error")),
        ("9" * 33, (422, "validation_error")),
    ):
        for response in (admin.create(mobile=mobile), admin.change(host_id, mobile=mobile)):
            assert outcome(response) == answer, mobile
            assert not mobile or mobile not in response.text
    assert admin.world.actions() == before
    admin.world.set("allowed_country_codes", "+91,+971")
    assert admin.changed(host_id, mobile=FOREIGN) == ["mobile"]


# Sites


def test_an_inactive_or_foreign_site_is_refused(admin: HostAdmin, tenant_b: TenantRef) -> None:
    host_id, closed = admin.add(), _site(admin.world)
    _close_site(admin.world, closed)
    before = admin.world.actions()
    for site in (closed, str(tenant_b.site_id), str(uuid.uuid4())):
        for response in (
            admin.create(site_id=site, confirm_duplicate=True),
            admin.change(host_id, site_id=site),
        ):
            assert outcome(response) == (404, "site_not_found"), site
    assert admin.world.actions() == before
    assert admin.row(host_id).site_id is None
    assert len(admin.names()) == 1


def test_a_host_at_a_site_closed_since_can_be_edited(admin: HostAdmin) -> None:
    site = _site(admin.world)
    host_id = admin.add(site_id=site)
    _close_site(admin.world, site)
    # The form may send the site along; the same one is no change.
    assert admin.changed(host_id, name="Asha Patil", site_id=site) == ["name"]
    assert admin.changed(host_id, mobile=OTHER, department="Stores") == ["mobile", "department"]
    assert str(admin.row(host_id).site_id) == site
    assert admin.changed(host_id, site_id=None) == ["site_id"]
    # And there is no way back.
    assert outcome(admin.change(host_id, site_id=site)) == (404, "site_not_found")


def test_every_site_is_a_choice(admin: HostAdmin) -> None:
    body = {"name": "Asha", "mobile": TYPED}
    forgotten = admin.world.post("/admin/hosts", body, admin.token)
    assert outcome(forgotten) == (422, "validation_error")
    host_id = admin.add(site_id=None)
    assert admin.row(host_id).site_id is None
    site = str(admin.world.site_id)
    assert admin.changed(host_id, site_id=site) == ["site_id"]
    # Leaving it out keeps the site.
    assert admin.changed(host_id, name="Bina") == ["name"]
    assert str(admin.row(host_id).site_id) == site
    assert admin.changed(host_id, site_id=None) == ["site_id"]
    assert admin.row(host_id).site_id is None


# Changing


def test_what_cannot_and_what_can_be_cleared(admin: HostAdmin) -> None:
    host_id = admin.add(email=EMAIL, department="Stores")
    before = admin.row(host_id)
    bad: tuple[dict[str, Any], ...] = (
        {"name": None},
        {"name": "  "},
        {"name": "x" * 101},
        {"name": "a\nb"},
        {"mobile": None},
        {"active": None},
        {"email": "nobody"},
        {"department": "x" * 101},
    )
    for body in bad:
        # A good field beside it is not kept either.
        refused = admin.change(host_id, **({"department": "New"} | body))
        assert outcome(refused) == (422, "validation_error"), body
    assert admin.row(host_id) == before

    assert admin.changed(host_id, email=None, department="") == ["email", "department"]
    row = admin.row(host_id)
    assert (row.email, row.department) == (None, None)
    assert admin.changed(host_id, email=EMAIL, department="Stores") == ["email", "department"]
    assert admin.changed(host_id, email="", department=None) == ["email", "department"]


def test_only_what_changed_is_written(admin: HostAdmin) -> None:
    host_id = admin.add(department="Stores")
    before = len(admin.world.actions())
    written: list[str] = []

    def note(_c: Any, _cursor: Any, sql: str, *_: Any) -> None:
        if sql.startswith("UPDATE hosts"):
            written.append(sql.split("SET", 1)[1].split("WHERE")[0])

    engine = admin.world.app_engine
    event.listen(engine, "before_cursor_execute", note)
    try:
        same = {"name": " Asha Rao ", "mobile": TYPED, "email": "", "active": True}
        assert admin.changed(host_id, **same, site_id=None, department="Canteen") == ["department"]
        assert admin.changed(host_id, **same) == []
        assert admin.changed(host_id) == []
    finally:
        event.remove(engine, "before_cursor_execute", note)
    assert len(written) == 1
    assert "department=" in written[0] and written[0].count("=") == 1
    assert len(admin.world.actions()) == before + 1


# Links already sent


def test_a_moved_host_can_still_answer_but_not_be_asked_again(entry: Entry) -> None:
    approval, admin = Approval.begin(entry), HostAdmin(entry.world, entry.world.admin_token())
    visit_id = approval.ask()
    assert admin.changed(approval.host_id, site_id=_site(entry.world)) == ["site_id"]
    assert approval.view().status_code == 200
    assert approval.status(visit_id)["sms_status"] == "sent"
    approval.a_minute_later()
    assert outcome(approval.resend(visit_id)) == (404, "host_not_found")
    assert len(approval.sms.links) == 1
    # The refused resend did not stop the link.
    assert approval.decide().json()["state"] == "approved"


def test_switching_a_host_off_stops_the_links(entry: Entry) -> None:
    approval, admin = Approval.begin(entry), HostAdmin(entry.world, entry.world.admin_token())
    visit_id = approval.ask()
    assert admin.changed(approval.host_id, active=False) == ["active"]
    assert outcome(approval.view()) == outcome(approval.decide()) == (410, "link_replaced")
    status = approval.status(visit_id)
    assert (status["state"], status["sms_status"]) == ("pending", "cancelled")
    approval.a_minute_later()
    assert outcome(approval.resend(visit_id)) == (404, "host_not_found")

    # Switched on again, the old link stays dead and a new one works.
    assert admin.changed(approval.host_id, active=True) == ["active"]
    assert outcome(approval.decide()) == (410, "link_replaced")
    assert approval.resend(visit_id).status_code == 200
    assert approval.decide().json()["state"] == "approved"


def test_a_new_mobile_stops_the_links(entry: Entry) -> None:
    approval, admin = Approval.begin(entry), HostAdmin(entry.world, entry.world.admin_token())
    visit_id = approval.ask()
    assert admin.changed(approval.host_id, mobile=OTHER) == ["mobile"]
    assert outcome(approval.decide()) == (410, "link_replaced")
    approval.a_minute_later()
    assert approval.resend(visit_id).status_code == 200
    assert [to for to, _ in approval.sms.links] == [HOST_MOBILE, f"+91{OTHER}"]


# The audit trail and the logs


def test_every_change_is_audited_as_the_admin(admin: HostAdmin) -> None:
    world, site, far = admin.world, str(admin.world.site_id), _site(admin.world)
    start = len(world.actions())
    host_id = admin.add(email=EMAIL, department="Stores", site_id=site)
    everything = {
        "name": "Asha Patil",
        "mobile": OTHER,
        "email": "patil@example.com",
        "department": "Canteen",
        "active": False,
        "site_id": far,
    }
    assert admin.changed(host_id, **everything) == list(everything)
    assert admin.changed(host_id, active=True) == ["active"]
    assert admin.changed(host_id, site_id=None) == ["site_id"]
    # Looking and refusals leave nothing.
    admin.view(host_id)
    admin.search(search="Asha")
    admin.change(host_id, mobile="12345")

    events = admin.events(start)
    assert {(e.actor_type, e.actor_id) for e in events} == {("admin", world.admin_id)}
    assert {(e.entity_type, str(e.entity_id)) for e in events} == {("host", host_id)}
    assert [(e.action, e.payload) for e in events] == [
        ("host.created", {}),
        ("host.updated", {"field": "name"}),
        ("host.updated", {"field": "mobile"}),
        ("host.updated", {"field": "email"}),
        ("host.updated", {"field": "department"}),
        ("host.disabled", {"field": "active", "old_value": True, "new_value": False}),
        ("host.updated", {"field": "site", "old_site_id": site, "new_site_id": far}),
        ("host.updated", {"field": "active", "old_value": False, "new_value": True}),
        ("host.updated", {"field": "site", "old_site_id": far}),
    ]
    kept = str([tuple(e) for e in events])
    for personal in ("Asha", "Patil", "example.com", "Stores", "Canteen", HOST_MOBILE[3:], OTHER):
        assert personal not in kept
    with tenant_session(world.tenant_id, engine=world.app_engine) as session:
        assert verify_chain(session, world.tenant_id) is None


def test_nothing_personal_is_logged_or_repeated(
    admin: HostAdmin, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    host_id = admin.add("Zebunnisa", email=EMAIL)
    admin.changed(host_id, mobile=OTHER)
    admin.search(search="Zebunnisa")
    errors = [
        admin.create(name="Bina", mobile=OTHER),
        admin.create(mobile=FOREIGN),
        admin.create(mobile="981234567"),
        admin.create(name="", mobile=TYPED),
        admin.create(site_id=str(uuid.uuid4())),
        admin.change(host_id, mobile=FOREIGN),
        admin.change(host_id, mobile=TYPED, name=None),
        admin.change(uuid.uuid4(), mobile=TYPED),
    ]
    assert [r.status_code for r in errors] == [409, 422, 422, 422, 404, 422, 422, 404]
    replies = "".join(r.text for r in errors)
    printed = capfd.readouterr()
    output = caplog.text + printed.out + printed.err
    # The requests themselves were logged, so the checks below look at something.
    assert f"/admin/hosts/{host_id}" in output
    for mobile in (TYPED, "9812345678", OTHER, FOREIGN[1:], "981234567"):
        assert mobile not in output
        assert mobile not in replies
    assert "Zebunnisa" not in output and EMAIL not in output


# The command-line tool shares the service


def test_the_service_checks_only_for_the_screens(admin: HostAdmin) -> None:
    world, closed = admin.world, _site(admin.world)
    admin.add()
    _close_site(world, closed)
    engine, tenant_id = world.owner_engine, world.tenant_id
    host_id = hosts.create_host(
        engine, tenant_id, name="Bina", mobile=TYPED, site_id=uuid.UUID(closed)
    )
    created = world.last_event()
    assert (created.action, created.actor_type, created.actor_id) == (
        "host.created",
        "system",
        None,
    )
    assert str(admin.row(host_id).site_id) == closed
