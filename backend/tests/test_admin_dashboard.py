"""The admin's dashboard: today's numbers and the check-ins of each hour."""

from datetime import datetime, time, timedelta

import pytest

from app.india_time import display_zone
from tests.approval import Approval
from tests.entry import Entry
from tests.helpers import World
from tests.register import Register, override_entry, override_exit, today, visit_of


@pytest.fixture
def register(world: World) -> Register:
    return Register.begin(world)


@pytest.fixture
def midnight() -> datetime:
    return datetime.combine(today(), time(), display_zone())


def test_every_number(entry: Entry, register: Register) -> None:
    approval = Approval.begin(entry)
    visit_of(entry, host_id=approval.host_id)
    approval.overdue()
    waiting = visit_of(entry, host_id=approval.host_id)
    gone = visit_of(entry, host_id=approval.host_id)
    # Nobody waits for the host's answer once the visitor has left.
    assert entry.force_out(gone).status_code == 200
    left = visit_of(entry)
    assert entry.check_out(left).status_code == 200
    override_entry(entry)
    out = visit_of(entry)
    override_exit(entry, out)

    before = len(entry.world.actions())
    numbers = register.dashboard()
    assert numbers.pop("as_of")
    by_hour = numbers.pop("by_hour")
    assert (len(by_hour), sum(by_hour)) == (24, 6)
    assert numbers == {
        "day": str(today()),
        "visits_today": 6,
        "inside_now": 3,
        "check_outs_today": 2,
        "forced_outs_today": 1,
        "pending_approvals": 1,
        "overrides_today": 2,
    }
    assert register.ids(approval="pending", status="inside") == [waiting]
    # Looking is not audited, and closes no overdue request.
    assert len(entry.world.actions()) == before


def test_the_day_and_its_hours_follow_the_indian_clock(
    entry: Entry, register: Register, midnight: datetime
) -> None:
    moment = timedelta(microseconds=1)
    hours = timedelta(hours=1)
    for at in (
        midnight - moment,
        midnight,
        midnight + hours - moment,
        midnight + hours,
        midnight + 24 * hours - moment,
        midnight + 24 * hours,
    ):
        register.came_at(visit_of(entry), at)
    by_hour = [0] * 24
    by_hour[0], by_hour[1], by_hour[23] = 2, 1, 1
    numbers = register.dashboard()
    assert numbers["by_hour"] == by_hour
    assert numbers["visits_today"] == 4


def test_an_exit_counts_on_its_own_day(
    entry: Entry, register: Register, midnight: datetime
) -> None:
    came_yesterday = visit_of(entry)
    override_exit(entry, came_yesterday)
    register.came_at(came_yesterday, midnight - timedelta(hours=2))
    left_yesterday = override_entry(entry)
    override_exit(entry, left_yesterday)
    register.came_at(left_yesterday, midnight - timedelta(hours=2))
    register.left_at(left_yesterday, midnight - timedelta(microseconds=1))
    numbers = register.dashboard()
    assert (numbers["visits_today"], numbers["check_outs_today"]) == (0, 1)
    assert numbers["overrides_today"] == 1


def test_one_site(entry: Entry, register: Register) -> None:
    world = entry.world
    here = Approval.begin(entry)
    here.ask()
    far = Entry.at_another_site(world)
    visit_of(far)
    assert far.force_out(visit_of(far)).status_code == 200
    far_site = str(world.rows("SELECT id FROM sites WHERE name = 'Second plant'")[0].id)
    names = ("visits_today", "inside_now", "forced_outs_today", "pending_approvals")

    def numbers(**site: str) -> list[int]:
        shown = register.dashboard(**site)
        return [shown[name] for name in names]

    assert numbers() == [3, 2, 1, 1]
    assert numbers(site_id=str(world.site_id)) == [1, 1, 0, 1]
    assert numbers(site_id=far_site) == [2, 1, 1, 0]
