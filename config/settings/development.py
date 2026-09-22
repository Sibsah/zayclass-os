"""Local development settings. Never imported in production."""

from __future__ import annotations

from django.core.exceptions import ImproperlyConfigured  # type: ignore[import-untyped]

from config.settings.base import *  # noqa: F403  # type: ignore[misc]
from config.settings.base import ENVIRONMENT
from config.settings.env import (
    as_bool,
    as_list,
    getenv,
    with_monkeycode_preview_hosts,
    with_monkeycode_preview_origins,
)

if ENVIRONMENT == "production":
    raise ImproperlyConfigured("development settings cannot load in production")

DEBUG = as_bool("DJANGO_DEBUG", True)
# The hosted MonkeyCode preview arrives on a per-session subdomain of monkeycode-ai.live. Accept the
# preview domain narrowly, here only, so production and staging keep their explicit host lists.
ALLOWED_HOSTS = with_monkeycode_preview_hosts(
    as_list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1"]),
    environment=ENVIRONMENT,
)
# The preview terminates TLS upstream, so the browser's Origin is https while Django sees the proxied
# request. Trust only the https preview subdomains; this is not a broad CSRF wildcard.
CSRF_TRUSTED_ORIGINS = with_monkeycode_preview_origins(
    as_list("DJANGO_CSRF_TRUSTED_ORIGINS", default=[]),
    environment=ENVIRONMENT,
)
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
SECURE_SSL_REDIRECT = False
# Read messages on stdout by default. Supplying EMAIL_HOST (and optionally EMAIL_BACKEND) switches the
# dev/preview server to real SMTP, so the invitation journey can be exercised end to end without a
# code change.
if getenv("EMAIL_HOST") and not getenv("EMAIL_BACKEND"):
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "dev-cache",
    }
}
