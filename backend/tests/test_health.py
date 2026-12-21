import asyncio

import httpx

from app.main import app


def test_healthz_returns_ok() -> None:
    async def call() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.get("/healthz")

    response = asyncio.run(call())

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
