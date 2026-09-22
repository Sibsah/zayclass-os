"""HTTP-layer regression for the staff-invitation and responsibility routes.

The service-level suite (``test_staff_identity``) proves the domain rules, but it cannot catch a routing
defect: an unconstrained ``PATCH /staff/{staff_profile_id}`` registered ahead of the static
``POST /staff/invitations`` path swallows the literal segment ``invitations`` and answers ``405``. Ninja
only constrains a path parameter through the explicit ``{uuid:name}`` syntax, so the annotation alone is
not enough. These tests exercise the request path end to end - session, step-up and delegation - so a
future static sibling of the dynamic route cannot silently break issuance again.

The school is resolved from the request host, so each test's host matches a fixed slug; each test logs in
as its own uniquely-addressed account so the process-local rate limiter is never shared between tests.
"""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID, uuid4

import pytest
from django.test import Client, override_settings

from domains.organization.roles import OWNER_ROLE_TEMPLATE_ID
from platform_core.authorization.models import RoleAssignment
from platform_core.identity import authentication as auth
from platform_core.identity.models import User
from platform_core.identity.rate_limits import InMemoryRateLimiter
from platform_core.tenancy.models import School
from tests.organization.support import bind
from tests.support import enroll_user_totp, seed_member

PASSWORD = "corr" + "ect-horse-battery"
SLUG = "staff-api"
HOST = "staff-api.testserver"
TEACHER_TEMPLATE_ID = UUID("b0b1a5e2-0000-4000-8000-000000000004")


@pytest.fixture(autouse=True)
def _allowed_hosts() -> Any:
    with override_settings(ALLOWED_HOSTS=["testserver", HOST]):
        yield


@pytest.fixture(autouse=True)
def _isolated_limiter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("api.v1.endpoints.auth.default_rate_limiter", lambda: InMemoryRateLimiter())
    monkeypatch.setattr(
        "api.v1.endpoints.organization.default_rate_limiter", lambda: InMemoryRateLimiter()
    )


def _school() -> School:
    return School.objects.create(name="Staff API School", slug=SLUG, status=School.Status.ACTIVE)


def _owner(school: School) -> tuple[User, str]:
    user = User.objects.create(
        email=f"owner-{uuid4().hex[:10]}@example.com", password_hash=auth.hash_password(PASSWORD)
    )
    membership = seed_member(user, school)
    bind(school.id)
    try:
        RoleAssignment.objects.create(membership=membership, role_id=OWNER_ROLE_TEMPLATE_ID)
    finally:
        bind(None)
    return user, enroll_user_totp(user)


def _log_in(client: Client, *, email: str, secret: str) -> None:
    now = auth.utcnow().timestamp()
    response = client.post(
        "/api/v1/auth/login",
        data=json.dumps(
            {"email": email, "password": PASSWORD, "totp": auth.totp_code(secret, timestamp=now)}
        ),
        content_type="application/json",
        SERVER_NAME=HOST,
    )
    assert response.status_code == 200, response.content


def _step_up(client: Client, secret: str) -> None:
    now = auth.utcnow().timestamp()
    response = client.post(
        "/api/v1/auth/step-up",
        data=json.dumps({"code": auth.totp_code(secret, timestamp=now + 30)}),
        content_type="application/json",
        SERVER_NAME=HOST,
    )
    assert response.status_code == 200, response.content


def _post(client: Client, path: str, body: dict[str, Any]) -> Any:
    return client.post(
        path,
        data=json.dumps(body),
        content_type="application/json",
        SERVER_NAME=HOST,
    )


def _body(response: Any) -> dict[str, Any]:
    data = response.json()
    assert isinstance(data, dict)
    return data


def _invitation_body(email: str = "newteacher@example.com") -> dict[str, Any]:
    return {
        "recipient_email": email,
        "first_name": "New",
        "last_name": "Teacher",
        "reason": "Initial appointment",
        "job_title": "Class teacher",
        "category": "academic",
        "employee_number": "",
        "personal_phone": "",
        "role_ids": [],
    }


def _ready_owner() -> tuple[Client, School]:
    school = _school()
    user, secret = _owner(school)
    client = Client()
    _log_in(client, email=user.email, secret=secret)
    _step_up(client, secret)
    return client, school


def test_owner_issues_staff_invitation(django_tx: None) -> None:
    """The static invitation route wins over the dynamic ``PATCH /staff/{id}``; it must not be a 405."""
    client, _ = _ready_owner()

    response = _post(client, "/api/v1/enrollment/staff/invitations", _invitation_body())

    assert response.status_code == 200, response.content
    data = _body(response)
    assert data["recipient_email"] == "newteacher@example.com"
    assert UUID(str(data["invitation_id"]))
    assert isinstance(data["token"], str) and data["token"] != ""
    assert "expires_at" in data


def test_owner_delegates_a_role_on_an_invitation(django_tx: None) -> None:
    """The invitation carries a role inside the Owner's ceiling, and the route is reachable."""
    client, _ = _ready_owner()
    body = _invitation_body("delegated@example.com")
    body["role_ids"] = [str(TEACHER_TEMPLATE_ID)]

    response = _post(client, "/api/v1/enrollment/staff/invitations", body)

    assert response.status_code == 200, response.content


def test_owner_role_cannot_be_delegated_over_http(django_tx: None) -> None:
    """ADR-0024: the Owner template is refused by the ceiling; the route returns a plain forbidden."""
    client, _ = _ready_owner()
    body = _invitation_body("owner2@example.com")
    body["role_ids"] = [str(OWNER_ROLE_TEMPLATE_ID)]

    response = _post(client, "/api/v1/enrollment/staff/invitations", body)

    assert response.status_code == 403, response.content
    assert _body(response)["error"]["code"] == "forbidden"


def test_invitation_requires_a_fresh_step_up(django_tx: None) -> None:
    """Ordinary login is not step-up; the write is refused as a freshness demand, not a 405 or denial."""
    school = _school()
    user, secret = _owner(school)
    client = Client()
    _log_in(client, email=user.email, secret=secret)

    response = _post(client, "/api/v1/enrollment/staff/invitations", _invitation_body())

    assert response.status_code == 403, response.content
    assert _body(response)["error"]["code"] == "step_up_required"


def test_responsibility_assignment_route_is_reachable(django_tx: None) -> None:
    """``POST /staff/responsibilities`` shares the dynamic-route shadow; it must resolve to its handler."""
    client, school = _ready_owner()
    target = User.objects.create(
        email=f"target-{uuid4().hex[:10]}@example.com", password_hash=auth.hash_password(PASSWORD)
    )
    membership = seed_member(target, school)

    response = _post(
        client,
        "/api/v1/enrollment/staff/responsibilities",
        {
            "membership_id": str(membership.id),
            "role_id": str(TEACHER_TEMPLATE_ID),
            "reason": "Covers a colleague's classes",
        },
    )

    assert response.status_code == 200, response.content
    assert _body(response)["role_id"] == str(TEACHER_TEMPLATE_ID)


def test_invitation_verify_route_is_reachable(django_tx: None) -> None:
    """The unauthenticated verify path is reachable; a bad token is a domain refusal, never a 405."""
    response = Client().post(
        "/api/v1/enrollment/staff/invitations/verify",
        data=json.dumps({"token": "not-a-real-token"}),
        content_type="application/json",
        SERVER_NAME=HOST,
    )

    assert response.status_code != 405, response.content
