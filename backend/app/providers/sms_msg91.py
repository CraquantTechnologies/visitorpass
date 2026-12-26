"""MSG91, "Send SMS" with a template (https://docs.msg91.com/sms/send-sms).

UNPROVEN marks what the official docs do not settle. Check those in the provider trial (step
10). The request is built only in _request and a success is recognised only in _accepted.
"""

from collections.abc import Mapping
from typing import Any

import httpx

from app.providers.sms import DeliveryReceipt, SendResult, SmsProviderError
from app.providers.sms_http import JsonPoster, Reply

URL = "https://control.msg91.com/api/v5/flow"
# UNPROVEN: the current docs say template_id, an older official page says flow_id.
TEMPLATE_FIELD = "template_id"


class Msg91Provider:
    name = "msg91"

    def __init__(
        self,
        *,
        auth_key: str,
        templates: Mapping[str, str],
        sender_id: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._auth_key = auth_key
        self._templates = templates
        self._sender_id = sender_id
        self._http = JsonPoster(transport)

    def _request(self, to: str, template: str, params: dict[str, str]) -> dict[str, Any]:
        body: dict[str, Any] = {
            TEMPLATE_FIELD: self._templates[template],
            # Off: MSG91 must not replace the host's link with one of its own.
            "short_url": "0",
            "recipients": [
                {
                    # UNPROVEN: whether a + is accepted. Every example leaves it out.
                    "mobiles": to.removeprefix("+"),
                    # The template must name its variables exactly like this, in small letters.
                    **params,
                }
            ],
        }
        # UNPROVEN: mandatory on the older page, absent from the current one.
        if self._sender_id is not None:
            body["sender"] = self._sender_id
        return body

    @staticmethod
    def _accepted(reply: Reply) -> bool:
        # UNPROVEN: neither the HTTP status nor the body of an error is documented for this
        # call (an older page shows type "error"), so only the documented success counts.
        return reply.status == 200 and reply.body.get("type") == "success"

    async def send(self, to: str, template: str, params: dict[str, str]) -> SendResult:
        headers = {"authkey": self._auth_key, "accept": "application/json"}
        reply = await self._http.post(URL, headers, self._request(to, template, params))
        if not self._accepted(reply):
            # Not the provider's own text: it could repeat the number.
            raise SmsProviderError(f"refused, HTTP {reply.status}")
        return SendResult(provider_message_id=str(reply.body.get("message", "")))

    def parse_receipt(self, payload: dict[str, Any]) -> DeliveryReceipt:
        raise NotImplementedError("delivery receipts come with a later slice")
