"""Explicit production startup validation used by tests and process boot."""

from __future__ import annotations

from django.conf import settings  # type: ignore[import-untyped]
from django.core.exceptions import ImproperlyConfigured  # type: ignore[import-untyped]

from config.celery import assert_safe_serialization


def validate_production_settings() -> None:
    if settings.DEBUG:
        raise ImproperlyConfigured("DEBUG must be False in production")
    signing_key = str(settings.SECRET_KEY)
    if signing_key.lower().startswith("django-insecure") or len(signing_key) < 32:
        raise ImproperlyConfigured("DJANGO_SECRET_KEY is insecure")
    if not settings.ALLOWED_HOSTS or "*" in settings.ALLOWED_HOSTS:
        raise ImproperlyConfigured("ALLOWED_HOSTS is unsafe")
    engine = settings.DATABASES["default"]["ENGINE"]
    if "sqlite" in engine:
        raise ImproperlyConfigured("SQLite is not permitted")
    backend = str(getattr(settings, "STORAGE_BACKEND", "") or "").strip().lower()
    if not backend or backend == "local":
        raise ImproperlyConfigured("STORAGE_BACKEND must not be local in production")
    _assert_real_email_provider()
    assert_safe_serialization()


_LOCAL_EMAIL_BACKENDS = frozenset(
    {
        "django.core.mail.backends.console.emailbackend",
        "django.core.mail.backends.locmem.emailbackend",
        "django.core.mail.backends.dummy.emailbackend",
        "django.core.mail.backends.filebased.emailbackend",
    }
)


def _assert_real_email_provider() -> None:
    """Refuse a production posture whose email never leaves the process (ADR-0020)."""
    email_backend = str(getattr(settings, "EMAIL_BACKEND", "") or "").strip().lower()
    if not email_backend or email_backend in _LOCAL_EMAIL_BACKENDS:
        raise ImproperlyConfigured(
            "EMAIL_BACKEND must be a real provider in production, not console/locmem/dummy/filebased"
        )
    if not str(getattr(settings, "DEFAULT_FROM_EMAIL", "") or "").strip():
        raise ImproperlyConfigured("DEFAULT_FROM_EMAIL is required in production")
