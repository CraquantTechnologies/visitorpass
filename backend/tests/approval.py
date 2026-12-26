"""Helpers for the host approval tests."""

import uuid
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.main import app
from app.providers.sms import SendResult, SmsProviderError
from app.routes.deps import sms_provider
from app.services import hosts
from tests.entry import Entry
from tests.helpers import FakeSms, World

HOST_MOBILE = "+919812345678"


class LinkSms(FakeSms):
    """Also records the links sent to hosts."""

    def __init__(self) -> None:
        super().__init__()
        self.links: list[tuple[str, dict[str, str]]] = []

    async def send(self, to: str, template: str, params: dict[str, str]) -> SendResult:
        if template != "approval_request":
            return await super().send(to, template, params)
        self.links.append((to, params))
        if self.fail:
            raise SmsProviderError("down")
        return SendResult(provider_message_id="x")

    @property
    def token(self) -> str:
        """The token in the newest link."""
        return self.links[-1][1]["link"].split("#")[1]


@dataclass
class Approval:
    """A guard on shift, a host, and what each of them can do."""

    entry: Entry
    host_id: str
    sms: LinkSms = field(default_factory=LinkSms)

    @classmethod
    def begin(cls, entry: Entry) -> "Approval":
        world = entry.world
        host_id = hosts.create_host(
            world.owner_engine, world.tenant_id, name="Asha Rao", mobile=HOST_MOBILE
        )
        approval = cls(entry, str(host_id))
        app.dependency_overrides[sms_provider] = lambda: approval.sms
        world.sms = approval.sms
        return approval

    @property
    def world(self) -> World:
        return self.entry.world

    def ask(self, **changes: Any) -> str:
        """Check a visitor in for the host and return the visit's ID."""
        response = self.entry.visit(host_id=self.host_id, **changes)
        assert response.status_code == 201, response.text
        assert response.json()["status"] == "checked_in"
        return str(response.json()["id"])

    def view(self, token: str | None = None) -> httpx.Response:
        return self.world.post("/approval-link/view", {"token": token or self.sms.token})

    def decide(
        self, decision: str = "approve", token: str | None = None, **more: Any
    ) -> httpx.Response:
        body = {"token": token or self.sms.token, "decision": decision} | more
        return self.world.post("/approval-link/decide", body)

    def resend(self, visit_id: str, key: str | None = None) -> httpx.Response:
        headers = {"Idempotency-Key": key or str(uuid.uuid4())}
        return self.world.post(f"/visits/{visit_id}/resend-link", None, self.entry.token, headers)

    def status(self, visit_id: str) -> dict[str, Any]:
        response = self.world.get(f"/visits/{visit_id}/approval", self.entry.token)
        assert response.status_code == 200, response.text
        return dict(response.json())

    def listed(self, state: str = "pending") -> list[str]:
        response = self.world.get(f"/visits/approvals?state={state}", self.entry.token)
        assert response.status_code == 200, response.text
        return [a["visit_id"] for a in response.json()["approvals"]]

    # In place of waiting.

    def overdue(self) -> None:
        self.world.as_owner(
            "UPDATE visit_approvals SET expires_at = now() - interval '1 second' "
            "WHERE state = 'pending'"
        )

    def a_minute_later(self) -> None:
        self.world.as_owner(
            "UPDATE approval_links SET created_at = created_at - interval '61 seconds'"
        )

    def events(self, prefix: str = "approval.") -> list[str]:
        return [a for a in self.world.actions() if a.startswith(prefix)]
