"""The register's CSV: rows, times, the cap, and exactly one audit event."""

from datetime import datetime, time, timedelta

import pytest

from app import csv_export
from app.csv_export import export_slot
from app.india_time import display_zone
from tests.approval import Approval
from tests.entry import NOTE, Entry, outcome
from tests.helpers import World
from tests.register import Register, days, today, visit_of


@pytest.fixture
def register(world: World) -> Register:
    return Register.begin(world)


def test_a_row(entry: Entry, register: Register) -> None:
    approval = Approval.begin(entry)
    entry.world.set("otp_at_check_in", "true")
    entry.send()
    entry.send()
    token = entry.override().json()["otp_token"]
    visit_id = approval.ask(
        otp_token=token, visitor_name="=1+1", visitor_company="मीरा टूल्स", id_type="pan",
        id_last4="391K",
    )  # fmt: skip
    assert approval.decide("reject", note="@home").status_code == 200
    assert entry.check_out(visit_id).status_code == 200
    midnight = datetime.combine(today(), time(), display_zone())
    entry.world.as_owner(
        "UPDATE visits SET check_in_at = :a, check_out_at = :b",
        a=midnight + timedelta(minutes=5),
        b=midnight + timedelta(minutes=95, seconds=59),
    )

    response = register.export()
    assert response.headers["content-type"] == "text/csv; charset=utf-8"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["content-disposition"] == (
        f'attachment; filename="visits-{days()["date_from"]}-to-{today()}.csv"'
    )
    (row,) = register.table()
    assert row.pop("Approval answered (UTC+05:30)").startswith("20")
    assert row == {
        "Visit ID": visit_id,
        "Site": "Plant",
        "Entry gate": "Main gate",
        "Check-in (UTC+05:30)": f"{today()} 00:05:00",
        "Status": "left",
        "Check-out (UTC+05:30)": f"{today()} 01:35:59",
        "Exit gate": "Main gate",
        "Minutes inside": "90",
        "Visitor name": "'=1+1",
        "Company": "मीरा टूल्स",
        "Mobile": f"'{entry.mobile}",
        "Visitor type": "vendor",
        "Purpose": "Quarterly service",
        "Host": "Asha Rao",
        "Approval": "rejected",
        "Approval note": "'@home",
        "OTP at entry": "overridden",
        "Entry override reason": "sms not received",
        "Entry override note": NOTE,
        "OTP at exit": "not required",
        "Exit override reason": "",
        "Exit override note": "",
        "Force-out reason": "",
        "Force-out note": "",
        "Entry guard": "Test Guard",
        "Exit guard": "Test Guard",
        "ID type": "pan",
        "Closed by admin": "",
    }
    assert "391K" not in response.text


def test_same_visits_as_the_list(entry: Entry, register: Register) -> None:
    visits = [visit_of(entry, visitor_name=f"Ravi {n}") for n in range(3)]
    visit_of(entry, visitor_type="delivery")
    entry.force_out(visits[0])
    for filters in ({}, {"search": "ravi"}, {"status": "forced_out"}, {"visitor_type": "delivery"}):
        rows = register.table(**filters)
        assert [row["Visit ID"] for row in rows] == register.ids(**filters)
    # When a visitor who was forced out left is not known.
    (forced,) = register.table(status="forced_out")
    assert (forced["Status"], forced["Minutes inside"]) == ("forced out", "")
    assert forced["Force-out reason"] == "left unseen"


def test_the_audit_event(entry: Entry, register: Register) -> None:
    world = entry.world
    visit_of(entry)
    visit_of(entry)
    before = len(world.actions())
    register.table(search="Meera", site_id=str(world.site_id))
    event = world.last_event()
    assert len(world.actions()) == before + 1
    assert (event.action, event.entity_type, event.entity_id) == (
        *("export.csv", "visit_register", None),
    )
    assert (event.actor_type, event.actor_id, event.site_id) == (
        *("admin", world.admin_id, world.site_id),
    )
    assert event.payload == {"rows_exported": 2} | days()

    # An empty file is an export too.
    assert register.table(search="nobody") == []
    event = world.last_event()
    assert (event.site_id, event.payload["rows_exported"]) == (None, 0)


def test_the_cap(entry: Entry, register: Register, monkeypatch: pytest.MonkeyPatch) -> None:
    for _ in range(3):
        visit_of(entry)
    monkeypatch.setattr(csv_export, "MAX_ROWS", 3)
    assert len(register.table()) == 3
    monkeypatch.setattr(csv_export, "MAX_ROWS", 2)
    before = entry.world.actions()
    response = register.export()
    assert outcome(response) == (422, "export_too_large")
    assert response.json()["max_rows"] == 2
    assert entry.world.actions() == before
    # The refused export gave its place back.
    for _ in range(3):
        assert outcome(register.export()) == (422, "export_too_large")


def test_a_third_export_at_once_is_refused(entry: Entry, register: Register) -> None:
    visit_of(entry)
    before = entry.world.actions()
    with export_slot(), export_slot():
        assert outcome(register.export()) == (429, "export_busy")
    assert entry.world.actions() == before
    assert len(register.table()) == 1


def test_days_are_needed_and_limited(register: Register) -> None:
    assert register.export(**days(back=91)).status_code == 200
    assert outcome(register.export(**days(back=92))) == (422, "validation_error")
    response = register.export(date_from=None, date_to=None, search="+919876543210")
    assert outcome(response) == (422, "validation_error")
