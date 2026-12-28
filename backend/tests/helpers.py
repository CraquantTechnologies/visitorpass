"""Shared test helpers."""

import uuid
from dataclasses import dataclass, field
from typing import Any

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import Engine, Row, select, text

from app.db import tenant_session
from app.models import User
from app.providers.sms import DeliveryReceipt, SendResult, SmsProviderError
from app.security import utcnow
from app.services import provisioning
from app.services.sessions import start_admin_session
from app.services.tenant_settings import set_setting


@dataclass(frozen=True)
class TenantRef:
    tenant_id: uuid.UUID
    site_id: uuid.UUID


def create_tenant(owner_engine: Engine, name: str) -> TenantRef:
    """Provision a tenant and one site as the owner role.

    Row-level security is forced, so the owner sets the new tenant's id as the session
    tenant before inserting, like any other writer.
    """
    with owner_engine.connect() as conn:
        tenant_id = conn.execute(text("SELECT gen_random_uuid()")).scalar_one()
    with tenant_session(tenant_id, engine=owner_engine) as session:
        session.execute(
            text("INSERT INTO tenants (id, name, code) VALUES (:id, :name, :code)"),
            {"id": tenant_id, "name": name, "code": f"t-{tenant_id.hex[:12]}"},
        )
        site_id = session.execute(
            text("INSERT INTO sites (tenant_id, name) VALUES (:t, :name) RETURNING id"),
            {"t": tenant_id, "name": f"{name} main gate"},
        ).scalar_one()
    return TenantRef(tenant_id=tenant_id, site_id=site_id)


def tamper(owner_engine: Engine, tenant_id: uuid.UUID, sql: str, seq: int, **params: Any) -> None:
    """What an attacker with the owner role could do: switch off the guard trigger and edit."""
    trigger = "audit_events_no_update_delete"
    with tenant_session(tenant_id, engine=owner_engine) as session:
        session.execute(text(f"ALTER TABLE audit_events DISABLE TRIGGER {trigger}"))
        session.execute(text(sql), {"seq": seq, "t": tenant_id, **params})
        session.execute(text(f"ALTER TABLE audit_events ENABLE TRIGGER {trigger}"))


class FakeSms:
    """Records messages instead of sending them."""

    name = "fake"

    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []
        self.fail = False

    async def send(self, to: str, template: str, params: dict[str, str]) -> SendResult:
        if self.fail:
            raise SmsProviderError("down")
        self.sent.append((to, params["code"]))
        return SendResult(provider_message_id=str(len(self.sent)))

    def parse_receipt(self, payload: dict[str, Any]) -> DeliveryReceipt:
        raise NotImplementedError

    @property
    def last_code(self) -> str:
        return self.sent[-1][1]


def wrong(code: str) -> str:
    """A six-digit code that is certainly not this one."""
    return f"{(int(code) + 1) % 10**6:06d}"


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@dataclass
class GuardRef:
    user_id: uuid.UUID
    user_code: str
    pin: str
    mobile: str


@dataclass
class World:
    """One tenant with a site, two gates, a guard with a settled PIN and an admin.

    The app under test runs as the restricted app role. The owner engine only provisions, and
    moves stored times into the past in place of waiting.
    """

    client: TestClient
    sms: FakeSms
    app_engine: Engine
    owner_engine: Engine
    tenant_id: uuid.UUID
    tenant_code: str
    site_id: uuid.UUID
    gate_id: uuid.UUID
    other_gate_id: uuid.UUID
    guard: GuardRef
    admin_id: uuid.UUID
    device: uuid.UUID = field(default_factory=uuid.uuid4)

    def add_guard(self, *, settled: bool = True, mobile: str | None = None) -> GuardRef:
        return add_guard(
            self.owner_engine, self.tenant_id, self.site_id, settled=settled, mobile=mobile
        )

    # requests

    def post(
        self,
        path: str,
        body: Any = None,
        token: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        headers = (headers or {}) | (bearer(token) if token else {})
        response: httpx.Response = self.client.post(f"/api/v1{path}", json=body, headers=headers)
        return response

    def patch(self, path: str, body: Any, token: str | None = None) -> httpx.Response:
        headers = bearer(token) if token else {}
        response: httpx.Response = self.client.patch(f"/api/v1{path}", json=body, headers=headers)
        return response

    def get(self, path: str, token: str | None = None) -> httpx.Response:
        headers = bearer(token) if token else {}
        response: httpx.Response = self.client.get(f"/api/v1{path}", headers=headers)
        return response

    def login(
        self,
        guard: GuardRef | None = None,
        *,
        pin: str | None = None,
        device: uuid.UUID | None = None,
        tenant_code: str | None = None,
    ) -> httpx.Response:
        guard = guard or self.guard
        return self.post(
            "/auth/login",
            {
                "tenant_code": tenant_code or self.tenant_code,
                "user_code": guard.user_code,
                "pin": pin or guard.pin,
                "device_id": str(device or self.device),
            },
        )

    def pending(self, guard: GuardRef | None = None, *, device: uuid.UUID | None = None) -> str:
        response = self.login(guard, device=device)
        assert response.status_code == 200, response.text
        return str(response.json()["pending_token"])

    def verify(self, pending: str, **body: str) -> httpx.Response:
        return self.post("/auth/otp/verify", {"pending_token": pending, **body})

    def sign_in(
        self, guard: GuardRef | None = None, *, device: uuid.UUID | None = None
    ) -> dict[str, Any]:
        pending = self.pending(guard, device=device)
        response = self.verify(pending, otp=self.sms.last_code)
        assert response.status_code == 200, response.text
        return dict(response.json())

    def refresh(self, refresh_token: str) -> httpx.Response:
        return self.post("/auth/refresh", {"refresh_token": refresh_token})

    def set(self, name: str, value: str) -> None:
        """Change a client setting, as the command-line tool does."""
        set_setting(self.owner_engine, self.tenant_id, name, value)

    def admin_token(self) -> str:
        return open_admin_session(self.app_engine, self.tenant_id, self.admin_id)

    # database

    def rows(self, sql: str, **params: Any) -> list[Row[Any]]:
        with tenant_session(self.tenant_id, engine=self.app_engine) as session:
            return list(session.execute(text(sql), params).all())

    def as_owner(self, sql: str, **params: Any) -> None:
        with tenant_session(self.tenant_id, engine=self.owner_engine) as session:
            session.execute(text(sql), params)

    def actions(self) -> list[str]:
        return [r.action for r in self.rows("SELECT action FROM audit_events ORDER BY seq")]

    def last_event(self) -> Row[Any]:
        return self.rows("SELECT * FROM audit_events ORDER BY seq DESC LIMIT 1")[0]


def open_admin_session(engine: Engine, tenant_id: uuid.UUID, admin_id: uuid.UUID) -> str:
    """An access token without the steps of signing in, which tests/admin.py goes through."""
    with tenant_session(tenant_id, engine=engine) as session:
        user = session.scalars(select(User).where(User.id == admin_id)).one()
        return start_admin_session(session, user, utcnow()).access_token


def add_guard(
    owner_engine: Engine,
    tenant_id: uuid.UUID,
    site_id: uuid.UUID,
    *,
    settled: bool = True,
    mobile: str | None = None,
) -> GuardRef:
    """Create a guard. settled skips the forced PIN change, so the temporary PIN stays valid."""
    user_code = f"g-{uuid.uuid4().hex[:8]}"
    mobile = mobile or f"+919{uuid.uuid4().int % 10**9:09d}"
    user = provisioning.create_user(
        owner_engine,
        tenant_id,
        role="guard",
        user_code=user_code,
        name="Test Guard",
        site_id=site_id,
        mobile=mobile,
    )
    assert user.temporary_pin is not None
    if settled:
        with tenant_session(tenant_id, engine=owner_engine) as session:
            session.execute(
                text("UPDATE users SET must_change_pin = false WHERE id = :id"), {"id": user.id}
            )
    return GuardRef(user.id, user_code, user.temporary_pin, mobile)
