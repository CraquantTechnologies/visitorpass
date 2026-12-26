"""Fast2SMS, DLT route (https://docs.fast2sms.com/reference/dlt-sms-single.md).

UNPROVEN marks what the official docs do not settle. Check those in the provider trial (step
10). The request is built only in _request and a success is recognised only in _accepted.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import httpx

from app.mobile import indian_digits
from app.providers.sms import DeliveryReceipt, SendResult, SmsProviderError
from app.providers.sms_http import JsonPoster, Reply

URL = "https://www.fast2sms.com/dev/bulkV2"
_SEPARATOR = "|"


@dataclass(frozen=True)
class Fast2SmsTemplate:
    message_id: int
    # Values are sent without names, so they must follow the order of the approved text.
    variables: Sequence[str]


class Fast2SmsProvider:
    name = "fast2sms"

    def __init__(
        self,
        *,
        api_key: str,
        sender_id: str,
        templates: Mapping[str, Fast2SmsTemplate],
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._api_key = api_key
        self._sender_id = sender_id
        self._templates = templates
        self._http = JsonPoster(transport)

    def _request(self, to: str, template: str, params: dict[str, str]) -> dict[str, Any]:
        # UNPROVEN: numbers outside India are not mentioned in the docs, so none is sent.
        number = indian_digits(to)
        if number is None:
            raise SmsProviderError("not an Indian number")
        chosen = self._templates[template]
        # A separator inside a value would shift all the values after it.
        values = [params[name].replace(_SEPARATOR, " ") for name in chosen.variables]
        return {
            "route": "dlt",
            "sender_id": self._sender_id,
            "message": chosen.message_id,
            "variables_values": _SEPARATOR.join(values),
            "numbers": number,
        }

    @staticmethod
    def _accepted(reply: Reply) -> bool:
        # UNPROVEN: errors are documented as 400, 401 or 403, but not their body, so only the
        # documented success counts.
        return reply.status == 200 and reply.body.get("return") is True

    async def send(self, to: str, template: str, params: dict[str, str]) -> SendResult:
        body = self._request(to, template, params)
        reply = await self._http.post(URL, {"Authorization": self._api_key}, body)
        if not self._accepted(reply):
            # Not the provider's own text: it could repeat the number.
            raise SmsProviderError(f"refused, HTTP {reply.status}")
        return SendResult(provider_message_id=str(reply.body.get("request_id", "")))

    def parse_receipt(self, payload: dict[str, Any]) -> DeliveryReceipt:
        raise NotImplementedError("delivery receipts come with a later slice")
