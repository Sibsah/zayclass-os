"""Local development settings. Never imported in production."""

from __future__ import annotations

from django.core.exceptions import ImproperlyConfigured  # type: ignore[import-untyped]

from config.settings.base import *  # noqa: F403  # type: ignore[misc]
from config.settings.base import ENVIRONMENT
from config.settings.env import as_bool, getenv

if ENVIRONMENT == "production":
    raise ImproperlyConfigured("development settings cannot load in production")

DEBUG = as_bool("DJANGO_DEBUG", True)
ALLOWED_HOSTS = [
    host
    for host in (getenv("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1") or "").split(",")
    if host
]
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
SECURE_SSL_REDIRECT = False
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "dev-cache",
    }
}
