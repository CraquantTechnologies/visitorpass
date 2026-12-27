"""An admin who signs in through the API, for tests."""

import base64
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.security import utcnow
from app.services.admins import reset_password
from app.totp import code_at, step_at
from tests.helpers import World

PASSWORD = "correct horse battery"  # noqa: S105


def new_password(world: World, user_code: str = "admin") -> str:
    """A new temporary password, as vp reset-admin-password gives."""
    password = reset_password(world.owner_engine, world.tenant_id, user_code)
    assert password is not None
    return password


@dataclass
class Admin:
    """The world's admin. Codes come from the secret the API showed, as in a real app."""

    world: World
    password: str
    user_code: str = "admin"
    secret: bytes = b""
    recovery_codes: list[str] = field(default_factory=list)

    @classmethod
    def begin(cls, world: World) -> "Admin":
        return cls(world, new_password(world))

    @classmethod
    def enrolled(cls, world: World) -> "Admin":
        """Has a password and an authenticator, with a last code of a minute ago."""
        admin = cls.begin(world)
        admin.first_sign_in()
        admin.pass_time()
        return admin

    def post(self, step: str, body: dict[str, Any] | None = None) -> httpx.Response:
        return self.world.post(f"/admin/auth/{step}", body)

    def login(self, password: str | None = None, **body: str) -> httpx.Response:
        typed = {
            "tenant_code": self.world.tenant_code,
            "user_code": self.user_code,
            "password": password or self.password,
        }
        return self.post("login", typed | body)

    def pending(self) -> str:
        response = self.login()
        assert response.status_code == 200, response.text
        return str(response.json()["pending_token"])

    def set_password(self, pending: str, password: str = PASSWORD) -> httpx.Response:
        response = self.post("password", {"pending_token": pending, "new_password": password})
        if response.status_code == 200:
            self.password = password
        return response

    def start(self, pending: str) -> str:
        """Scan the new secret and return the next pending token."""
        response = self.post("totp/start", {"pending_token": pending})
        assert response.status_code == 200, response.text
        self.secret = base64.b32decode(response.json()["secret"])
        return str(response.json()["pending_token"])

    def confirm(self, pending: str, code: str | None = None) -> httpx.Response:
        response = self.post(
            "totp/confirm", {"pending_token": pending, "code": code or self.code()}
        )
        if response.status_code == 200:
            self.recovery_codes = response.json()["recovery_codes"]
        return response

    def finish(self, pending: str) -> httpx.Response:
        return self.post("totp/finish", {"pending_token": pending})

    def first_sign_in(self) -> dict[str, Any]:
        pending = str(self.set_password(self.pending()).json()["pending_token"])
        confirmed = self.confirm(self.start(pending))
        assert confirmed.status_code == 200, confirmed.text
        response = self.finish(confirmed.json()["pending_token"])
        assert response.status_code == 200, response.text
        return dict(response.json())

    def code(self, steps: int = 0) -> str:
        """The code the app shows now, or that many 30-second steps away."""
        return code_at(self.secret, step_at(utcnow()) + steps)

    def wrong_code(self) -> str:
        near = {self.code(steps) for steps in range(-3, 4)}
        return next(
            c
            for c in ("000000", "111111", "222222", *map(str, range(300000, 300009)))
            if c not in near
        )

    def verify(self, pending: str, **body: str) -> httpx.Response:
        return self.post("verify", {"pending_token": pending, **(body or {"code": self.code()})})

    def sign_in(self) -> dict[str, Any]:
        response = self.verify(self.pending())
        assert response.status_code == 200, response.text
        self.pass_time()
        return dict(response.json())

    def refresh(self, token: str) -> httpx.Response:
        return self.post("refresh", {"refresh_token": token})

    def me(self, token: str) -> httpx.Response:
        return self.world.get("/admin/me", token)

    # moving stored times, in place of waiting

    def pass_time(self) -> None:
        """Let the current code be used again, as if the last one was a minute ago."""
        self.world.as_owner("UPDATE admin_credentials SET totp_last_step = totp_last_step - 4")

    def unlock(self) -> None:
        self.world.as_owner(
            "UPDATE users SET locked_until = now() - interval '1 second' "
            "WHERE locked_until IS NOT NULL"
        )

    def row(self) -> Any:
        return self.world.rows(
            "SELECT c.*, u.failed_attempts, u.locked_until FROM admin_credentials c "
            "JOIN users u ON u.id = c.user_id WHERE u.user_code = :code",
            code=self.user_code,
        )[0]


def outcome(response: httpx.Response) -> tuple[int, str]:
    return response.status_code, str(response.json().get("code"))
