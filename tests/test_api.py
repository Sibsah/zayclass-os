"""Versioned planes exist; no business endpoints are published."""

from __future__ import annotations

from django.test import Client
from django.urls import get_resolver


def test_tenant_and_platform_meta_are_separate() -> None:
    client = Client()
    tenant = client.get("/api/v1/meta")
    platform = client.get("/platform-api/v1/meta")
    assert tenant.status_code == 200
    assert platform.status_code == 200
    assert tenant.json() == {"plane": "tenant", "version": "v1"}
    assert platform.json() == {"plane": "platform", "version": "v1"}


def test_security_headers_are_present() -> None:
    client = Client()
    response = client.get("/api/v1/meta")
    assert response["X-Content-Type-Options"] == "nosniff"
    assert response["X-Frame-Options"] == "DENY"
    assert "Content-Security-Policy" in response


def test_api_unknown_route_returns_json_envelope() -> None:
    client = Client()
    response = client.get("/api/v1/does-not-exist")
    assert response.status_code == 404
    assert response["Content-Type"].startswith("application/json")
    body = response.json()
    assert body["error"]["code"] == "not_found"
    rendered = response.content.decode()
    assert "Traceback" not in rendered
    assert "config/" not in rendered


def test_api_method_mismatch_returns_json_envelope() -> None:
    client = Client()
    response = client.post("/api/v1/meta")
    assert response.status_code == 405
    assert response["Content-Type"].startswith("application/json")
    body = response.json()
    assert body["error"]["code"] == "method_not_allowed"
    assert "Traceback" not in response.content.decode()


def test_non_api_unknown_route_may_remain_html() -> None:
    client = Client()
    response = client.get("/not-a-route")
    assert response.status_code == 404
    assert not response["Content-Type"].startswith("application/json")


def test_no_business_routes_are_registered() -> None:
    patterns = {str(pattern.pattern) for pattern in get_resolver().url_patterns}
    joined = " ".join(sorted(patterns))
    for forbidden in (
        "student",
        "guardian",
        "fee",
        "exam",
        "result",
        "attendance",
        "invoice",
        "message",
    ):
        assert forbidden not in joined
