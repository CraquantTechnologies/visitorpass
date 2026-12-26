"""One HTTP request to an SMS provider, shared by the MSG91 and Fast2SMS adapters.

Nothing here logs, and no error holds the number, the message or the key. httpx itself logs
the method, URL and status only, so an adapter must never put any of those in the URL.
"""

import ssl
from dataclasses import dataclass
from typing import Any

import httpx

from app.providers.sms import SmsProviderError

# app.services.sms stops the whole send after 5 seconds; this is only a second safety net.
_TIMEOUT_SECONDS = 5


@dataclass(frozen=True)
class Reply:
    status: int
    body: dict[str, Any]


class JsonPoster:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        # Loading the certificates is slow, so it happens once and not for each message.
        self._ssl: ssl.SSLContext = httpx.create_ssl_context()
        self._transport = transport

    async def post(self, url: str, headers: dict[str, str], body: dict[str, Any]) -> Reply:
        """Send JSON and read a JSON object back. Anything else raises SmsProviderError."""
        try:
            async with httpx.AsyncClient(
                transport=self._transport, verify=self._ssl, timeout=_TIMEOUT_SECONDS
            ) as client:
                response = await client.post(url, headers=headers, json=body)
        except httpx.HTTPError as exc:
            raise SmsProviderError(type(exc).__name__) from None
        try:
            parsed = response.json()
        except ValueError:
            parsed = None
        if not isinstance(parsed, dict):
            raise SmsProviderError(f"unreadable reply, HTTP {response.status_code}")
        return Reply(response.status_code, parsed)
