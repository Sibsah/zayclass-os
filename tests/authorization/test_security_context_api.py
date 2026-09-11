"""The security-context endpoints: ``/api/v1/auth/me`` and ``/platform-api/v1/auth/me``.

The shells render their account, school and navigation from these two reads, so they are the boundary
between "the browser was told" and "the server decides". The tests drive the real middleware chain, the
real session rows and the real row-level-security setting; nothing here asserts against a mocked
context.

The properties, and the register row each answers:

    * no unauthenticated caller receives a context (PRM-001);
    * a tenant context carries exactly the bound school, its membership and the effective permissions,
      and a platform context carries no school and no membership at all (PRM-061, PRM-072);
    * a tenant session cannot become a platform context and a platform session cannot become a tenant
      one, even when the token is transplanted into the other plane's cookie (PRM-061);
    * a revoked or expired session is refused (PRM-059);
    * a session bound to one school is refused on another school's host (TEN-009);
    * the payload carries no credential, session token or recovery material, and a client-supplied
      permission is not authority (CRITICAL SECURITY PRINCIPLE);
    * the issued cookie is HttpOnly and SameSite (SEC-019).

The tests seed membership rows through ``tests.support.seed_member``, which binds the tenant for the
fixture insert rather than using the TEN-004/005 toggle, so no test here claims the RLS-independence
obligation it does not exercise.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from django.test import Client, override_settings

from platform_core.identity import authentication as auth
from platform_core.identity.models import PlatformPrincipal, SchoolMembership, Session, User
from platform_core.identity.rate_limits import InMemoryRateLimiter
from platform_core.tenancy.models import School
from tests.support import enroll_platform_totp, seed_member, totp_now

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
_GOOD = "corr" + "ect-horse-battery"
_HOST_A = "school-a.testserver"
_HOST_B = "school-b.testserver"
_ALLOWED = ["testserver", _HOST_A, _HOST_B]
_TENANT_COOKIE = "zayclass_session"
_PLATFORM_COOKIE = "zayclass_platform_session"


@pytest.fixture(autouse=True)
def _allowed_hosts() -> Any:
    with override_settings(ALLOWED_HOSTS=_ALLOWED):
        yield


@pytest.fixture(autouse=True)
def _isolated_limiter(monkeypatch: pytest.MonkeyPatch) -> None:
    fresh = InMemoryRateLimiter()
    monkeypatch.setattr("api.v1.endpoints.auth.default_rate_limiter", lambda: fresh)
    monkeypatch.setattr("api.platform.endpoints.auth.default_rate_limiter", lambda: fresh)


def _school(slug: str, *, name: str | None = None, domain: str = "") -> School:
    return School.objects.create(
        name=name or f"School {slug}",
        slug=slug,
        status=School.Status.ACTIVE,
        custom_domain=domain,
    )


def _user(email: str) -> User:
    return User.objects.create(email=email, password_hash=auth.hash_password(_GOOD))


def _member(user: User, school: School, *, status: str = SchoolMembership.Status.ACTIVE) -> None:
    seed_member(user, school, status=status)


def _tenant_login(client: Client, *, host: str, email: str) -> Any:
    return client.post(
        "/api/v1/auth/login",
        data=json.dumps({"email": email, "password": _GOOD}),
        content_type="application/json",
        SERVER_NAME=host,
    )


def _platform_login(client: Client, *, email: str, secret: str) -> Any:
    return client.post(
        "/platform-api/v1/auth/login",
        data=json.dumps({"email": email, "password": _GOOD, "totp": totp_now(secret)}),
        content_type="application/json",
    )


def _tenant_context(client: Client, *, host: str) -> Any:
    return client.get("/api/v1/auth/me", SERVER_NAME=host)


def _platform_context(client: Client) -> Any:
    return client.get("/platform-api/v1/auth/me")


def test_an_anonymous_caller_receives_neither_context(django_tx: None) -> None:
    """PRM-001: both context reads fail closed with no credential."""
    anonymous = Client()
    tenant = _tenant_context(anonymous, host="testserver")
    platform = _platform_context(anonymous)
    assert tenant.status_code == 401
    assert platform.status_code == 401
    assert "school" not in json.dumps(tenant.json())
    assert "principal" not in json.dumps(platform.json())


def test_a_tenant_context_carries_the_bound_school_and_effective_permissions(
    django_tx: None,
) -> None:
    """TEN-009: the context is the bound school's, resolved from the host and the session."""
    school = _school("testserver", name="School of Test")
    user = _user("staff@example.com")
    _member(user, school)
    client = Client()
    assert _tenant_login(client, host="testserver", email="staff@example.com").status_code == 200

    response = _tenant_context(client, host="testserver")

    assert response.status_code == 200
    body = response.json()
    assert body["plane"] == "tenant"
    assert body["school"]["id"] == str(school.id)
    assert body["school"]["name"] == "School of Test"
    assert body["principal"]["email"] == "staff@example.com"
    assert body["membership"]["status"] == SchoolMembership.Status.ACTIVE
    assert isinstance(body["permissions"], list)
    assert body["session"]["mfa_satisfied"] is False


def test_a_platform_context_carries_no_tenant_standing(django_tx: None) -> None:
    """PRM-072: the platform context has no school membership by construction."""
    principal = PlatformPrincipal.objects.create(
        email="ops@example.com", password_hash=auth.hash_password(_GOOD)
    )
    secret = enroll_platform_totp(principal)
    client = Client()
    assert _platform_login(client, email="ops@example.com", secret=secret).status_code == 200

    response = _platform_context(client)

    assert response.status_code == 200
    body = response.json()
    assert body["plane"] == "platform"
    assert body["principal"]["email"] == "ops@example.com"
    assert isinstance(body["permissions"], list)
    assert "school" not in body
    assert "membership" not in body


def test_a_tenant_session_cannot_read_the_platform_context(django_tx: None) -> None:
    """PRM-061: the tenant cookie is not the platform cookie, and a transplant still fails."""
    school = _school("testserver")
    user = _user("staff@example.com")
    _member(user, school)
    client = Client()
    _tenant_login(client, host="testserver", email="staff@example.com")

    assert _platform_context(client).status_code == 401

    token = client.cookies[_TENANT_COOKIE].value
    thief = Client()
    thief.cookies[_PLATFORM_COOKIE] = token
    assert _platform_context(thief).status_code == 401


def test_a_platform_session_cannot_read_the_tenant_context(django_tx: None) -> None:
    """PRM-061: a platform token resolved on the tenant plane finds no tenant session."""
    principal = PlatformPrincipal.objects.create(
        email="ops@example.com", password_hash=auth.hash_password(_GOOD)
    )
    secret = enroll_platform_totp(principal)
    client = Client()
    _platform_login(client, email="ops@example.com", secret=secret)

    assert _tenant_context(client, host="testserver").status_code == 401

    token = client.cookies[_PLATFORM_COOKIE].value
    thief = Client()
    thief.cookies[_TENANT_COOKIE] = token
    assert _tenant_context(thief, host="testserver").status_code == 401


def test_a_revoked_session_is_refused_at_the_context_endpoint(django_tx: None) -> None:
    """PRM-059: revocation is immediate, not a hint the read may ignore."""
    school = _school("testserver")
    user = _user("staff@example.com")
    _member(user, school)
    client = Client()
    _tenant_login(client, host="testserver", email="staff@example.com")
    token = client.cookies[_TENANT_COOKIE].value
    assert _tenant_context(client, host="testserver").status_code == 200

    assert client.post("/api/v1/auth/logout").status_code == 200

    after = Client()
    after.cookies[_TENANT_COOKIE] = token
    denied = _tenant_context(after, host="testserver")
    assert denied.status_code in {401, 404}
    assert str(school.id) not in denied.content.decode()


def test_an_expired_session_is_refused_at_the_context_endpoint(django_tx: None) -> None:
    """PRM-059: an expired session resolves to the uniform failure."""
    school = _school("testserver")
    user = _user("staff@example.com")
    _member(user, school)
    client = Client()
    _tenant_login(client, host="testserver", email="staff@example.com")

    Session.objects.filter(user=user).update(expires_at=NOW - timedelta(hours=1))

    denied = _tenant_context(client, host="testserver")
    assert denied.status_code in {401, 404}
    assert str(school.id) not in denied.content.decode()


def test_a_session_bound_to_one_school_is_refused_on_another_schools_host(django_tx: None) -> None:
    """TEN-009: a host is not a selectable field; another school's address discloses nothing."""
    school_a = _school("school-a")
    school_b = _school("school-b", name="School B")
    user = _user("staff@example.com")
    _member(user, school_a)
    client = Client()
    _tenant_login(client, host=_HOST_A, email="staff@example.com")
    token = client.cookies[_TENANT_COOKIE].value

    cross = Client()
    cross.cookies[_TENANT_COOKIE] = token
    response = _tenant_context(cross, host=_HOST_B)

    assert response.status_code == 404
    assert "School B" not in response.content.decode()
    assert str(school_b.id) not in response.content.decode()


def test_the_context_payload_contains_no_credential_material(django_tx: None) -> None:
    """SECURITY: the read the shell renders exposes no secret, token or recovery material."""
    school = _school("testserver")
    user = _user("staff@example.com")
    _member(user, school)
    client = Client()
    _tenant_login(client, host="testserver", email="staff@example.com")
    token = client.cookies[_TENANT_COOKIE].value

    rendered = _tenant_context(client, host="testserver").content.decode()

    assert token not in rendered
    assert _GOOD not in rendered
    for forbidden in ("password", "token_hash", "secret", "recovery", "mfa_secret", "sessionid"):
        assert forbidden not in rendered.lower()


def test_a_client_supplied_permission_is_not_authority(django_tx: None) -> None:
    """CRITICAL SECURITY PRINCIPLE: permissions come from the session's rows, never the request."""
    school = _school("testserver")
    user = _user("staff@example.com")
    _member(user, school)
    client = Client()
    _tenant_login(client, host="testserver", email="staff@example.com")

    response = client.get(
        "/api/v1/auth/me?permissions=platform.manage_tenants",
        SERVER_NAME="testserver",
        HTTP_X_PERMISSIONS="platform.manage_tenants",
    )

    assert response.status_code == 200
    assert response.json()["permissions"] == []


def test_login_sets_hardened_session_cookies(django_tx: None) -> None:
    """SEC-019: the issued bus cookies are HttpOnly and SameSite, never script-readable."""
    school = _school("testserver")
    user = _user("staff@example.com")
    _member(user, school)
    tenant = Client()
    _tenant_login(tenant, host="testserver", email="staff@example.com")
    tenant_cookie = tenant.cookies[_TENANT_COOKIE]
    assert tenant_cookie["httponly"] is True
    assert str(tenant_cookie["samesite"]).lower() in {"lax", "strict"}

    ops_principal = PlatformPrincipal.objects.create(
        email="ops@example.com", password_hash=auth.hash_password(_GOOD)
    )
    ops_secret = enroll_platform_totp(ops_principal)
    platform = Client()
    _platform_login(platform, email="ops@example.com", secret=ops_secret)
    platform_cookie = platform.cookies[_PLATFORM_COOKIE]
    assert platform_cookie["httponly"] is True
    assert str(platform_cookie["samesite"]).lower() in {"lax", "strict"}


def test_a_unique_token_is_minted_per_login(django_tx: None) -> None:
    """SECURITY: no fixed identifier is reused, so there is no pre-authentication session to fix."""
    school = _school("testserver")
    user = _user("staff@example.com")
    _member(user, school)

    first = Client()
    second = Client()
    _tenant_login(first, host="testserver", email="staff@example.com")
    _tenant_login(second, host="testserver", email="staff@example.com")

    token_one = first.cookies[_TENANT_COOKIE].value
    token_two = second.cookies[_TENANT_COOKIE].value
    assert token_one != token_two
    assert str(uuid4()) not in (token_one, token_two)
