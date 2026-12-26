"""Picks the SMS provider and sends messages through it. Routes never call a provider."""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache

from app.providers.sms import SmsProvider, SmsProviderError
from app.providers.sms_console import ConsoleSmsProvider
from app.providers.sms_fast2sms import Fast2SmsProvider, Fast2SmsTemplate
from app.providers.sms_msg91 import Msg91Provider
from app.settings import Settings, get_settings, placeholders

logger = logging.getLogger(__name__)

# For each provider, so that a slow primary leaves the fallback its full time.
SEND_TIMEOUT_SECONDS = 5
# The DLT templates (docs/design.md, Templates).
OTP_TEMPLATE = "otp_entry"
APPROVAL_TEMPLATE = "approval_request"


@dataclass(frozen=True)
class SmsChain:
    """Providers in the order to try them. The next one is used only if the last one failed."""

    providers: tuple[SmsProvider, ...]


SmsRoute = SmsProvider | SmsChain


def _console(settings: Settings) -> SmsProvider:
    return ConsoleSmsProvider(
        {
            OTP_TEMPLATE: settings.sms_text_otp_entry,
            APPROVAL_TEMPLATE: settings.sms_text_approval_request,
        }
    )


# Settings has already refused a provider without its keys, sender and templates.


def _msg91(settings: Settings) -> SmsProvider:
    assert settings.msg91_auth_key is not None  # noqa: S101
    assert settings.msg91_template_otp_entry is not None  # noqa: S101
    assert settings.msg91_template_approval_request is not None  # noqa: S101
    return Msg91Provider(
        auth_key=settings.msg91_auth_key.get_secret_value(),
        sender_id=settings.msg91_sender_id,
        templates={
            OTP_TEMPLATE: settings.msg91_template_otp_entry,
            APPROVAL_TEMPLATE: settings.msg91_template_approval_request,
        },
    )


def _fast2sms(settings: Settings) -> SmsProvider:
    assert settings.fast2sms_api_key is not None  # noqa: S101
    assert settings.fast2sms_sender_id is not None  # noqa: S101
    assert settings.fast2sms_message_otp_entry is not None  # noqa: S101
    assert settings.fast2sms_message_approval_request is not None  # noqa: S101
    return Fast2SmsProvider(
        api_key=settings.fast2sms_api_key.get_secret_value(),
        sender_id=settings.fast2sms_sender_id,
        templates={
            OTP_TEMPLATE: Fast2SmsTemplate(
                settings.fast2sms_message_otp_entry, placeholders(settings.sms_text_otp_entry)
            ),
            APPROVAL_TEMPLATE: Fast2SmsTemplate(
                settings.fast2sms_message_approval_request,
                placeholders(settings.sms_text_approval_request),
            ),
        },
    )


_PROVIDERS: dict[str, Callable[[Settings], SmsProvider]] = {
    "console": _console,
    "msg91": _msg91,
    "fast2sms": _fast2sms,
}


def sms_route(settings: Settings) -> SmsRoute:
    """The primary provider, with the fallback behind it if one is set."""
    primary = _PROVIDERS[settings.sms_backend](settings)
    if settings.sms_fallback_backend is None:
        return primary
    return SmsChain((primary, _PROVIDERS[settings.sms_fallback_backend](settings)))


@lru_cache
def get_sms_provider() -> SmsRoute:
    return sms_route(get_settings())


async def _send(route: SmsRoute, mobile: str, template: str, params: dict[str, str]) -> str | None:
    """Send a message and return the name of the provider that accepted it, or None.

    Never logs the mobile or the values. A provider that timed out may still deliver, so a
    message can arrive twice.
    """
    for provider in route.providers if isinstance(route, SmsChain) else (route,):
        try:
            async with asyncio.timeout(SEND_TIMEOUT_SECONDS):
                await provider.send(mobile, template, params)
        except (SmsProviderError, TimeoutError) as exc:
            logger.warning("SMS provider %s failed: %s", provider.name, type(exc).__name__)
        else:
            return provider.name
    return None


async def send_otp(route: SmsRoute, mobile: str, code: str) -> bool:
    """Send a code and say whether a provider accepted it."""
    return await _send(route, mobile, OTP_TEMPLATE, {"code": code}) is not None


async def send_approval_link(route: SmsRoute, mobile: str, site: str, link: str) -> str | None:
    """Send a host their link and return the provider that accepted it, or None.

    It names the site and not the visitor: that name is free text and could hold a mobile.
    """
    return await _send(route, mobile, APPROVAL_TEMPLATE, {"site": site, "link": link})
