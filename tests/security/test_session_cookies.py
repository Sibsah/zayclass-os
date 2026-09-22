"""Production session cookies are hardened.

SEC-019: session cookies carry Secure, HttpOnly and SameSite in production configuration.

The production settings module is loaded in a subprocess with the environment a real deployment
provides, so the assertion is against the values production would actually install, not the test
overrides. This runs DB-free; importing settings opens no connection.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _production_flags() -> dict[str, object]:
    code = (
        "import json, runpy; "
        "ns = runpy.run_path('config/settings/production.py'); "
        "print(json.dumps({k: ns[k] for k in "
        "['SESSION_COOKIE_SECURE', 'SESSION_COOKIE_HTTPONLY', 'SESSION_COOKIE_SAMESITE', "
        "'CSRF_COOKIE_SECURE', 'CSRF_COOKIE_HTTPONLY', 'CSRF_COOKIE_SAMESITE']}))"
    )
    env = {
        **os.environ,
        "DJANGO_ALLOWED_HOSTS": "example.com",
        "DJANGO_CSRF_TRUSTED_ORIGINS": "https://example.com",
        "POSTGRES_PASSWORD": "test",
        "POSTGRES_HOST": "db",
        "POSTGRES_SSLMODE": "require",
        "STORAGE_BACKEND": "s3",
        "EMAIL_BACKEND": "django.core.mail.backends.smtp.EmailBackend",
        "EMAIL_HOST": "smtp.example.com",
        "DEFAULT_FROM_EMAIL": "no-reply@example.com",
    }
    env.pop("DJANGO_DEBUG", None)
    completed = subprocess.run(  # noqa: S603 - fixed argv, absolute interpreter, no shell
        [sys.executable, "-c", code],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(completed.stdout)


def test_production_session_cookies_are_hardened() -> None:
    flags = _production_flags()
    assert flags["SESSION_COOKIE_SECURE"] is True
    assert flags["SESSION_COOKIE_HTTPONLY"] is True
    assert flags["SESSION_COOKIE_SAMESITE"] in {"Lax", "Strict"}


def test_production_csrf_cookies_are_hardened() -> None:
    flags = _production_flags()
    assert flags["CSRF_COOKIE_SECURE"] is True
    assert flags["CSRF_COOKIE_HTTPONLY"] is True
    assert flags["CSRF_COOKIE_SAMESITE"] in {"Lax", "Strict"}
