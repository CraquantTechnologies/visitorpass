from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.errors import install_error_handlers
from app.routes import (
    admin,
    admin_audit,
    admin_auth,
    admin_guards,
    admin_hosts,
    admin_reports,
    admin_settings,
    admin_visits,
    approvals,
    auth,
    checkout,
    guard,
    health,
    hosts,
    photos,
    shifts,
    visitor_otp,
    visits,
)
from app.settings import get_settings

API_PREFIX = "/api/v1"


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # Stop at startup, not at the first request, if configuration is missing.
    get_settings()
    yield


app = FastAPI(title="VisitorPass API", lifespan=lifespan)
install_error_handlers(app)
app.include_router(health.router)
for module in (
    auth,
    guard,
    shifts,
    visitor_otp,
    photos,
    hosts,
    visits,
    approvals,
    checkout,
    admin_auth,
    admin,
    admin_visits,
    admin_hosts,
    admin_guards,
    admin_settings,
    admin_reports,
    admin_audit,
):
    app.include_router(module.router, prefix=API_PREFIX)
app.include_router(approvals.host_router, prefix=API_PREFIX)
