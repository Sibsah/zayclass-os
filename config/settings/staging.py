"""Staging mirrors production security posture with slightly looser diagnostics."""

from __future__ import annotations

from django.core.exceptions import ImproperlyConfigured  # type: ignore[import-untyped]

from config.settings.base import *  # noqa: F403  # type: ignore[misc]
from config.settings.env import ConfigurationError, as_bool, csv_hosts, proxy_ssl_header

DEBUG = False
if as_bool("DJANGO_DEBUG", False):
    raise ImproperlyConfigured("DEBUG cannot be enabled in staging")

try:
    ALLOWED_HOSTS = csv_hosts("DJANGO_ALLOWED_HOSTS", required=True)
except ConfigurationError as exc:
    raise ImproperlyConfigured(str(exc)) from exc

SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_SSL_REDIRECT = as_bool("DJANGO_SECURE_SSL_REDIRECT", True)
SECURE_HSTS_SECONDS = 3600
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = False
SECURE_PROXY_SSL_HEADER = proxy_ssl_header()
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True
