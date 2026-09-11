"""Liveness and readiness probes. Liveness does not depend on Redis or Postgres."""

from __future__ import annotations

from typing import Any

from django.conf import settings  # type: ignore[import-untyped]
from django.db import connection  # type: ignore[import-untyped]
from django.http import JsonResponse  # type: ignore[import-untyped]
from django.views.decorators.http import require_GET  # type: ignore[import-untyped]

from config.logging import current_request_id

SAFE_HEALTH_STATUSES = frozenset({"ok", "unreachable", "missing"})


def _public_status(ok: bool, *, missing: bool = False) -> str:
    if ok:
        return "ok"
    if missing:
        return "missing"
    return "unreachable"


def _redis_ping() -> tuple[bool, str]:
    try:
        import redis
    except ImportError:
        return False, _public_status(False, missing=True)
    url = getattr(settings, "REDIS_URL", "")
    try:
        client = redis.Redis.from_url(
            url, socket_connect_timeout=settings.HEALTH_REDIS_TIMEOUT_SECONDS
        )
        client.ping()
        return True, _public_status(True)
    except Exception:
        return False, _public_status(False)


def _postgres_ping() -> tuple[bool, str]:
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        return True, _public_status(True)
    except Exception:
        return False, _public_status(False)


def _sanitize_check(value: str) -> str:
    if value in SAFE_HEALTH_STATUSES:
        return value
    return "unreachable"


@require_GET  # type: ignore[misc]
def liveness(_request: Any) -> JsonResponse:
    return JsonResponse({"status": "ok", "request_id": current_request_id()})


@require_GET  # type: ignore[misc]
def readiness(_request: Any) -> JsonResponse:
    postgres_ok, postgres_detail = _postgres_ping()
    redis_ok, redis_detail = _redis_ping()
    ready = postgres_ok and redis_ok
    body = {
        "status": "ready" if ready else "not_ready",
        "request_id": current_request_id(),
        "checks": {
            "postgres": _sanitize_check(postgres_detail),
            "redis": _sanitize_check(redis_detail),
        },
    }
    return JsonResponse(body, status=200 if ready else 503)
