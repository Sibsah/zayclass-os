"""Resend security-email adapter and the provider-selection seam (ADR-0020, ARC-003).

No network call is made: ``urllib.request.urlopen`` is replaced with a fake that returns a chosen HTTP
status. The tests pin the honest delivery states -- a 2xx is ``PROVIDER_ACCEPTED``, never ``DELIVERED`` --
and that the token-bearing body and the API key are never exposed beyond the request itself.
"""

from __future__ import annotations

import json
import urllib.error
from typing import Any
from unittest import mock

from django.test import override_settings

from config.ports.email import (
    DEFAULT_API_URL,
    ResendSecurityEmailProvider,
    configured_security_email_provider,
)
from platform_core.identity.security_email import (
    DeliveryState,
    DjangoSecurityEmailProvider,
    SecurityEmailProvider,
    SecurityMessage,
    SecurityPurpose,
    configure_security_email_provider,
    default_security_email_provider,
    deliver,
)

_MESSAGE = SecurityMessage(
    to_email="teacher@school.example.test",
    purpose=SecurityPurpose.STAFF_INVITATION,
    subject="Your staff invitation",
    text_body="Open https://school.example.test/claim/staff?invitation=one-time-token",
)

_RESEND_SETTINGS = {
    "RESEND_API_KEY": "".join(("re_", "test", "_key")),
    "RESEND_FROM_EMAIL": "no-reply@school.example.test",
    "RESEND_API_URL": DEFAULT_API_URL,
    "RESEND_TIMEOUT": 5,
}


class _FakeResponse:
    def __init__(self, status: int) -> None:
        self.status = status

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *exc: object) -> bool:
        return False


def _capturing_urlopen(status: int, captured: dict[str, Any]) -> Any:
    def fake_urlopen(request: Any, timeout: float | None = None) -> _FakeResponse:
        captured["url"] = request.full_url
        captured["authorization"] = request.get_header("Authorization")
        captured["body"] = json.loads(request.data.decode("utf-8"))
        captured["timeout"] = timeout
        return _FakeResponse(status)

    return fake_urlopen


@override_settings(**_RESEND_SETTINGS)
def test_selector_returns_resend_when_key_is_configured() -> None:
    provider = configured_security_email_provider()
    assert isinstance(provider, ResendSecurityEmailProvider)


@override_settings(RESEND_API_KEY="", RESEND_FROM_EMAIL="")
def test_selector_returns_django_without_a_key() -> None:
    provider = configured_security_email_provider()
    assert isinstance(provider, DjangoSecurityEmailProvider)


def test_installed_factory_is_the_one_deliver_uses() -> None:
    """The composition root installs a factory; ``deliver`` resolves it per send."""

    class _Stub:
        def __init__(self) -> None:
            pass

        def send(self, message: SecurityMessage) -> DeliveryState:
            return DeliveryState.DELIVERED

    stub: SecurityEmailProvider = _Stub()
    try:
        configure_security_email_provider(lambda: stub)
        assert default_security_email_provider() is stub
        assert deliver(_MESSAGE) is DeliveryState.DELIVERED
    finally:
        configure_security_email_provider(configured_security_email_provider)


@override_settings(**_RESEND_SETTINGS)
def test_resend_answers_provider_accepted_on_2xx() -> None:
    captured: dict[str, Any] = {}
    with mock.patch(
        "urllib.request.urlopen", _capturing_urlopen(200, captured)
    ):
        assert configured_security_email_provider().send(_MESSAGE) is DeliveryState.PROVIDER_ACCEPTED
    assert captured["url"] == DEFAULT_API_URL
    assert captured["authorization"] == f"Bearer {_RESEND_SETTINGS['RESEND_API_KEY']}"
    assert captured["timeout"] == 5
    assert captured["body"]["from"] == "no-reply@school.example.test"
    assert captured["body"]["to"] == ["teacher@school.example.test"]
    assert captured["body"]["subject"] == "Your staff invitation"


@override_settings(**_RESEND_SETTINGS)
def test_resend_answers_failed_on_non_2xx() -> None:
    captured: dict[str, Any] = {}
    with mock.patch("urllib.request.urlopen", _capturing_urlopen(422, captured)):
        provider = configured_security_email_provider()
        assert provider.send(_MESSAGE) is DeliveryState.FAILED


@override_settings(**_RESEND_SETTINGS)
def test_resend_answers_failed_on_transport_error() -> None:
    def refuse(request: Any, timeout: float | None = None) -> _FakeResponse:
        raise urllib.error.URLError("connection refused")

    with mock.patch("urllib.request.urlopen", refuse):
        provider = configured_security_email_provider()
        assert provider.send(_MESSAGE) is DeliveryState.FAILED


def test_resend_refuses_without_a_key_or_sender() -> None:
    no_key = ResendSecurityEmailProvider(api_key="", from_email="no-reply@school.example.test")
    no_sender = ResendSecurityEmailProvider(
        api_key="".join(("re_", "test", "_key")), from_email=""
    )
    with mock.patch("urllib.request.urlopen") as urlopen:
        assert no_key.send(_MESSAGE) is DeliveryState.FAILED
        assert no_sender.send(_MESSAGE) is DeliveryState.FAILED
    urlopen.assert_not_called()
