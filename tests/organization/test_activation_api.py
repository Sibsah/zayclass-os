"""The organization HTTP boundary: activation, profile, branding and completion.

Drives the real middleware chain, the real session rows and the real row-level-security setting, so a
successful call here is the same path a deployment runs. The school is resolved from the request host
and never from the body.
"""

from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

import pytest
from django.test import Client, override_settings

from control_plane.subscriptions import services as subscriptions
from control_plane.subscriptions.models import Plan
from platform_core.identity import authentication as auth
from platform_core.identity.models import User
from platform_core.identity.rate_limits import InMemoryRateLimiter
from platform_core.tenancy.models import School
from tests.organization.support import NOW, grant_role, platform_actor
from tests.support import enroll_user_totp, seed_member

PASSWORD = "corr" + "ect-horse-battery"
SLUG = "onboard"
HOST = "onboard.testserver"
EMAIL = "owner@example.com"

COMPLETE = "organization.complete_onboarding"
VIEW = "organization.view_school_profile"
CONFIGURE = "organization.configure_school"
BRANDING = "organization.manage_branding"


@pytest.fixture(autouse=True)
def _allowed_hosts() -> Any:
    with override_settings(ALLOWED_HOSTS=["testserver", HOST]):
        yield


@pytest.fixture(autouse=True)
def _isolated_limiter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "api.v1.endpoints.organization.default_rate_limiter", lambda: InMemoryRateLimiter()
    )


def _school(slug: str = SLUG, *, status: str = School.Status.PROVISIONED) -> School:
    return School.objects.create(name=f"School {slug}", slug=slug, status=status)


def _owner(school: School) -> str:
    user = User.objects.create(email=EMAIL, password_hash=auth.hash_password(PASSWORD))
    membership = seed_member(user, school)
    grant_role(membership, (COMPLETE, VIEW, CONFIGURE, BRANDING), name="Owner bundle")
    return enroll_user_totp(user)


def _log_in(client: Client, secret: str) -> None:
    # Login consumes the current TOTP counter (replay protection), so step-up must present a fresh
    # code from the next window; the one-window drift tolerance accepts it immediately.
    now = auth.utcnow().timestamp()
    response = client.post(
        "/api/v1/auth/login",
        data=json.dumps(
            {"email": EMAIL, "password": PASSWORD, "totp": auth.totp_code(secret, timestamp=now)}
        ),
        content_type="application/json",
        SERVER_NAME=HOST,
    )
    assert response.status_code == 200
    step_up = client.post(
        "/api/v1/auth/step-up",
        data=json.dumps({"code": auth.totp_code(secret, timestamp=now + 30)}),
        content_type="application/json",
        SERVER_NAME=HOST,
    )
    assert step_up.status_code == 200


def _activation_code(school: School) -> str:
    plan = Plan.objects.create(
        name="Standard",
        code=f"std-{uuid4().hex[:8]}",
        unit_price_minor=100_000,
        currency="NGN",
        billing_period_days=365,
    )
    officer, _ = platform_actor("platform.provision_tenant")
    subscription = subscriptions.create_subscription(
        officer,
        school_id=school.id,
        plan_id=plan.id,
        licensed_quantity=1,
        requires_prepayment=False,
        now=NOW,
    )
    plaintext, _row = subscriptions.generate_activation_code(
        officer, subscription_id=subscription.id, now=NOW
    )
    return plaintext


def test_the_full_activation_and_onboarding_flow(django_tx: None) -> None:
    school = _school()
    secret = _owner(school)
    code = _activation_code(school)
    client = Client()
    _log_in(client, secret)

    before = client.get("/api/v1/organization/activation", SERVER_NAME=HOST)
    assert before.status_code == 200
    assert before.json()["can_redeem"] is True

    redeemed = client.post(
        "/api/v1/organization/activation",
        data=json.dumps({"code": code}),
        content_type="application/json",
        SERVER_NAME=HOST,
    )
    assert redeemed.status_code == 200
    assert redeemed.json()["status"] == School.Status.ONBOARDING
    assert redeemed.json()["already_onboarded"] is False
    assert code not in redeemed.content.decode()

    retry = client.post(
        "/api/v1/organization/activation",
        data=json.dumps({"code": code}),
        content_type="application/json",
        SERVER_NAME=HOST,
    )
    assert retry.status_code == 200
    assert retry.json()["already_onboarded"] is True

    after = client.get("/api/v1/organization/activation", SERVER_NAME=HOST)
    assert after.json()["onboarding"] is True

    completed = client.post("/api/v1/organization/onboarding/complete", SERVER_NAME=HOST)
    assert completed.status_code == 200
    assert completed.json()["status"] == School.Status.ACTIVE
    assert School.objects.get(id=school.id).status == School.Status.ACTIVE

    # Completion is not idempotent activation: re-running it is refused.
    again = client.post("/api/v1/organization/onboarding/complete", SERVER_NAME=HOST)
    assert again.status_code == 409


def test_profile_and_branding_round_trip(django_tx: None) -> None:
    school = _school()
    secret = _owner(school)
    client = Client()
    _log_in(client, secret)

    profile = client.patch(
        "/api/v1/organization/profile",
        data=json.dumps({"name": "Renamed School", "official_website": "https://a.example.com"}),
        content_type="application/json",
        SERVER_NAME=HOST,
    )
    assert profile.status_code == 200
    assert profile.json()["slug"] == school.slug

    branding = client.put(
        "/api/v1/organization/branding",
        data=json.dumps({"primary_colour": "#AABBCC"}),
        content_type="application/json",
        SERVER_NAME=HOST,
    )
    assert branding.status_code == 200
    assert branding.json()["primary_colour"] == "#aabbcc"

    refused = client.put(
        "/api/v1/organization/branding",
        data=json.dumps({"primary_colour": "rgb(0, 0, 0)"}),
        content_type="application/json",
        SERVER_NAME=HOST,
    )
    assert refused.status_code == 409


def test_a_body_school_id_cannot_redirect_the_redemption(django_tx: None) -> None:
    """TEN-009: the bound host decides the school; a named school in the body is ignored."""
    school = _school()
    other = _school(f"other-{uuid4().hex[:8]}", status=School.Status.ACTIVE)
    secret = _owner(school)
    code = _activation_code(school)
    client = Client()
    _log_in(client, secret)

    response = client.post(
        "/api/v1/organization/activation",
        data=json.dumps({"code": code, "school_id": str(other.id)}),
        content_type="application/json",
        SERVER_NAME=HOST,
    )

    assert response.status_code == 200
    assert School.objects.get(id=school.id).status == School.Status.ONBOARDING
    assert School.objects.get(id=other.id).status == School.Status.ACTIVE
