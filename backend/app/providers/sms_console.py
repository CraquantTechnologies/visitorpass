"""Development SMS "provider": prints the message to the terminal instead of sending it.

The one place an OTP or a host's link appears in clear. Settings refuse it unless
APP_ENV=local. It prints to stdout and never uses logging, so a log collector cannot pick
them up.
"""

import uuid
from collections.abc import Mapping
from typing import Any

from app.providers.sms import DeliveryReceipt, SendResult


class ConsoleSmsProvider:
    name = "console"

    def __init__(self, texts: Mapping[str, str]) -> None:
        self._texts = texts

    async def send(self, to: str, template: str, params: dict[str, str]) -> SendResult:
        print(f"[sms to {to}] {self._texts[template].format(**params)}", flush=True)
        return SendResult(provider_message_id=str(uuid.uuid4()))

    def parse_receipt(self, payload: dict[str, Any]) -> DeliveryReceipt:
        raise NotImplementedError("the console provider has no delivery receipts")
