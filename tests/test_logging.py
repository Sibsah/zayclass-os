"""Log redaction of secrets, tokens and authorization headers."""

from __future__ import annotations

import json
import logging

from config.logging import REDACTED, JsonFormatter, redact_mapping, redact_value


def test_redacts_password_and_token_keys() -> None:
    payload = redact_mapping(
        {
            "password": "hunter2" + "hunter2",
            "authorization": "Bearer " + "abcdefghijklmnop",
            "session_token": "session-value-here",
            "user": "ada",
        }
    )
    assert payload["password"] == REDACTED
    assert payload["authorization"] == REDACTED
    assert payload["session_token"] == REDACTED
    assert payload["user"] == "ada"


def test_redacts_secret_assignment_in_strings() -> None:
    value = redact_value("message", "password=" + "super-secret-value token=" + "abcd1234")
    assert "super-secret-value" not in value
    assert REDACTED in value


def test_json_formatter_includes_request_ids_and_redacts() -> None:
    formatter = JsonFormatter()
    record = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="authorization=" + "Bearer " + "abcdefghijklmnop",
        args=(),
        exc_info=None,
    )
    record.request_id = "rid-1"
    record.correlation_id = "cid-1"
    rendered = formatter.format(record)
    payload = json.loads(rendered)
    assert payload["request_id"] == "rid-1"
    assert payload["correlation_id"] == "cid-1"
    assert "abcdefghijklmnop" not in rendered


def test_redacts_connection_string_passwords() -> None:
    sentinel = "sentinel-db-pass"
    encoded = "sentinel%3Apass"
    samples = [
        "redis://:" + sentinel + "@127.0.0.1:6379/0",
        "rediss://:" + sentinel + "@redis.internal:6379/0",
        "postgres://zayclass:" + sentinel + "@db.internal:5432/app",
        "postgresql://zayclass:" + encoded + "@db.internal/app",
    ]
    formatter = JsonFormatter()
    for raw in samples:
        redacted = redact_value("message", raw)
        assert sentinel not in redacted
        assert encoded not in redacted
        assert REDACTED in redacted
        record = logging.LogRecord("t", logging.INFO, __file__, 1, raw, (), None)
        rendered = formatter.format(record)
        assert sentinel not in rendered
        assert encoded not in rendered


def test_does_not_redact_ordinary_http_urls() -> None:
    url = "https://school.example.test/health/live"
    assert redact_value("message", url) == url
