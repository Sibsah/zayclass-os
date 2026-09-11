"""Liveness stays up when dependencies fail; readiness does not."""

from __future__ import annotations

from unittest import mock

from django.test import Client, override_settings


def test_liveness_returns_ok() -> None:
    client = Client()
    response = client.get("/health/live")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert "request_id" in body
    assert "postgres" not in body
    assert "redis" not in body


def test_liveness_does_not_fail_when_dependencies_are_down() -> None:
    client = Client()
    with (
        mock.patch("config.health._postgres_ping", return_value=(False, "unreachable")),
        mock.patch("config.health._redis_ping", return_value=(False, "unreachable")),
    ):
        response = client.get("/health/live")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_readiness_fails_when_postgres_is_down() -> None:
    client = Client()
    with (
        mock.patch("config.health._postgres_ping", return_value=(False, "unreachable")),
        mock.patch("config.health._redis_ping", return_value=(True, "ok")),
    ):
        response = client.get("/health/ready")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_ready"
    assert body["checks"]["postgres"] == "unreachable"
    assert "password" not in response.content.decode().lower()
    assert "secret" not in response.content.decode().lower()


def test_readiness_does_not_echo_connection_strings() -> None:
    client = Client()
    sentinel = "sentinel-redis-secret"
    with (
        mock.patch("config.health._postgres_ping", return_value=(True, "ok")),
        mock.patch(
            "config.health._redis_ping",
            return_value=(False, "redis://:" + sentinel + "@127.0.0.1:6379/0"),
        ),
    ):
        response = client.get("/health/ready")
    assert response.status_code == 503
    rendered = response.content.decode()
    assert sentinel not in rendered
    assert "redis://" not in rendered
    assert response.json()["checks"]["redis"] == "unreachable"


def test_readiness_ok_when_dependencies_pass() -> None:
    client = Client()
    with (
        mock.patch("config.health._postgres_ping", return_value=(True, "ok")),
        mock.patch("config.health._redis_ping", return_value=(True, "ok")),
    ):
        response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.json()["status"] == "ready"


@override_settings(ALLOWED_HOSTS=["testserver"])
def test_health_sets_request_id_header() -> None:
    client = Client()
    response = client.get("/health/live", HTTP_X_REQUEST_ID="req-foundation-1")
    assert response["X-Request-ID"] == "req-foundation-1"
    assert response.json()["request_id"] == "req-foundation-1"
