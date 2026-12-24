"""One JSON problem format for every error, with a stable code the frontend translates."""

from collections.abc import Mapping
from dataclasses import dataclass, field

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic_core import to_jsonable_python
from starlette.exceptions import HTTPException

_NO_STORE = {"Cache-Control": "no-store"}


@dataclass(frozen=True)
class Refusal:
    """A service's "no".

    Services return it from inside tenant_session, so counters and audit rows commit; the
    route raises it afterwards. Raising inside the transaction would roll them back.
    """

    status: int
    code: str
    # Extra fields for the reply. It can say when and where, so never log it.
    details: Mapping[str, object] | None = field(default=None, repr=False, compare=False)


class ApiError(Exception):
    def __init__(self, refusal: Refusal) -> None:
        super().__init__(refusal.code)
        self.refusal = refusal


def unwrap[T](result: T | Refusal) -> T:
    """Return a service's result, or raise its refusal. Call it after the transaction."""
    if isinstance(result, Refusal):
        raise ApiError(result)
    return result


def _problem(status: int, code: str, **extra: object) -> JSONResponse:
    return JSONResponse(
        {"type": "about:blank", "status": status, "code": code, **extra},
        status_code=status,
        headers=_NO_STORE,
        media_type="application/problem+json",
    )


async def _api_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ApiError)  # noqa: S101
    details = to_jsonable_python(dict(exc.refusal.details or {}))
    return _problem(exc.refusal.status, exc.refusal.code, **details)


async def _http_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, HTTPException)  # noqa: S101
    return _problem(exc.status_code, f"http_{exc.status_code}")


async def _validation_error(_: Request, exc: Exception) -> JSONResponse:
    # FastAPI's own handler echoes the input, which can be a PIN. Say where and what only.
    assert isinstance(exc, RequestValidationError)  # noqa: S101
    errors = [{"loc": list(e["loc"]), "type": e["type"]} for e in exc.errors()]
    return _problem(422, "validation_error", errors=errors)


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ApiError, _api_error)
    app.add_exception_handler(HTTPException, _http_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
