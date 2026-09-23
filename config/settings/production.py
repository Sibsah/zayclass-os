"""Production settings. Missing security values fail startup."""

from __future__ import annotations

from django.core.exceptions import ImproperlyConfigured  # type: ignore[import-untyped]

from config.ports.storage import APPROVED_PRODUCTION_BACKENDS, LOCAL_BACKEND
from config.settings.base import *  # noqa: F403  # type: ignore[misc]
from config.settings.base import CACHES, DATABASES
from config.settings.env import (
    ConfigurationError,
    as_bool,
    csv_hosts,
    getenv,
    https_origins,
    proxy_ssl_header,
    require,
)

DEBUG = False
if as_bool("DJANGO_DEBUG", False):
    raise ImproperlyConfigured("DEBUG cannot be enabled in production")

try:
    ALLOWED_HOSTS = csv_hosts("DJANGO_ALLOWED_HOSTS", required=True)
    CSRF_TRUSTED_ORIGINS = https_origins("DJANGO_CSRF_TRUSTED_ORIGINS", required=True)
    require("POSTGRES_PASSWORD")
    require("POSTGRES_HOST")
except ConfigurationError as exc:
    raise ImproperlyConfigured(str(exc)) from exc

if getenv("POSTGRES_SSLMODE", "require") in {None, "disable", "allow"}:
    raise ImproperlyConfigured("POSTGRES_SSLMODE must not be disable/allow in production")

_storage = (getenv("STORAGE_BACKEND") or "").strip().lower()
if not _storage or _storage == LOCAL_BACKEND:
    raise ImproperlyConfigured("STORAGE_BACKEND must be an explicit non-local production provider")
if _storage not in APPROVED_PRODUCTION_BACKENDS:
    raise ImproperlyConfigured(f"unknown STORAGE_BACKEND: {_storage}")
STORAGE_BACKEND = _storage

_LOCAL_EMAIL_BACKENDS = {
    "",
    "django.core.mail.backends.console.emailbackend",
    "django.core.mail.backends.locmem.emailbackend",
    "django.core.mail.backends.dummy.emailbackend",
    "django.core.mail.backends.filebased.emailbackend",
}
# Resend is a real provider reached by the composition-root adapter, so a configured key satisfies this
# check even when EMAIL_BACKEND is left at the development console default.
_resend_key = (getenv("RESEND_API_KEY") or "").strip()
_email_backend = (getenv("EMAIL_BACKEND") or "").strip().lower()
if not _resend_key and _email_backend in _LOCAL_EMAIL_BACKENDS:
    raise ImproperlyConfigured(
        "EMAIL_BACKEND must be a real provider in production, not console/locmem/dummy/filebased; "
        "set RESEND_API_KEY or an SMTP EMAIL_HOST"
    )
if as_bool("EMAIL_USE_TLS", True) and as_bool("EMAIL_USE_SSL", False):
    raise ImproperlyConfigured("EMAIL_USE_TLS and EMAIL_USE_SSL cannot both be enabled")
try:
    if not _resend_key:
        require("EMAIL_HOST")
    if not (
        (getenv("RESEND_FROM_EMAIL") or "").strip() or (getenv("DEFAULT_FROM_EMAIL") or "").strip()
    ):
        raise ConfigurationError(
            "DEFAULT_FROM_EMAIL or RESEND_FROM_EMAIL is required in production"
        )
except ConfigurationError as exc:
    raise ImproperlyConfigured(str(exc)) from exc

SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SECURE_SSL_REDIRECT = True
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_PROXY_SSL_HEADER = proxy_ssl_header()
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
SECURE_REFERRER_POLICY = "same-origin"
CONTENT_SECURITY_POLICY = {
    "DIRECTIVES": {
        "default-src": ("'self'",),
        "frame-ancestors": ("'none'",),
        "object-src": ("'none'",),
        "base-uri": ("'self'",),
    }
}
_db_options = DATABASES["default"].setdefault("OPTIONS", {})
if not isinstance(_db_options, dict):
    raise ImproperlyConfigured("DATABASES default OPTIONS must be a mapping")
_db_options["sslmode"] = getenv("POSTGRES_SSLMODE", "require") or "require"
CACHES["default"]["BACKEND"] = "django.core.cache.backends.redis.RedisCache"
