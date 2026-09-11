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
