"""Explicit CSRF protection for cookie-authenticated browser requests.

A browser carries the session cookie ambiently, so an attacker page can make it issue a state-changing
request. The API enforces Django's CSRF check for those requests (``config.middleware.BrowserCsrfMiddleware``)
and refuses a request with no token, a stale token or a hostile ``Origin``. The login route is included,
so a cross-site login attempt is refused too.

A client that presents ``Authorization: Bearer`` is deliberately exempt: the token is not attached by a
browser, an attacker page cannot set the header cross-origin, and the client holds the token on purpose.
The distinction is asserted here rather than assumed.

The register rows: PRM-001 (state-changing endpoints need a principal), PRM-059 (revocation is real),
SEC-019 (the cookie the CSRF check protects is hardened). There is no CSRF-specific register row; the
behaviour is required by SECURITY STANDARD and 04-AUTHENTICATION.md section 5, and these tests are the
coverage the register row would carry once one exists.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from django.test import Client, override_settings

from platform_core.identity import authentication as auth
from platform_core.identity.models import User
from platform_core.identity.rate_limits import InMemoryRateLimiter
from platform_core.tenancy.models import School
from tests.support import seed_member

_GOOD = "corr" + "ect-horse-battery"
_WRONG = "def" + "initely-not-the-password"
_HOST_A = "school-a.testserver"
_ALLOWED = ["testserver", _HOST_A]
_CSRF_COOKIE = "csrftoken"
_CSRF_HEADER = "HTTP_X_CSRFTOKEN"
_TENANT_COOKIE = "zayclass_session"


@pytest.fixture(autouse=True)
def _allowed_hosts() -> Any:
    with override_settings(ALLOWED_HOSTS=_ALLOWED):
        yield


@pytest.fixture(autouse=True)
def _isolated_limiter(monkeypatch: pytest.MonkeyPatch) -> None:
    fresh = InMemoryRateLimiter()
    monkeypatch.setattr("api.v1.endpoints.auth.default_rate_limiter", lambda: fresh)
    monkeypatch.setattr("api.platform.endpoints.auth.default_rate_limiter", lambda: fresh)


def _school(slug: str, *, domain: str = "") -> School:
    return School.objects.create(
        name=f"School {slug}", slug=slug, status=School.Status.ACTIVE, custom_domain=domain
    )


def _user(email: str, password: str) -> User:
    return User.objects.create(email=email, password_hash=auth.hash_password(password))


def _member(user: User, school: School) -> None:
    seed_member(user, school)


def _login_body(email: str, password: str) -> str:
    return json.dumps({"email": email, "password": password})


def _server_with_school() -> tuple[User, School]:
    school = _school("testserver")
    user = _user("staff@example.com", _GOOD)
    _member(user, school)
    return user, school


def _seed_csrf(client: Client) -> str:
    """Fetch a page so the server sets the CSRF cookie, then return the double-submit token."""
    client.get("/login", SERVER_NAME="testserver")
    return client.cookies[_CSRF_COOKIE].value


def test_login_without_a_csrf_token_is_refused(django_tx: None) -> None:
    """SECURITY: a browser POST to login with no CSRF proof is refused before any credential work."""
    _server_with_school()
    client = Client(enforce_csrf_checks=True)

    response = client.post(
        "/api/v1/auth/login",
        data=_login_body("staff@example.com", _GOOD),
        content_type="application/json",
        SERVER_NAME="testserver",
    )

    assert response.status_code == 403
    assert _TENANT_COOKIE not in client.cookies


def test_login_with_a_valid_csrf_token_is_accepted(django_tx: None) -> None:
    """SECURITY: the same request with the page's double-submit token is accepted."""
    _server_with_school()
    client = Client(enforce_csrf_checks=True)
    token = _seed_csrf(client)

    response = client.post(
        "/api/v1/auth/login",
        data=_login_body("staff@example.com", _GOOD),
        content_type="application/json",
        SERVER_NAME="testserver",
        **{_CSRF_HEADER: token},
    )

    assert response.status_code == 200
    assert client.cookies[_TENANT_COOKIE].value


def test_a_hostile_origin_is_refused_even_with_a_valid_token(django_tx: None) -> None:
    """SECURITY: a cross-site origin cannot ride the ambient cookie even if it guesses the token."""
    _server_with_school()
    client = Client(enforce_csrf_checks=True)
    token = _seed_csrf(client)

    response = client.post(
        "/api/v1/auth/login",
        data=_login_body("staff@example.com", _GOOD),
        content_type="application/json",
        SERVER_NAME="testserver",
        HTTP_ORIGIN="https://evil.example",
        **{_CSRF_HEADER: token},
    )

    assert response.status_code == 403


def test_a_cookie_authenticated_state_change_is_refused_without_csrf(django_tx: None) -> None:
    """PRM-001/PRM-059: logout is refused without the CSRF proof and succeeds with it."""
    _server_with_school()
    client = Client(enforce_csrf_checks=True)
    token = _seed_csrf(client)
    login = client.post(
        "/api/v1/auth/login",
        data=_login_body("staff@example.com", _GOOD),
        content_type="application/json",
        SERVER_NAME="testserver",
        **{_CSRF_HEADER: token},
    )
    assert login.status_code == 200

    denied = client.post("/api/v1/auth/logout", SERVER_NAME="testserver")
    assert denied.status_code == 403

    accepted = client.post("/api/v1/auth/logout", SERVER_NAME="testserver", **{_CSRF_HEADER: token})
    assert accepted.status_code == 200


def test_a_bearer_client_is_exempt_from_the_browser_csrf_check(django_tx: None) -> None:
    """SECURITY: a non-browser client holding the token is not forced through a cookie token dance."""
    _server_with_school()
    browser = Client(enforce_csrf_checks=True)
    token = _seed_csrf(browser)
    login = browser.post(
        "/api/v1/auth/login",
        data=_login_body("staff@example.com", _GOOD),
        content_type="application/json",
        SERVER_NAME="testserver",
        **{_CSRF_HEADER: token},
    )
    assert login.status_code == 200
    raw_token = browser.cookies[_TENANT_COOKIE].value

    api_client = Client(enforce_csrf_checks=True)
    listing = api_client.get(
        "/api/v1/auth/sessions",
        SERVER_NAME="testserver",
        HTTP_AUTHORIZATION="Bearer " + raw_token,
    )
    assert listing.status_code == 200

    # A bearer POST is a deliberate client action, not ambient authority, so no CSRF token is required.
    logout = api_client.post(
        "/api/v1/auth/logout",
        SERVER_NAME="testserver",
        HTTP_AUTHORIZATION="Bearer " + raw_token,
    )
    assert logout.status_code == 200


def test_an_unauthenticated_state_change_is_still_refused_with_csrf(django_tx: None) -> None:
    """PRM-001: CSRF is not a substitute for authentication; logout stays 401 without a session."""
    client = Client(enforce_csrf_checks=True)
    token = _seed_csrf(client)

    response = client.post("/api/v1/auth/logout", SERVER_NAME="testserver", **{_CSRF_HEADER: token})

    assert response.status_code == 401


def test_the_platform_plane_applies_the_same_cookie_csrf_check() -> None:
    """SECURITY: the control plane is a separate origin but not an exempt one; a browser POST needs
    the double-submit token there too."""
    client = Client(enforce_csrf_checks=True)
    client.get("/platform/login", SERVER_NAME="testserver")
    token = client.cookies[_CSRF_COOKIE].value

    denied = client.post(
        "/platform-api/v1/auth/login",
        data=_login_body("ops@example.com", _GOOD),
        content_type="application/json",
        SERVER_NAME="testserver",
    )
    accepted = client.post(
        "/platform-api/v1/auth/login",
        data=_login_body("ops@example.com", _GOOD),
        content_type="application/json",
        SERVER_NAME="testserver",
        **{_CSRF_HEADER: token},
    )

    assert denied.status_code == 403
    # With the token the request reaches authentication, which fails uniformly for an unknown principal.
    assert accepted.status_code == 401
