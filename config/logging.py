"""Structured JSON logging with request context and secret redaction."""

from __future__ import annotations

import json
import logging
import re
from contextvars import ContextVar
from typing import Any

from django.http import HttpRequest  # type: ignore[import-untyped]
from django.utils.deprecation import MiddlewareMixin  # type: ignore[import-untyped]

request_id_var: ContextVar[str] = ContextVar("request_id", default="")
correlation_id_var: ContextVar[str] = ContextVar("correlation_id", default="")

_REDACT_KEYS = frozenset(
    {
        "password",
        "passwd",
        "secret",
        "token",
        "authorization",
        "api_key",
        "apikey",
        "access_token",
        "refresh_token",
        "private_key",
        "client_secret",
        "sessionid",
        "csrftoken",
        "cookie",
        "set-cookie",
    }
)
_ASSIGNMENT_PATTERN = re.compile(
    r"(?i)(password|passwd|secret|token|authorization|api[_-]?key|private[_-]?key"
    r"|access[_-]?token|refresh[_-]?token|sessionid)\s*[:=]\s*(?:bearer\s+)?([^\s,;]+)"
)
_AUTH_SCHEME_PATTERN = re.compile(r"(?i)\b" + "bearer" + r"\s+([^\s,;]+)")
_CONNECTION_STRING_PATTERN = re.compile(
    r"(?i)\b((?:redis|rediss|postgres|postgresql|amqp|amqps|mysql|mongodb))"
    r"(://[^:@\s/]*:)([^@\s/]+)(@)"
)
REDACTED = "[REDACTED]"


def _redact_text(value: str) -> str:
    redacted = _ASSIGNMENT_PATTERN.sub(lambda match: f"{match.group(1)}={REDACTED}", value)
    redacted = _AUTH_SCHEME_PATTERN.sub("Bearer " + REDACTED, redacted)
    return _CONNECTION_STRING_PATTERN.sub(rf"\1\2{REDACTED}\4", redacted)


def current_request_id() -> str:
    return request_id_var.get()


def current_correlation_id() -> str:
    return correlation_id_var.get()


def bind_request_ids(*, request_id: str, correlation_id: str) -> None:
    request_id_var.set(request_id)
    correlation_id_var.set(correlation_id)


def redact_value(key: str, value: Any) -> Any:
    lowered = key.lower().replace("-", "_")
    if lowered in _REDACT_KEYS or any(part in lowered for part in _REDACT_KEYS):
        return REDACTED
    if isinstance(value, str):
        return _redact_text(value)
    if isinstance(value, dict):
        return {
            str(inner): redact_value(str(inner), inner_value)
            for inner, inner_value in value.items()
        }
    return value


def redact_mapping(payload: dict[str, Any]) -> dict[str, Any]:
    return {key: redact_value(key, value) for key, value in payload.items()}


class RequestContextFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = current_request_id()
        record.correlation_id = current_correlation_id()
        return True


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, dict):
            record.args = redact_mapping(record.args)
        if isinstance(record.msg, str):
            record.msg = _redact_text(record.msg)
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", "") or current_request_id(),
            "correlation_id": getattr(record, "correlation_id", "") or current_correlation_id(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(redact_mapping(payload), default=str)


class BoundLogContextMiddleware(MiddlewareMixin):  # type: ignore[misc]
    def process_request(self, request: HttpRequest) -> None:
        request_id = getattr(request, "request_id", "") or ""
        correlation_id = getattr(request, "correlation_id", "") or request_id
        bind_request_ids(request_id=request_id, correlation_id=correlation_id)
