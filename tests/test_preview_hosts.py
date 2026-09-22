"""MonkeyCode preview host configuration.

The hosted MonkeyCode preview serves the application from a per-session hostname shaped like
``8000-<workspace-id>.monkeycode-ai.live``. The workspace identifier changes between sessions, so no
single hostname may be pinned: the development settings accept the preview *domain* narrowly, and only
there. The real settings modules are loaded in an isolated subprocess, so the assertions are against the
values each environment installs, not test overrides.

The production and staging cases prove the preview domain is never admitted automatically. A real
deployment rejects ``monkeycode-ai.live`` unless an operator lists a concrete host in
``DJANGO_ALLOWED_HOSTS`` on purpose.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from django.http.request import validate_host
from django.utils.http import is_same_domain

from config.settings import env

ROOT = Path(__file__).resolve().parents[1]
PREVIEW_HOST = "8000-abc123.monkeycode-ai.live"
PREVIEW_HOST_WILDCARD = ".monkeycode-ai.live"
PREVIEW_CSRF_ORIGIN = "https://*.monkeycode-ai.live"
UNRELATED_HOST = "evil-monkeycode-ai.live"

_READ_KEYS = ["ENVIRONMENT", "ALLOWED_HOSTS", "CSRF_TRUSTED_ORIGINS"]

_DEVELOPMENT_ENV = {
    "DJANGO_SECRET_KEY": "change_me",
    "DJANGO_ALLOWED_HOSTS": "localhost,127.0.0.1",
    "DJANGO_CSRF_TRUSTED_ORIGINS": "http://localhost:8000",
}
_PRODUCTION_ENV = {
    "DJANGO_SECRET_KEY": "abcdefghijklmnopqrstuvwxyz012345",
    "DJANGO_ALLOWED_HOSTS": "school.example.test",
    "DJANGO_CSRF_TRUSTED_ORIGINS": "https://school.example.test",
    "POSTGRES_PASSWORD": "not-a-placeholder-db-credential",
    "POSTGRES_HOST": "postgres.internal",
    "POSTGRES_SSLMODE": "require",
    "STORAGE_BACKEND": "s3",
    "REDIS_AUTH_MODE": "password",
    "REDIS_PASSWORD": "not-a-placeholder-redis",
    "REDIS_USE_TLS": "true",
    "EMAIL_BACKEND": "django.core.mail.backends.smtp.EmailBackend",
    "EMAIL_HOST": "smtp.example.test",
    "DEFAULT_FROM_EMAIL": "no-reply@school.example.test",
}
_STAGING_ENV = {
    "DJANGO_SECRET_KEY": "abcdefghijklmnopqrstuvwxyz012345",
    "DJANGO_ALLOWED_HOSTS": "school.example.test",
    "DJANGO_CSRF_TRUSTED_ORIGINS": "https://school.example.test",
    "REDIS_AUTH_MODE": "password",
    "REDIS_PASSWORD": "not-a-placeholder-redis",
    "REDIS_USE_TLS": "true",
}


def _load(module: str, environment: str, **values: str) -> dict[str, object]:
    """Load a settings module in a clean interpreter and read its host configuration."""
    code = (
        "import json, runpy; "
        f"ns = runpy.run_path('config/settings/{module}.py'); "
        f"print(json.dumps({{k: ns[k] for k in {_READ_KEYS!r}}}))"
    )
    completed = subprocess.run(  # noqa: S603 - fixed argv, absolute interpreter, no shell
        [sys.executable, "-c", code],
        cwd=ROOT,
        env={
            "PATH": "/usr/bin:/bin",
            "PYTHONPATH": str(ROOT),
            "PYTHONDONTWRITEBYTECODE": "1",
            "DJANGO_ENVIRONMENT": environment,
            "DJANGO_SETTINGS_MODULE": f"config.settings.{module}",
            **values,
        },
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(completed.stdout)


def test_development_accepts_the_monkeycode_preview_subdomain() -> None:
    """The per-session preview hostname validates against the real development settings."""
    development = _load("development", "development", **_DEVELOPMENT_ENV)

    assert PREVIEW_HOST_WILDCARD in development["ALLOWED_HOSTS"]
    assert validate_host(PREVIEW_HOST, development["ALLOWED_HOSTS"]) is True


def test_development_still_rejects_unrelated_hosts() -> None:
    """The preview wildcard is narrow: a lookalike domain and an arbitrary host stay rejected."""
    development = _load("development", "development", **_DEVELOPMENT_ENV)

    assert validate_host("evil.example.com", development["ALLOWED_HOSTS"]) is False
    assert validate_host(UNRELATED_HOST, development["ALLOWED_HOSTS"]) is False


def test_production_does_not_automatically_allow_the_preview_domain() -> None:
    """Production keeps its explicit host list and never learns the preview domain."""
    production = _load("production", "production", **_PRODUCTION_ENV)

    assert production["ENVIRONMENT"] == "production"
    assert PREVIEW_HOST_WILDCARD not in production["ALLOWED_HOSTS"]
    assert PREVIEW_CSRF_ORIGIN not in production["CSRF_TRUSTED_ORIGINS"]
    assert validate_host(PREVIEW_HOST, production["ALLOWED_HOSTS"]) is False


def test_staging_does_not_automatically_allow_the_preview_domain() -> None:
    """Staging mirrors production's explicit lists."""
    staging = _load("staging", "staging", **_STAGING_ENV)

    assert PREVIEW_HOST_WILDCARD not in staging["ALLOWED_HOSTS"]
    assert PREVIEW_CSRF_ORIGIN not in staging["CSRF_TRUSTED_ORIGINS"]
    assert validate_host(PREVIEW_HOST, staging["ALLOWED_HOSTS"]) is False


def test_allowed_hosts_never_becomes_the_unrestricted_wildcard() -> None:
    """No environment widens ALLOWED_HOSTS to '*', and the helper never mints one."""
    for module, environment, values in (
        ("development", "development", _DEVELOPMENT_ENV),
        ("staging", "staging", _STAGING_ENV),
        ("production", "production", _PRODUCTION_ENV),
    ):
        loaded = _load(module, environment, **values)
        assert "*" not in loaded["ALLOWED_HOSTS"]

    assert "*" not in env.with_monkeycode_preview_hosts([], environment="development")
    assert env.MONKEYCODE_PREVIEW_ALLOWED_HOST != "*"


def test_development_trusts_only_the_narrow_https_preview_origin() -> None:
    """The external preview is https while the proxy speaks http, so its Origin must be trusted."""
    development = _load("development", "development", **_DEVELOPMENT_ENV)

    assert PREVIEW_CSRF_ORIGIN in development["CSRF_TRUSTED_ORIGINS"]
    assert development["CSRF_TRUSTED_ORIGINS"].count(PREVIEW_CSRF_ORIGIN) == 1
    assert is_same_domain(PREVIEW_HOST, PREVIEW_HOST_WILDCARD) is True
    assert is_same_domain(UNRELATED_HOST, PREVIEW_HOST_WILDCARD) is False


def test_preview_helpers_are_gated_to_non_production_environments(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DJANGO_MONKEYCODE_PREVIEW", raising=False)

    assert env.monkeycode_preview_enabled("development") is True
    assert env.monkeycode_preview_enabled("test") is True
    assert env.monkeycode_preview_enabled("staging") is False
    assert env.monkeycode_preview_enabled("production") is False

    hosts = ["school.example.test"]
    origins = ["https://school.example.test"]
    assert env.with_monkeycode_preview_hosts(hosts, environment="production") == hosts
    assert env.with_monkeycode_preview_origins(origins, environment="production") == origins
    assert env.with_monkeycode_preview_hosts(hosts, environment="staging") == hosts
    assert env.with_monkeycode_preview_origins(origins, environment="staging") == origins


def test_development_preview_support_can_be_opted_out(monkeypatch: pytest.MonkeyPatch) -> None:
    """A developer who does not want the preview domain can switch it off without editing code."""
    monkeypatch.setenv("DJANGO_MONKEYCODE_PREVIEW", "false")

    assert env.monkeycode_preview_enabled("development") is False
    assert env.with_monkeycode_preview_hosts(["localhost"], environment="development") == [
        "localhost"
    ]
    assert env.with_monkeycode_preview_origins([], environment="development") == []
