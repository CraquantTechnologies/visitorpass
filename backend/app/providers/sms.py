"""SMS provider interface. See "SMS provider interface and fallback" in docs/design.md."""

from dataclasses import dataclass
from typing import Any, Literal, Protocol


class SmsProviderError(Exception):
    """The provider did not accept the message."""


@dataclass(frozen=True)
class SendResult:
    provider_message_id: str


@dataclass(frozen=True)
class DeliveryReceipt:
    provider_message_id: str
    status: Literal["delivered", "failed"]


class SmsProvider(Protocol):
    name: str

    async def send(self, to: str, template: str, params: dict[str, str]) -> SendResult:
        """Send one templated message. Raises SmsProviderError if it is not accepted."""
        ...

    def parse_receipt(self, payload: dict[str, Any]) -> DeliveryReceipt:
        """Turn the provider's webhook payload into a common receipt."""
        ...
