"""Startup validation refuses insecure production posture."""

from __future__ import annotations

from unittest import mock

import pytest
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.test import override_settings

from config.startup import validate_production_settings


@override_settings(DEBUG=True)
def test_startup_rejects_debug() -> None:
    with pytest.raises(ImproperlyConfigured, match="DEBUG"):
        validate_production_settings()


_LONG_KEY = "abcdefghijklmnopqrstuvwxyz012345"


@override_settings(
    DEBUG=False,
    **{"SECRET_KEY": "django-insecure-" + _LONG_KEY},
    ALLOWED_HOSTS=["school.example.test"],
)
def test_startup_rejects_insecure_secret() -> None:
    with pytest.raises(ImproperlyConfigured, match="SECRET_KEY"):
        validate_production_settings()


@override_settings(
    DEBUG=False,
    **{"SECRET_KEY": _LONG_KEY},
    ALLOWED_HOSTS=["*"],
)
def test_startup_rejects_wildcard_hosts() -> None:
    with pytest.raises(ImproperlyConfigured, match="ALLOWED_HOSTS"):
        validate_production_settings()


@override_settings(
    DEBUG=False,
    **{"SECRET_KEY": _LONG_KEY},
    ALLOWED_HOSTS=["school.example.test"],
)
def test_startup_rejects_sqlite() -> None:
    with (
        mock.patch.dict(settings.DATABASES["default"], {"ENGINE": "django.db.backends.sqlite3"}),
        pytest.raises(ImproperlyConfigured, match="SQLite"),
    ):
        validate_production_settings()


@override_settings(
    DEBUG=False,
    **{"SECRET_KEY": _LONG_KEY},
    ALLOWED_HOSTS=["school.example.test"],
    STORAGE_BACKEND="local",
)
def test_startup_rejects_local_storage() -> None:
    with pytest.raises(ImproperlyConfigured, match="STORAGE_BACKEND"):
        validate_production_settings()


@override_settings(
    DEBUG=False,
    **{"SECRET_KEY": _LONG_KEY},
    ALLOWED_HOSTS=["school.example.test"],
    STORAGE_BACKEND="s3",
)
def test_startup_rejects_console_email_backend() -> None:
    """A console/locmem backend in production would report SUBMITTED for mail that never left."""
    with (
        override_settings(
            EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
            DEFAULT_FROM_EMAIL="no-reply@school.example.test",
            RESEND_API_KEY="",
            RESEND_FROM_EMAIL="",
        ),
        pytest.raises(ImproperlyConfigured, match="EMAIL_BACKEND"),
    ):
        validate_production_settings()


@override_settings(
    DEBUG=False,
    **{"SECRET_KEY": _LONG_KEY},
    ALLOWED_HOSTS=["school.example.test"],
    STORAGE_BACKEND="s3",
)
def test_startup_rejects_missing_email_from_address() -> None:
    with (
        override_settings(
            EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend",
            DEFAULT_FROM_EMAIL="",
            RESEND_API_KEY="",
            RESEND_FROM_EMAIL="",
        ),
        pytest.raises(ImproperlyConfigured, match="DEFAULT_FROM_EMAIL"),
    ):
        validate_production_settings()


@override_settings(
    DEBUG=False,
    **{"SECRET_KEY": _LONG_KEY},
    ALLOWED_HOSTS=["school.example.test"],
    STORAGE_BACKEND="s3",
)
def test_startup_accepts_a_configured_resend_provider() -> None:
    """A Resend key is a real provider even when EMAIL_BACKEND is left at the console default."""
    with override_settings(
        EMAIL_BACKEND="django.core.mail.backends.console.EmailBackend",
        DEFAULT_FROM_EMAIL="",
        RESEND_API_KEY="".join(("re_", "test", "_key")),
        RESEND_FROM_EMAIL="no-reply@school.example.test",
    ):
        validate_production_settings()


@override_settings(
    DEBUG=False,
    **{"SECRET_KEY": _LONG_KEY},
    ALLOWED_HOSTS=["school.example.test"],
    STORAGE_BACKEND="s3",
)
def test_startup_rejects_resend_without_a_from_address() -> None:
    with (
        override_settings(
            EMAIL_BACKEND="django.core.mail.backends.console.EmailBackend",
            DEFAULT_FROM_EMAIL="",
            RESEND_API_KEY="".join(("re_", "test", "_key")),
            RESEND_FROM_EMAIL="",
        ),
        pytest.raises(ImproperlyConfigured, match="RESEND_FROM_EMAIL"),
    ):
        validate_production_settings()
