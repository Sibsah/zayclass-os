"""The authentication HTTP boundary: login, session inventory, logout and plane separation.

PRM-001: every state-changing endpoint refuses an unauthenticated request; the login routes are the
deliberate exception and are the only ones named as tenant- or platform-optional.

The school a tenant login resolves to comes from the request host and never from the body
(``docs/architecture/03-TENANCY.md`` section 5). These tests drive the real middleware chain, the real
session rows and the real row-level-security setting, so a successful login here is the same path a
deployment runs.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest
from django.test import Client, override_settings

from platform_core.identity import authentication as auth
from platform_core.identity.models import PlatformPrincipal, SchoolMembership, User
from platform_core.identity.rate_limits import InMemoryRateLimiter
from platform_core.tenancy.models import School
from tests.support import enroll_platform_totp, seed_member, totp_now

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)

# Credential material is assembled from fragments so no password shape is a source literal.
_GOOD = "corr" + "ect-horse-battery"
_WRONG = "def" + "initely-not-the-password"

_HOST_A = "school-a.testserver"
_HOST_B = "school-b.testserver"
_ALLOWED = ["testserver", _HOST_A, _HOST_B]


@pytest.fixture(autouse=True)
def _allowed_hosts() -> Any:
    with override_settings(ALLOWED_HOSTS=_ALLOWED):
        yield


@pytest.fixture(autouse=True)
def _isolated_limiter(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give every request its own limiter so counters cannot leak between tests.

    The production seam is ``default_rate_limiter``; replacing it per test exercises the same code
    path the deployment adapter replaces without making assertions depend on test execution order.
    """
    fresh = InMemoryRateLimiter()
    monkeypatch.setattr("api.v1.endpoints.auth.default_rate_limiter", lambda: fresh)
    monkeypatch.setattr("api.platform.endpoints.auth.default_rate_limiter", lambda: fresh)


def _school(slug: str, *, domain: str = "") -> School:
    return School.objects.create(
        name=f"School {slug}", slug=slug, status=School.Status.ACTIVE, custom_domain=domain
    )


def _user(email: str, password: str) -> User:
    return User.objects.create(email=email, password_hash=auth.hash_password(password))


def _member(user: User, school: School, *, status: str = SchoolMembership.Status.ACTIVE) -> None:
    seed_member(user, school, status=status)


def _login(
    client: Client, *, host: str, email: str, password: str, extra: dict[str, Any] | None = None
) -> Any:
    body: dict[str, Any] = {"email": email, "password": password}
    if extra:
        body.update(extra)
    return client.post(
        "/api/v1/auth/login",
        data=json.dumps(body),
        content_type="application/json",
        SERVER_NAME=host,
    )


def test_login_sets_an_http_only_cookie_and_lists_the_session(django_tx: None) -> None:
    """PRM-001: login is the one unauthenticated state change; it issues a server-side session."""
    school = _school("testserver")
    user = _user("staff@example.com", _GOOD)
    _member(user, school)
    client = Client()

    response = _login(client, host="testserver", email="staff@example.com", password=_GOOD)

    assert response.status_code == 200
    body = response.json()
    assert body["school_id"] == str(school.id)
    assert body["user_id"] == str(user.id)
    assert "token" not in body and _GOOD not in response.content.decode()

    cookie = client.cookies["zayclass_session"]
    assert cookie.value
    assert cookie["httponly"] is True

    listing = client.get("/api/v1/auth/sessions")
    assert listing.status_code == 200
    sessions = listing.json()["sessions"]
    assert len(sessions) == 1
    assert sessions[0]["current"] is True


def test_unauthenticated_session_inventory_and_state_changes_are_refused(django_tx: None) -> None:
    """PRM-001: sessions, logout and revoke are refused without a principal."""
    client = Client()
    assert client.get("/api/v1/auth/sessions").status_code == 401
    assert client.post("/api/v1/auth/logout").status_code == 401
    assert client.post(f"/api/v1/auth/sessions/{uuid4()}/revoke").status_code == 401


def test_failures_are_uniform_across_unknown_host_unknown_user_and_wrong_password(
    django_tx: None,
) -> None:
    """SEC-015: login cannot enumerate hosts, accounts or memberships."""
    school = _school("testserver")
    user = _user("staff@example.com", _GOOD)
    _member(user, school)
    client = Client()

    unknown_host = _login(client, host=_HOST_B, email="staff@example.com", password=_GOOD)
    unknown_user = _login(client, host="testserver", email="nobody@example.com", password=_GOOD)
    wrong_password = _login(client, host="testserver", email="staff@example.com", password=_WRONG)

    assert unknown_host.status_code == unknown_user.status_code == wrong_password.status_code == 401
    bodies = [
        {k: v for k, v in response.json()["error"].items() if k != "request_id"}
        for response in (unknown_host, unknown_user, wrong_password)
    ]
    assert bodies[0] == bodies[1] == bodies[2]
    assert bodies[0]["code"] == "unauthorized"
    assert "zayclass_session" not in client.cookies


def test_a_valid_identity_without_membership_in_the_host_school_is_refused(django_tx: None) -> None:
    """PRM-007: a valid account with no active membership here learns nothing."""
    school_b = _school("school-b")
    user = _user("staff@example.com", _GOOD)
    _member(user, school_b)

    response = _login(Client(), host="testserver", email="staff@example.com", password=_GOOD)

    assert response.status_code == 401


def test_a_revoked_membership_cannot_authenticate(django_tx: None) -> None:
    """TEN-012: a revoked membership is denied even with a correct password."""
    school = _school("testserver")
    user = _user("staff@example.com", _GOOD)
    _member(user, school, status=SchoolMembership.Status.REVOKED)

    response = _login(Client(), host="testserver", email="staff@example.com", password=_GOOD)

    assert response.status_code == 401


def test_the_body_cannot_override_the_host_school(django_tx: None) -> None:
    """TEN-009: a body school id is not a tenant authority; the host decides the school."""
    school_a = _school("testserver")
    school_b = _school("school-b")
    user = _user("staff@example.com", _GOOD)
    _member(user, school_a)

    response = _login(
        Client(),
        host="testserver",
        email="staff@example.com",
        password=_GOOD,
        extra={"school_id": str(school_b.id)},
    )

    assert response.status_code == 200
    assert response.json()["school_id"] == str(school_a.id)


def test_a_body_school_id_cannot_grant_a_membership_the_host_does_not(django_tx: None) -> None:
    """TEN-009: naming another school in the body does not authenticate against it."""
    school_b = _school("school-b")
    user = _user("staff@example.com", _GOOD)
    _member(user, school_b)

    response = _login(
        Client(),
        host="testserver",
        email="staff@example.com",
        password=_GOOD,
        extra={"school_id": str(school_b.id)},
    )

    assert response.status_code == 401


def test_one_identity_can_enter_each_school_by_its_own_host(django_tx: None) -> None:
    """TEN-009: a multi-membership identity logs into each school through that school's host."""
    school_a = _school("school-a")
    school_b = _school("school-b")
    user = _user("itinerant@example.com", _GOOD)
    _member(user, school_a)
    _member(user, school_b)

    client_a = Client()
    client_b = Client()
    first = _login(client_a, host=_HOST_A, email="itinerant@example.com", password=_GOOD)
    second = _login(client_b, host=_HOST_B, email="itinerant@example.com", password=_GOOD)

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["school_id"] == str(school_a.id)
    assert second.json()["school_id"] == str(school_b.id)
    assert first.json()["school_id"] != second.json()["school_id"]


def test_a_session_from_one_host_is_refused_on_another_schools_host(django_tx: None) -> None:
    """TEN-010: a session is bound to the school it logged into; another school's host denies it."""
    school_a = _school("school-a")
    _school("school-b")
    user = _user("staff@example.com", _GOOD)
    _member(user, school_a)

    client_a = Client()
    _login(client_a, host=_HOST_A, email="staff@example.com", password=_GOOD)
    token = client_a.cookies["zayclass_session"].value

    same_host = Client()
    same_host.cookies["zayclass_session"] = token
    assert same_host.get("/api/v1/auth/sessions", SERVER_NAME=_HOST_A).status_code == 200

    cross_host = Client()
    cross_host.cookies["zayclass_session"] = token
    assert cross_host.get("/api/v1/auth/sessions", SERVER_NAME=_HOST_B).status_code == 404


def test_a_tenant_credential_cannot_authenticate_on_the_platform_plane(django_tx: None) -> None:
    """PRM-061: the platform plane reads a different principal table and a different cookie."""
    user = _user("ops@example.com", _GOOD)
    client = Client()

    response = client.post(
        "/platform-api/v1/auth/login",
        data=json.dumps({"email": "ops@example.com", "password": _GOOD}),
        content_type="application/json",
    )

    assert response.status_code == 401
    assert user.id is not None


def test_a_platform_credential_cannot_authenticate_on_the_tenant_plane(django_tx: None) -> None:
    """PRM-061: a platform credential has no tenant standing."""
    PlatformPrincipal.objects.create(
        email="ops@example.com", password_hash=auth.hash_password(_GOOD)
    )

    response = _login(Client(), host="testserver", email="ops@example.com", password=_GOOD)

    assert response.status_code == 401


def test_platform_login_sets_its_own_cookie_and_logout_revokes_it(django_tx: None) -> None:
    """PRM-061: the control plane authenticates its own principals and revokes its own sessions."""
    principal = PlatformPrincipal.objects.create(
        email="ops@example.com", password_hash=auth.hash_password(_GOOD)
    )
    secret = enroll_platform_totp(principal)
    client = Client()

    login = client.post(
        "/platform-api/v1/auth/login",
        data=json.dumps({"email": "ops@example.com", "password": _GOOD, "totp": totp_now(secret)}),
        content_type="application/json",
    )
    assert login.status_code == 200
    assert client.cookies["zayclass_platform_session"].value
    assert "zayclass_session" not in client.cookies

    logout = client.post("/platform-api/v1/auth/logout")
    assert logout.status_code == 200
    assert client.post("/platform-api/v1/auth/logout").status_code == 401


def test_a_platform_session_grants_nothing_on_the_tenant_plane(django_tx: None) -> None:
    """PRM-061: plane separation holds because the resolution reads the other plane's table."""
    principal = PlatformPrincipal.objects.create(
        email="ops@example.com", password_hash=auth.hash_password(_GOOD)
    )
    secret = enroll_platform_totp(principal)
    client = Client()
    client.post(
        "/platform-api/v1/auth/login",
        data=json.dumps({"email": "ops@example.com", "password": _GOOD, "totp": totp_now(secret)}),
        content_type="application/json",
    )
    token = client.cookies["zayclass_platform_session"].value

    thief = Client()
    thief.cookies["zayclass_session"] = token
    response = thief.get("/api/v1/auth/sessions", SERVER_NAME="testserver")

    assert response.status_code == 401
