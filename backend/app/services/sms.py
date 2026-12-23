"""Picks the SMS provider and sends messages through it. Routes never call a provider."""

import asyncio
import logging
from functools import lru_cache

from app.providers.sms import SmsProvider, SmsProviderError
from app.providers.sms_console import ConsoleSmsProvider
from app.settings import get_settings

logger = logging.getLogger(__name__)

SEND_TIMEOUT_SECONDS = 5
# The DLT template for one-time codes (docs/design.md, Templates).
OTP_TEMPLATE = "otp_entry"


@lru_cache
def get_sms_provider() -> SmsProvider:
    providers = {"console": ConsoleSmsProvider}
    return providers[get_settings().sms_backend]()


async def send_otp(provider: SmsProvider, mobile: str, code: str) -> bool:
    """Send a code and say whether the provider accepted it. Never logs the mobile or code."""
    try:
        async with asyncio.timeout(SEND_TIMEOUT_SECONDS):
            await provider.send(mobile, OTP_TEMPLATE, {"code": code})
    except (SmsProviderError, TimeoutError) as exc:
        logger.warning("SMS provider %s failed: %s", provider.name, type(exc).__name__)
        return False
    return True
