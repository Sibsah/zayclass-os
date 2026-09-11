"""Startup checks: production must fail closed on insecure defaults."""

from __future__ import annotations

from django.conf import settings  # type: ignore[import-untyped]
from django.core.checks import Error, Tags, register  # type: ignore[import-untyped]

from config.celery import assert_safe_serialization
from config.settings.env import environment_name


@register(Tags.security)  # type: ignore[misc]
def check_fail_closed(app_configs: object, **kwargs: object) -> list[Error]:
    errors: list[Error] = []
    environment = environment_name()
    if environment == "production":
        if getattr(settings, "DEBUG", False):
            errors.append(Error("DEBUG must be False in production", id="foundation.E001"))
        signing_key = str(getattr(settings, "SECRET_KEY", ""))
        if (
            not signing_key
            or signing_key.lower().startswith("django-insecure")
            or len(signing_key) < 32
        ):
            errors.append(
                Error(
                    "DJANGO_SECRET_KEY is missing or insecure in production", id="foundation.E002"
                )
            )
        if "*" in getattr(settings, "ALLOWED_HOSTS", []):
            errors.append(
                Error("ALLOWED_HOSTS must not contain '*' in production", id="foundation.E003")
            )
        engine = settings.DATABASES["default"]["ENGINE"]
        if "sqlite" in engine:
            errors.append(
                Error("SQLite is not a permitted production engine", id="foundation.E004")
            )
        if settings.DATABASES["default"].get("OPTIONS", {}).get("sslmode") in {"disable", "allow"}:
            errors.append(
                Error("PostgreSQL sslmode is too weak for production", id="foundation.E005")
            )
    try:
        assert_safe_serialization()
    except RuntimeError as exc:
        errors.append(Error(str(exc), id="foundation.E006"))
    return errors
