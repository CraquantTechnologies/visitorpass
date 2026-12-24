"""Helpers for the visitor entry tests."""

import uuid
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.services import provisioning
from tests.helpers import GuardRef, World, add_guard, bearer

JPEG = b"\xff\xd8\xff\xe0" + b"photo" * 20 + b"\xff\xd9"
NOTE = "Phone shows no signal at the gate"


def new_mobile() -> str:
    return f"+918{uuid.uuid4().int % 10**9:09d}"


def outcome(response: httpx.Response) -> tuple[int, str]:
    return response.status_code, str(response.json().get("code"))


@dataclass
class Entry:
    """A signed-in guard at the gate, and one visitor."""

    world: World
    token: str
    mobile: str = field(default_factory=new_mobile)

    @classmethod
    def begin(
        cls,
        world: World,
        guard: GuardRef | None = None,
        *,
        device: uuid.UUID | None = None,
        shift: bool = True,
        gate_id: uuid.UUID | None = None,
    ) -> "Entry":
        entry = cls(world, world.sign_in(guard, device=device)["access_token"])
        if shift:
            started = world.post(
                "/shifts/start", {"gate_id": str(gate_id or world.gate_id)}, entry.token
            )
            assert started.status_code == 200, started.text
        return entry

    @classmethod
    def at_another_site(cls, world: World) -> "Entry":
        """Another guard of the same client, on shift at a second site."""
        engine, tenant_id = world.owner_engine, world.tenant_id
        site_id = provisioning.create_site(engine, tenant_id, name="Second plant")
        gate_id = provisioning.create_gate(engine, tenant_id, site_id=site_id, name="Far gate")
        guard = add_guard(engine, tenant_id, site_id)
        return cls.begin(world, guard, device=uuid.uuid4(), gate_id=gate_id)

    def send(self, mobile: str | None = None, **more: str) -> httpx.Response:
        return self.world.post("/otp/send", {"mobile": mobile or self.mobile} | more, self.token)

    def verify(self, otp: str, mobile: str | None = None, **more: str) -> httpx.Response:
        body = {"mobile": mobile or self.mobile, "otp": otp} | more
        return self.world.post("/otp/verify", body, self.token)

    def override(self, **changes: Any) -> httpx.Response:
        body = {"mobile": self.mobile, "reason_code": "sms_not_received", "note": NOTE}
        return self.world.post("/otp/override", body | changes, self.token)

    def otp_token(self, purpose: str = "check_in") -> str:
        assert self.send(purpose=purpose).status_code == 200
        response = self.verify(self.world.sms.last_code, purpose=purpose)
        assert response.status_code == 200, response.text
        return str(response.json()["otp_token"])

    def lookup(self, otp_token: str | None = None, mobile: str | None = None) -> httpx.Response:
        body = {"mobile": mobile or self.mobile, "otp_token": otp_token}
        return self.world.post("/visitors/lookup", body, self.token)

    def upload(self, data: bytes = JPEG, content_type: str = "image/jpeg") -> httpx.Response:
        response: httpx.Response = self.world.client.post(
            "/api/v1/photos",
            files={"file": ("x.jpg", data, content_type)},
            headers=bearer(self.token),
        )
        return response

    def photo(self) -> str:
        response = self.upload()
        assert response.status_code == 201, response.text
        return str(response.json()["photo_token"])

    def body(self, **changes: Any) -> dict[str, Any]:
        """A complete visit with a fresh photo."""
        body = {
            "mobile": self.mobile,
            "visitor_name": "Meera Nair",
            "visitor_company": "Nair Tools",
            "visitor_type": "vendor",
            "purpose": "Quarterly service",
            "consent_version": "v1",
            "consent_accepted": True,
        } | changes
        if "photo_token" not in body:
            body["photo_token"] = self.photo()
        return body

    def post_visit(self, body: dict[str, Any], key: str | None = None) -> httpx.Response:
        headers = {"Idempotency-Key": key or str(uuid.uuid4())}
        return self.world.post("/visits", body, self.token, headers)

    def visit(self, **changes: Any) -> httpx.Response:
        return self.post_visit(self.body(**changes))

    # leaving

    def find_open(self, otp_token: str | None = None, mobile: str | None = None) -> httpx.Response:
        body = {"mobile": mobile or self.mobile, "otp_token": otp_token}
        return self.world.post("/checkout/lookup", body, self.token)

    def check_out(self, visit_id: str, key: str | None = None, **changes: Any) -> httpx.Response:
        headers = {"Idempotency-Key": key or str(uuid.uuid4())}
        body = {"mobile": self.mobile} | changes
        return self.world.post(f"/visits/{visit_id}/check-out", body, self.token, headers)

    def force_out(
        self, visit_id: str, key: str | None = None, reason: str | None = "left_unseen", **more: Any
    ) -> httpx.Response:
        headers = {"Idempotency-Key": key or str(uuid.uuid4())}
        body = {"reason_code": reason} | more
        return self.world.post(f"/visits/{visit_id}/force-out", body, self.token, headers)

    def everyone_leaves(self) -> None:
        for visit in self.world.rows("SELECT id FROM visits WHERE status = 'checked_in'"):
            assert self.force_out(str(visit.id)).status_code == 200

    def count_visits(self) -> int:
        return int(self.world.rows("SELECT count(*) FROM visits")[0][0])
