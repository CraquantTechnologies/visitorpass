"""The admin's reports on approvals and OTP overrides: counts, rows, days and paging."""

from datetime import datetime, time, timedelta
from typing import Any

import pytest

from app.india_time import display_zone
from tests.approval import Approval
from tests.entry import NOTE, Entry, outcome
from tests.helpers import World
from tests.register import Register, days, override_entry, override_exit, today, visit_of


@pytest.fixture
def register(world: World) -> Register:
    return Register.begin(world)


def _all_rows(register: Register, name: str, **changes: Any) -> list[dict[str, Any]]:
    """Every page of two, and only the first one with counts."""
    page = register.reported(name, limit=2, **changes)
    assert page["counts"] is not None
    rows = list(page["rows"])
    while page["next_cursor"]:
        page = register.reported(name, limit=2, cursor=page["next_cursor"], **changes)
        assert page["counts"] is None
        rows += page["rows"]
    return rows


def test_approvals(entry: Entry, register: Register) -> None:
    approval = Approval.begin(entry)
    visit_of(entry)  # Without a host there is nothing to approve.
    visits = {}
    visits["rejected"] = visit_of(entry, host_id=approval.host_id)
    assert approval.decide("reject", note="Not today").status_code == 200
    visits["approved"] = visit_of(entry, host_id=approval.host_id)
    assert approval.decide().status_code == 200
    visits["expired"] = visit_of(entry, host_id=approval.host_id)
    approval.overdue()
    visits["pending"] = visit_of(entry, host_id=approval.host_id)
    came = datetime.now(display_zone()) - timedelta(minutes=7, seconds=30)
    register.came_at(visits["rejected"], came)

    before = len(entry.world.actions())
    report = register.reported("approvals")
    counts = {"pending": 1, "approved": 1, "approved_from": 0, "rejected": 1, "expired": 1}
    assert report["counts"] == counts
    assert {row["state"]: row["visit_id"] for row in report["rows"]} == visits
    rejected = next(row for row in report["rows"] if row["state"] == "rejected")
    assert rejected.pop("decided_at") and rejected.pop("requested_at")
    assert rejected == {
        "visit_id": visits["rejected"],
        "site_name": "Plant",
        "host_name": "Asha Rao",
        "guard_name": "Test Guard",
        "state": "rejected",
        "minutes_to_answer": 7,
    }
    waiting = next(row for row in report["rows"] if row["state"] == "pending")
    assert (waiting["decided_at"], waiting["minutes_to_answer"]) == (None, None)
    # A state narrows the rows, not the counts.
    for state, visit_id in visits.items():
        only = register.reported("approvals", state=state)
        assert [row["visit_id"] for row in only["rows"]] == [visit_id]
        assert only["counts"] == counts
    # Reports write nothing, not even that a request is overdue.
    assert len(entry.world.actions()) == before


def test_overrides_at_entry_and_exit(entry: Entry, register: Register) -> None:
    came = override_entry(entry, reason_code="phone_off_or_no_signal")
    left = visit_of(entry)
    override_exit(entry, left, reason_code="other", note="Gave the phone to a driver")
    report = register.reported("overrides")
    assert report["counts"] == {"sms_not_received": 0, "phone_off_or_no_signal": 1, "other": 1}
    assert all(row.pop("at") for row in report["rows"])
    shared = {"site_name": "Plant", "guard_name": "Test Guard", "has_photo": True}
    assert report["rows"] == [
        shared
        | {
            "visit_id": left,
            "which": "exit",
            "reason": "other",
            "note": "Gave the phone to a driver",
        },
        shared
        | {
            "visit_id": came,
            "which": "entry",
            "reason": "phone_off_or_no_signal",
            "note": NOTE,
        },
    ]
    only = register.reported("overrides", reason="other")
    assert [row["visit_id"] for row in only["rows"]] == [left]
    assert only["counts"] == report["counts"]


def test_an_override_counts_on_its_own_day(entry: Entry, register: Register) -> None:
    visit_id = override_entry(entry)
    override_exit(entry, visit_id)
    midnight = datetime.combine(today(), time(), display_zone())
    register.came_at(visit_id, midnight - timedelta(microseconds=1))
    register.left_at(visit_id, midnight)
    yesterday = str(today() - timedelta(days=1))

    def which(first: str, last: str) -> list[str]:
        rows = register.reported("overrides", date_from=first, date_to=last)["rows"]
        return [row["which"] for row in rows]

    assert which(yesterday, yesterday) == ["entry"]
    assert which(str(today()), str(today())) == ["exit"]
    assert which(yesterday, str(today())) == ["exit", "entry"]


def test_an_override_without_a_visit_is_not_in_the_report(entry: Entry, register: Register) -> None:
    entry.world.set("otp_at_check_in", "true")
    entry.send()
    entry.send()
    assert entry.override().status_code == 200
    report = register.reported("overrides")
    assert (sum(report["counts"].values()), report["rows"]) == (0, [])
    assert len(register.events(action="otp.override")) == 1


def test_pages_have_no_gaps_and_match_the_counts(entry: Entry, register: Register) -> None:
    approval = Approval.begin(entry)
    asked = [visit_of(entry, host_id=approval.host_id) for _ in range(5)]
    same = datetime.now(display_zone()) - timedelta(minutes=5)
    for visit_id in asked[1:4]:
        register.came_at(visit_id, same)
    rows = _all_rows(register, "approvals")
    assert sorted(row["visit_id"] for row in rows) == sorted(asked)
    assert register.reported("approvals")["counts"]["pending"] == len(rows)

    for number in range(3):
        visit_id = override_entry(entry)
        if number:
            override_exit(entry, visit_id)
    rows = _all_rows(register, "overrides")
    assert len({(row["visit_id"], row["which"]) for row in rows}) == len(rows) == 5
    assert [row["at"] for row in rows] == sorted((row["at"] for row in rows), reverse=True)
    assert register.reported("overrides")["counts"]["sms_not_received"] == 5


def test_one_site(entry: Entry, register: Register) -> None:
    world = entry.world
    here = Approval.begin(entry)
    here.ask()
    override_entry(entry)
    far = Entry.at_another_site(world)
    visit_of(far, host_id=here.host_id)
    override_exit(far, visit_of(far))
    far_site = str(world.rows("SELECT id FROM sites WHERE name = 'Second plant'")[0].id)
    for name in ("approvals", "overrides"):
        assert len(register.reported(name)["rows"]) == 2
        for site_id, site_name in ((str(world.site_id), "Plant"), (far_site, "Second plant")):
            report = register.reported(name, site_id=site_id)
            assert [row["site_name"] for row in report["rows"]] == [site_name]
            assert sum(report["counts"].values()) == 1


@pytest.mark.parametrize("name", ["approvals", "overrides"])
def test_days_and_filters_are_checked(register: Register, name: str) -> None:
    assert register.report(name, **days(back=91)).status_code == 200
    for wrong in (
        days(back=92),
        {"date_from": "2026-12-27", "date_to": "2026-12-26"},
        {"date_from": None},
        {"state": "none", "reason": "bored"},
        {"cursor": "bm90IGEgY3Vyc29y"},
        {"limit": 101},
    ):
        assert outcome(register.report(name, **wrong)) == (422, "validation_error"), wrong
