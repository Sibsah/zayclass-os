"""Isolated test settings. Production fail-closed rules are still asserted in tests."""

from __future__ import annotations

from django.core.exceptions import ImproperlyConfigured  # type: ignore[import-untyped]

from config.settings.base import *  # noqa: F403  # type: ignore[misc]
from config.settings.base import ENVIRONMENT
from config.settings.env import as_bool, as_list

if ENVIRONMENT == "production":
    raise ImproperlyConfigured("test settings cannot load in production")

DEBUG = as_bool("DJANGO_DEBUG", False)
ALLOWED_HOSTS = as_list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1", "testserver"])
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "test-cache",
    }
}
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
SECURE_SSL_REDIRECT = False
