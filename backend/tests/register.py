"""An admin at the visitor register, for tests."""

import csv
import io
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx

from app.india_time import display_zone
from tests.entry import Entry, new_mobile
from tests.helpers import World


def today() -> date:
    return datetime.now(display_zone()).date()


def days(back: int = 6) -> dict[str, str]:
    """The last days up to today, as the screen first asks for."""
    return {"date_from": str(today() - timedelta(days=back)), "date_to": str(today())}


def visit_of(entry: Entry, **changes: Any) -> str:
    """Check a new visitor in and return the visit's ID."""
    entry.mobile = str(changes.pop("mobile", None) or new_mobile())
    response = entry.visit(**changes)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


@dataclass
class Register:
    world: World
    token: str

    @classmethod
    def begin(cls, world: World) -> "Register":
        return cls(world, world.admin_token())

    def search(self, **changes: Any) -> httpx.Response:
        body = {k: v for k, v in (days() | changes).items() if v is not None}
        return self.world.post("/admin/visits/search", body, self.token)

    def lines(self, **changes: Any) -> list[dict[str, Any]]:
        response = self.search(**changes)
        assert response.status_code == 200, response.text
        return list(response.json()["visits"])

    def ids(self, **changes: Any) -> list[str]:
        return [line["visit_id"] for line in self.lines(**changes)]

    def detail(self, visit_id: object) -> dict[str, Any]:
        response = self.world.get(f"/admin/visits/{visit_id}", self.token)
        assert response.status_code == 200, response.text
        return dict(response.json())

    def photo(self, visit_id: object, which: str = "entry") -> httpx.Response:
        return self.world.get(f"/admin/visits/{visit_id}/photo/{which}", self.token)

    def export(self, **changes: Any) -> httpx.Response:
        body = {k: v for k, v in (days() | changes).items() if v is not None}
        return self.world.post("/admin/visits/export", body, self.token)

    def table(self, **changes: Any) -> list[dict[str, str]]:
        response = self.export(**changes)
        assert response.status_code == 200, response.text
        return list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"), newline="")))

    def came_at(self, visit_id: str, moment: datetime) -> None:
        self.world.as_owner(
            "UPDATE visits SET check_in_at = :at WHERE id = :id",
            at=moment.astimezone(UTC),
            id=visit_id,
        )
