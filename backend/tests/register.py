"""An admin at the register, the reports and the audit trail, for tests."""

import csv
import io
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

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


def _table(response: httpx.Response) -> list[dict[str, str]]:
    assert response.status_code == 200, response.text
    return list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"), newline="")))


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
        return _table(self.export(**changes))

    def came_at(self, visit_id: str, moment: datetime) -> None:
        self.world.as_owner(
            "UPDATE visits SET check_in_at = :at WHERE id = :id",
            at=moment.astimezone(UTC),
            id=visit_id,
        )

    def left_at(self, visit_id: str, moment: datetime) -> None:
        self.world.as_owner(
            "UPDATE visits SET check_out_at = :at WHERE id = :id",
            at=moment.astimezone(UTC),
            id=visit_id,
        )

    # dashboard and reports

    def dashboard(self, **params: str) -> dict[str, Any]:
        response = self.world.get(f"/admin/dashboard?{urlencode(params)}", self.token)
        assert response.status_code == 200, response.text
        return dict(response.json())

    def report(self, name: str, **changes: Any) -> httpx.Response:
        params = {k: v for k, v in (days() | changes).items() if v is not None}
        return self.world.get(f"/admin/reports/{name}?{urlencode(params)}", self.token)

    def reported(self, name: str, **changes: Any) -> dict[str, Any]:
        response = self.report(name, **changes)
        assert response.status_code == 200, response.text
        return dict(response.json())

    # audit trail

    def audit(self, **changes: Any) -> httpx.Response:
        body = {k: v for k, v in (days() | changes).items() if v is not None}
        return self.world.post("/admin/audit/search", body, self.token)

    def events(self, **changes: Any) -> list[dict[str, Any]]:
        response = self.audit(**{"limit": 100} | changes)
        assert response.status_code == 200, response.text
        return list(response.json()["events"])

    def audit_export(self, **changes: Any) -> httpx.Response:
        body = {k: v for k, v in (days() | changes).items() if v is not None}
        return self.world.post("/admin/audit/export", body, self.token)

    def audit_table(self, **changes: Any) -> list[dict[str, str]]:
        return _table(self.audit_export(**changes))

    def verify(self, position: str | None = None) -> httpx.Response:
        return self.world.post("/admin/audit/verify", {"position": position}, self.token)

    def verified(self, position: str | None = None) -> dict[str, Any]:
        response = self.verify(position)
        assert response.status_code == 200, response.text
        return dict(response.json())


def override_entry(entry: Entry, **changes: Any) -> str:
    """Check a new visitor in without the OTP, and return the visit's ID."""
    entry.world.set("otp_at_check_in", "true")
    entry.mobile = new_mobile()
    for _ in range(2):
        entry.send()
    token = entry.override(**changes).json()["otp_token"]
    response = entry.visit(otp_token=token)
    assert response.status_code == 201, response.text
    entry.world.set("otp_at_check_in", "false")
    return str(response.json()["id"])


def override_exit(entry: Entry, visit_id: str, **changes: Any) -> None:
    """Check the entry's current visitor out without the OTP."""
    entry.world.set("otp_at_check_out", "true")
    for _ in range(2):
        entry.send(purpose="check_out")
    token = entry.override(purpose="check_out", **changes).json()["otp_token"]
    response = entry.check_out(visit_id, otp_token=token, photo_token=entry.photo())
    assert response.status_code == 200, response.text
    entry.world.set("otp_at_check_out", "false")
