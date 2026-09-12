"""Environment loading with fail-closed production defaults."""

from __future__ import annotations

import os
from collections.abc import Sequence
from typing import Literal

EnvironmentName = Literal["development", "test", "staging", "production"]

_INSECURE_DEFAULTS = frozenset(
    {
        "",
        "change_me",
        "changeme",
        "placeholder",
        "secret",
        "django-insecure",
        "your-secret-key-here",
        "insecure",
    }
)


class ConfigurationError(Exception):
    """Raised when a settings module would start in an unsafe state."""


def environment_name() -> EnvironmentName:
    raw = os.environ.get("DJANGO_ENVIRONMENT", "").strip().lower()
    if raw in {"development", "test", "staging", "production"}:
        return raw  # type: ignore[return-value]
    module = os.environ.get("DJANGO_SETTINGS_MODULE", "")
    if module.endswith(".production"):
        return "production"
    if module.endswith(".staging"):
        return "staging"
    if module.endswith(".test"):
        return "test"
    return "development"


def getenv(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    if value is None:
        return default
    stripped = value.strip()
    return stripped if stripped else default


def require(name: str, *, allow_placeholder: bool = False) -> str:
    value = getenv(name)
    if value is None:
        raise ConfigurationError(f"{name} is required")
    if not allow_placeholder and _is_insecure_secret(value):
        raise ConfigurationError(f"{name} must not use an insecure placeholder")
    return value


def _is_insecure_secret(value: str) -> bool:
    lowered = value.strip().lower()
    if lowered in _INSECURE_DEFAULTS:
        return True
    if lowered.startswith("django-insecure"):
        return True
    return "your-" in lowered and lowered.endswith("-here")


def require_secret(name: str, *, environment: EnvironmentName) -> str:
    allow_placeholder = environment in {"development", "test"}
    value = require(name, allow_placeholder=allow_placeholder)
    if environment == "production" and _is_insecure_secret(value):
        raise ConfigurationError(f"{name} is insecure for production")
    if environment == "production" and len(value) < 32:
        raise ConfigurationError(f"{name} is too short for production")
    return value


def as_bool(name: str, default: bool) -> bool:
    raw = getenv(name)
    if raw is None:
        return default
    lowered = raw.lower()
    if lowered in {"1", "true", "yes", "on"}:
        return True
    if lowered in {"0", "false", "no", "off"}:
        return False
    raise ConfigurationError(f"{name} must be a boolean, not {raw!r}")


def as_list(name: str, default: Sequence[str] | None = None) -> list[str]:
    raw = getenv(name)
    if raw is None:
        return list(default or ())
    return [item.strip() for item in raw.split(",") if item.strip()]


def csv_hosts(name: str, *, required: bool) -> list[str]:
    hosts = as_list(name)
    if required and not hosts:
        raise ConfigurationError(f"{name} must be a non-empty host list")
    if required and any(host == "*" for host in hosts):
        raise ConfigurationError(f"{name} must not include '*' in production")
    return hosts


def https_origins(name: str, *, required: bool) -> list[str]:
    origins = as_list(name)
    if required and not origins:
        raise ConfigurationError(f"{name} is required")
    for origin in origins:
        if "://" not in origin:
            raise ConfigurationError(f"{name} entries must include a scheme: {origin!r}")
        if not origin.lower().startswith("https://"):
            raise ConfigurationError(f"{name} must use https, not {origin!r}")
    return origins


RedisAuthMode = Literal["none", "password", "managed"]


def redis_auth_mode(environment: EnvironmentName) -> RedisAuthMode:
    raw = (getenv("REDIS_AUTH_MODE") or "").strip().lower()
    if environment in {"production", "staging"}:
        if raw not in {"password", "managed"}:
            raise ConfigurationError(
                "REDIS_AUTH_MODE must be 'password' or 'managed' in production"
            )
        return raw  # type: ignore[return-value]
    if not raw:
        return "none"
    if raw not in {"none", "password", "managed"}:
        raise ConfigurationError(f"REDIS_AUTH_MODE is not recognised: {raw!r}")
    return raw  # type: ignore[return-value]


def build_redis_url(
    *,
    host: str,
    port: int,
    db: int,
    password: str,
    use_tls: bool,
    auth_mode: RedisAuthMode,
    environment: EnvironmentName,
) -> str:
    if environment in {"production", "staging"}:
        if not use_tls:
            raise ConfigurationError("REDIS_USE_TLS must be true in production")
        if auth_mode == "password" and (not password or _is_insecure_secret(password)):
            raise ConfigurationError("REDIS_PASSWORD is required for REDIS_AUTH_MODE=password")
        if auth_mode == "none":
            raise ConfigurationError("REDIS_AUTH_MODE=none is not permitted in production")
    scheme = "rediss" if use_tls else "redis"
    auth = f":{password}@" if password else ""
    return f"{scheme}://{auth}{host}:{port}/{db}"


def proxy_ssl_header() -> tuple[str, str] | None:
    if not as_bool("DJANGO_TRUST_PROXY_SSL_HEADER", False):
        return None
    return ("HTTP_X_FORWARDED_PROTO", "https")


# MonkeyCode online preview infrastructure. The hosted preview serves the application from a
# per-session hostname shaped like ``8000-<workspace-id>.monkeycode-ai.live``; the workspace identifier
# changes between sessions, so a single hostname must never be pinned. Django's leading-dot
# ALLOWED_HOSTS form matches the preview domain *and* its subdomains while staying narrower than the
# unqualified ``*`` wildcard. These helpers are called only by the development settings module: the
# staging and production modules never reach them, so a real deployment rejects monkeycode-ai.live
# unless an operator lists a concrete host in DJANGO_ALLOWED_HOSTS on purpose.
MONKEYCODE_PREVIEW_DOMAIN = "monkeycode-ai.live"
MONKEYCODE_PREVIEW_ALLOWED_HOST = f".{MONKEYCODE_PREVIEW_DOMAIN}"
MONKEYCODE_PREVIEW_CSRF_ORIGIN = f"https://*.{MONKEYCODE_PREVIEW_DOMAIN}"
_PREVIEW_ENVIRONMENTS: frozenset[str] = frozenset({"development", "test"})


def monkeycode_preview_enabled(environment: EnvironmentName) -> bool:
    """Preview hosts are non-production only; DJANGO_MONKEYCODE_PREVIEW=false opts a dev box out."""
    if environment not in _PREVIEW_ENVIRONMENTS:
        return False
    return as_bool("DJANGO_MONKEYCODE_PREVIEW", True)


def with_monkeycode_preview_hosts(
    hosts: Sequence[str], *, environment: EnvironmentName
) -> list[str]:
    """Return ``hosts`` with the narrow preview wildcard appended in non-production environments."""
    visible = [host.strip() for host in hosts if host and host.strip()]
    if not monkeycode_preview_enabled(environment):
        return visible
    if "*" not in visible and MONKEYCODE_PREVIEW_ALLOWED_HOST not in visible:
        visible.append(MONKEYCODE_PREVIEW_ALLOWED_HOST)
    return visible


def with_monkeycode_preview_origins(
    origins: Sequence[str], *, environment: EnvironmentName
) -> list[str]:
    """Return ``origins`` with the https preview subdomain trusted in non-production environments."""
    visible = [origin.strip() for origin in origins if origin and origin.strip()]
    if not monkeycode_preview_enabled(environment):
        return visible
    if MONKEYCODE_PREVIEW_CSRF_ORIGIN not in visible:
        visible.append(MONKEYCODE_PREVIEW_CSRF_ORIGIN)
    return visible
