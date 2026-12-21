from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.routes import health
from app.settings import get_settings


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # Stop at startup, not at the first request, if configuration is missing.
    get_settings()
    yield


app = FastAPI(title="VisitorPass API", lifespan=lifespan)
app.include_router(health.router)
