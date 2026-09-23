"""Security-email adapter: Resend. Composition root only.

The port lives in ``platform_core.identity.security_email``; this module is the deployment adapter that
reaches Resend's HTTPS API. It sits in the composition root because the vendor name and the network call
must not appear in ``platform_core`` or ``domains`` (ARC-003). No vendor SDK is added: the submission is
one HTTPS POST built from the standard library.

Delivery is honest (ADR-0020). A 2xx response from Resend means the provider accepted the message for
delivery, so this adapter returns ``PROVIDER_ACCEPTED`` and never ``DELIVERED``. A missing API key, a
transport error, a timeout or a non-2xx response is ``FAILED``. The message body (which carries the
one-time token) and the API key are never logged.
"""

from __future__ import annotations

import json
import urllib.request
from collections.abc import Callable

from django.conf import settings  # type: ignore[import-untyped]

from platform_core.identity.security_email import (
    DeliveryState,
    DjangoSecurityEmailProvider,
    SecurityEmailProvider,
    SecurityMessage,
)

DEFAULT_API_URL = "https://api.resend.com/emails"


def _setting(name: str, default: str = "") -> str:
    value = getattr(settings, name, default)
    return str(value).strip() if value is not None else default


class ResendSecurityEmailProvider:
    """Submit one security message through Resend's HTTPS API.

    ``api_key``, ``from_email``, ``api_url`` and ``timeout`` are supplied by the selector below from
    settings so every value is overridable in a test without a network call.
    """

    def __init__(
        self,
        *,
        api_key: str,
        from_email: str,
        api_url: str = DEFAULT_API_URL,
        timeout: float = 10.0,
    ) -> None:
        self._api_key = api_key
        self._from_email = from_email
        self._api_url = api_url
        self._timeout = timeout

    def send(self, message: SecurityMessage) -> DeliveryState:
        if not self._api_key or not self._from_email:
            return DeliveryState.FAILED
        payload = json.dumps(
            {
                "from": self._from_email,
                "to": [message.to_email],
                "subject": message.subject,
                "text": message.text_body,
            }
        ).encode("utf-8")
        request = urllib.request.Request(  # noqa: S310 - operator-configured URL, never user input
            self._api_url,
            data=payload,
            method="POST",
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        try:
            # The URL is operator configuration, not user input, so no untrusted host is reachable.
            with urllib.request.urlopen(  # noqa: S310 - operator-configured URL, never user input
                request, timeout=self._timeout
            ) as response:
                status = int(response.status)
        except Exception:
            # Any transport failure, timeout or non-2xx response is an honest FAILED. The exception is
            # not re-raised and its text is not surfaced: it can contain the request URL or credentials.
            return DeliveryState.FAILED
        if 200 <= status < 300:
            return DeliveryState.PROVIDER_ACCEPTED
        return DeliveryState.FAILED


def configured_security_email_provider() -> SecurityEmailProvider:
    """The provider the process should use, chosen by configuration.

    A configured ``RESEND_API_KEY`` selects the Resend adapter; otherwise the Django backend is used
    (console in development, locmem in tests). The composition root installs this factory at startup, so
    the kernel never names a vendor and an unconfigured deployment keeps the development default.
    """
    api_key = _setting("RESEND_API_KEY")
    if not api_key:
        return DjangoSecurityEmailProvider()
    from_email = _setting("RESEND_FROM_EMAIL") or _setting(
        "DEFAULT_FROM_EMAIL", "no-reply@localhost"
    )
    return ResendSecurityEmailProvider(
        api_key=api_key,
        from_email=from_email,
        api_url=_setting("RESEND_API_URL", DEFAULT_API_URL),
        timeout=float(_setting("RESEND_TIMEOUT", "10") or "10"),
    )


ProviderFactory = Callable[[], SecurityEmailProvider]

__all__ = [
    "DEFAULT_API_URL",
    "ProviderFactory",
    "ResendSecurityEmailProvider",
    "configured_security_email_provider",
]
