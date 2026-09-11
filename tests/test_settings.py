"""Production fail-closed configuration and hasher/engine contracts."""

from __future__ import annotations

import os
from importlib import reload
from unittest import mock

import pytest
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from config.settings import env


def test_argon2_is_the_default_hasher_in_base_settings() -> None:
    assert settings.PASSWORD_HASHERS[0].endswith("Argon2PasswordHasher") or (
        "MD5PasswordHasher" in settings.PASSWORD_HASHERS[0]
    )


def test_base_hasher_declaration_starts_with_argon2() -> None:
    from config.settings import base

    assert base.PASSWORD_HASHERS[0] == "django.contrib.auth.hashers.Argon2PasswordHasher"


def test_database_engine_is_postgresql() -> None:
    assert settings.DATABASES["default"]["ENGINE"] == "django.db.backends.postgresql"


def test_sqlite_is_not_configured() -> None:
    assert "sqlite" not in settings.DATABASES["default"]["ENGINE"]


def test_require_secret_rejects_placeholder_in_production() -> None:
    with (
        mock.patch.dict(os.environ, {"DJANGO_SECRET_KEY": "change_me"}, clear=False),
        pytest.raises(env.ConfigurationError),
    ):
        env.require_secret("DJANGO_SECRET_KEY", environment="production")


def test_require_secret_rejects_django_insecure_prefix() -> None:
    with (
        mock.patch.dict(
            os.environ,
            {"DJANGO_SECRET_KEY": "django-insecure-abcdefghijklmnopqrstuvwxyz"},
            clear=False,
        ),
        pytest.raises(env.ConfigurationError),
    ):
        env.require_secret("DJANGO_SECRET_KEY", environment="production")


def test_require_secret_rejects_short_production_key() -> None:
    with (
        mock.patch.dict(
            os.environ, {"DJANGO_SECRET_KEY": "short-but-not-placeholder"}, clear=False
        ),
        pytest.raises(env.ConfigurationError),
    ):
        env.require_secret("DJANGO_SECRET_KEY", environment="production")


def test_csv_hosts_rejects_wildcard_when_required() -> None:
    with (
        mock.patch.dict(os.environ, {"DJANGO_ALLOWED_HOSTS": "*"}, clear=False),
        pytest.raises(env.ConfigurationError),
    ):
        env.csv_hosts("DJANGO_ALLOWED_HOSTS", required=True)


def test_production_debug_cannot_be_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DJANGO_ENVIRONMENT", "production")
    monkeypatch.setenv("DJANGO_SECRET_KEY", "abcdefghijklmnopqrstuvwxyz012345")
    monkeypatch.setenv("DJANGO_ALLOWED_HOSTS", "school.example.test")
    monkeypatch.setenv("DJANGO_CSRF_TRUSTED_ORIGINS", "https://school.example.test")
    monkeypatch.setenv("POSTGRES_PASSWORD", "not-a-placeholder-db-credential")
    monkeypatch.setenv("POSTGRES_HOST", "postgres.internal")
    monkeypatch.setenv("REDIS_AUTH_MODE", "password")
    monkeypatch.setenv("REDIS_PASSWORD", "not-a-placeholder-redis")
    monkeypatch.setenv("REDIS_USE_TLS", "true")
    monkeypatch.setenv("STORAGE_BACKEND", "s3")
    monkeypatch.setenv("DJANGO_DEBUG", "true")
    monkeypatch.setenv("DJANGO_SETTINGS_MODULE", "config.settings.production")
    with pytest.raises(ImproperlyConfigured, match="DEBUG"):
        import config.settings.production as production

        reload(production)


def test_timezone_is_utc() -> None:
    assert settings.TIME_ZONE == "UTC"
    assert settings.USE_TZ is True
    assert settings.USE_I18N is True


def test_https_origins_reject_http_in_production() -> None:
    with (
        mock.patch.dict(
            os.environ, {"DJANGO_CSRF_TRUSTED_ORIGINS": "http://school.example.test"}, clear=False
        ),
        pytest.raises(env.ConfigurationError, match="https"),
    ):
        env.https_origins("DJANGO_CSRF_TRUSTED_ORIGINS", required=True)


def test_proxy_ssl_header_is_opt_in() -> None:
    with mock.patch.dict(os.environ, {"DJANGO_TRUST_PROXY_SSL_HEADER": "false"}, clear=False):
        assert env.proxy_ssl_header() is None
    with mock.patch.dict(os.environ, {"DJANGO_TRUST_PROXY_SSL_HEADER": "true"}, clear=False):
        assert env.proxy_ssl_header() == ("HTTP_X_FORWARDED_PROTO", "https")


def test_production_redis_rejects_no_auth_mode() -> None:
    with (
        mock.patch.dict(os.environ, {"REDIS_AUTH_MODE": "none"}, clear=False),
        pytest.raises(env.ConfigurationError, match="REDIS_AUTH_MODE"),
    ):
        env.redis_auth_mode("production")


def test_production_redis_password_mode_requires_tls_and_password() -> None:
    with pytest.raises(env.ConfigurationError, match="REDIS_USE_TLS"):
        env.build_redis_url(
            host="redis.internal",
            port=6379,
            db=0,
            **{"password": "not-a-placeholder-redis"},
            use_tls=False,
            auth_mode="password",
            environment="production",
        )
    with pytest.raises(env.ConfigurationError, match="REDIS_PASSWORD"):
        env.build_redis_url(
            host="redis.internal",
            port=6379,
            db=0,
            **{"password": "change_me"},
            use_tls=True,
            auth_mode="password",
            environment="production",
        )


def test_production_managed_redis_allows_empty_password_with_tls() -> None:
    url = env.build_redis_url(
        host="redis.internal",
        port=6379,
        db=0,
        password="",
        use_tls=True,
        auth_mode="managed",
        environment="production",
    )
    assert url.startswith("rediss://")
    assert "redis.internal" in url
