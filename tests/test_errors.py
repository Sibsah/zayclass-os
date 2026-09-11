"""Uniform error envelope: no internals, stable codes, request id."""

from __future__ import annotations

import json

from django.http import HttpRequest

from config.errors import (
    ApiError,
    error_payload,
    kernel_error_handler,
    unhandled_error_handler,
)
from platform_core.common.errors import ForbiddenError, RateLimitedError, UnauthorizedError


def test_error_payload_shape() -> None:
    payload = error_payload("not_found", "missing")
    assert payload["error"]["code"] == "not_found"
    assert payload["error"]["message"] == "missing"
    assert "request_id" in payload["error"]
    assert "traceback" not in payload
    assert "exception" not in payload


def test_unhandled_error_does_not_leak_exception() -> None:
    request = HttpRequest()
    leaked = "password=" + "super-secret"
    response = unhandled_error_handler(request, RuntimeError("database " + leaked))
    assert response.status_code == 500
    body = json.loads(response.content)
    assert body["error"]["code"] == "internal_error"
    assert body["error"]["message"] == "An unexpected error occurred"
    rendered = response.content.decode()
    assert "super-secret" not in rendered
    assert "RuntimeError" not in rendered
    assert "Traceback" not in rendered


def test_api_error_status_and_code() -> None:
    err = ApiError("nope", code="conflict", status=409)
    assert err.status == 409
    assert err.code == "conflict"


def test_kernel_error_maps_to_status_not_internal_error() -> None:
    request = HttpRequest()
    forbidden = kernel_error_handler(request, ForbiddenError("not permitted"))
    assert forbidden.status_code == 403
    unauthorized = kernel_error_handler(request, UnauthorizedError("Authentication required"))
    assert unauthorized.status_code == 401


def test_kernel_rate_limit_sets_retry_after() -> None:
    request = HttpRequest()
    response = kernel_error_handler(
        request, RateLimitedError("Too many requests", retry_after_seconds=30)
    )
    assert response.status_code == 429
    assert response["Retry-After"] == "30"
    assert json.loads(response.content)["error"]["code"] == "rate_limited"
