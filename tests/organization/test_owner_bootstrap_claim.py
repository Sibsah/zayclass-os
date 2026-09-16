"""The human owner-invitation claim path: server-side exchange and the journey frame (ADR-0025).

The audit finding these tests close is reachability: the links the domain emails point at ``/claim`` and
``/claim/verify-email``, and before this they resolved to nothing. These tests drive the real web views,
so they exercise the host resolution, the row-level security binding and the bootstrap service the same
way a deployment does.

The security properties they pin are the ones the invitation secret's whole design rests on: the link
exchanges for the purpose-limited bootstrap cookie and nothing else - no tenant session, no membership,
no role assignment, no platform principal and no email-control assertion - and the redirect never carries
the secret forward.
"""

from __future__ import annotations

import re
from datetime import timedelta
from uuid import uuid4

import pytest
from django.conf import settings
from django.http import HttpRequest, HttpResponse
from django.test import Client, RequestFactory, override_settings

from domains.organization import bootstrap, services
from domains.organization.models import OwnerBootstrapSession
from platform_core.authorization.models import RoleAssignment
from platform_core.identity.authentication import utcnow
from platform_core.identity.models import SchoolMembership
from platform_core.identity.owner_bootstrap import BootstrapAssurance, bootstrap_cookie_name
from platform_core.identity.rate_limits import InMemoryRateLimiter, RateLimitKey
from platform_core.identity.security_email import DeliveryState, SecurityMessage
from platform_core.tenancy.models import School
from tests.organization.support import platform_actor, tenant_scope

PROVISION = "platform.provision_tenant"
KEYS = RateLimitKey("tenant")
TENANT_COOKIE = "zayclass_session"

# The web views call ``utcnow()`` rather than accepting a clock, so the invitation must be minted
# against the wall clock the view will read. The small drift between this and each view call is well
# inside the invitation's hour-long window and the bootstrap's own TTL.
NOW = utcnow()


class _Capture:
    """A security-email provider that records the messages so a test can read the one-time link."""

    def __init__(self) -> None:
        self.messages: list[SecurityMessage] = []

    def send(self, message: SecurityMessage) -> DeliveryState:
        self.messages.append(message)
        return DeliveryState.SUBMITTED

    def last_challenge(self) -> str:
        body = self.messages[-1].text_body
        match = re.search(r"[?&]challenge=([A-Za-z0-9_\-]+)", body)
        assert match is not None, body
        return match.group(1)


def _provision(
    recipient: str = "owner@example.com", *, expires_in: timedelta = timedelta(hours=1)
) -> services.ProvisionedSchool:
    actor, _ = platform_actor(PROVISION, step_up=NOW - timedelta(minutes=1))
    return services.provision_school_with_owner_invitation(
        actor,
        name="Claim School",
        slug=f"claim-{uuid4().hex[:10]}",
        recipient_email=recipient,
        reason="initial provisioning",
        now=NOW,
        expires_in=expires_in,
    )


def _host(school: School) -> str:
    return f"{school.slug}.example.com"


def _request(path: str, host: str) -> HttpRequest:
    return RequestFactory().get(path, SERVER_NAME=host)


@pytest.fixture(autouse=True)
def _fresh_limiter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("web.views.default_rate_limiter", lambda: InMemoryRateLimiter())


def _open_via_view(provisioned: services.ProvisionedSchool) -> HttpResponse:
    from web import views

    host = _host(provisioned.school)
    with override_settings(ALLOWED_HOSTS=["testserver", host]):
        return views.tenant_claim(_request(f"/claim?invitation={provisioned.token}", host))


def test_the_invitation_link_exchanges_for_a_bootstrap_cookie_only(django_tx: None) -> None:
    """The emailed link opens the bootstrap, sets its own cookie, and grants nothing else."""
    provisioned = _provision()
    response = _open_via_view(provisioned)

    assert response.status_code == 303
    assert response["Location"] == "/claim"
    assert response["Referrer-Policy"] == "no-referrer"
    assert bootstrap_cookie_name() in response.cookies
    assert TENANT_COOKIE not in response.cookies
    assert provisioned.token not in response["Location"]
    assert provisioned.token not in response.content.decode()

    school = provisioned.school
    with tenant_scope(school.id):
        assert OwnerBootstrapSession.objects.filter(school_id=school.id).count() == 1
        assert not SchoolMembership.objects.filter(school_id=school.id).exists()
        assert not RoleAssignment.objects.filter(membership__school_id=school.id).exists()


def test_the_opened_bootstrap_has_no_email_control_and_no_authentication(django_tx: None) -> None:
    provisioned = _provision()
    response = _open_via_view(provisioned)
    token = response.cookies[bootstrap_cookie_name()].value
    status = bootstrap.describe_bootstrap(
        host=_host(provisioned.school), bootstrap_token=token, now=NOW
    )
    assert status.assurance is BootstrapAssurance.OPENED
    assert status.email_verified is False
    assert status.authenticated is False
    assert status.mfa_satisfied is False


def test_an_invalid_invitation_sets_no_cookie_and_redirects_generically(django_tx: None) -> None:
    from web import views

    school = School.objects.create(name="Claim School", slug=f"claim-{uuid4().hex[:8]}")
    host = _host(school)
    with override_settings(ALLOWED_HOSTS=["testserver", host]):
        response = views.tenant_claim(_request(f"/claim?invitation={uuid4().hex}", host))

    assert response.status_code == 303
    assert response["Location"] == "/claim"
    assert bootstrap_cookie_name() not in response.cookies
    assert TENANT_COOKIE not in response.cookies


def test_an_expired_invitation_sets_no_cookie(django_tx: None) -> None:
    provisioned = _provision(expires_in=timedelta(seconds=-1))
    response = _open_via_view(provisioned)
    assert response.status_code == 303
    assert bootstrap_cookie_name() not in response.cookies


def test_a_cross_tenant_invitation_cannot_open_on_another_schools_host(django_tx: None) -> None:
    """The host, never the token, decides the school (TEN-038)."""
    from web import views

    provisioned = _provision()
    other = School.objects.create(name="Other", slug=f"other-{uuid4().hex[:8]}")
    host = _host(other)
    with override_settings(ALLOWED_HOSTS=["testserver", host]):
        response = views.tenant_claim(_request(f"/claim?invitation={provisioned.token}", host))

    assert response.status_code == 303
    assert bootstrap_cookie_name() not in response.cookies


def test_the_email_challenge_link_verifies_and_redirects_clean(django_tx: None) -> None:
    from web import views

    provisioned = _provision()
    host = _host(provisioned.school)
    capture = _Capture()
    opened = bootstrap.open_bootstrap(
        host=host,
        invitation_token=provisioned.token,
        now=NOW,
        limiter=InMemoryRateLimiter(),
        keys=KEYS,
    )
    state = bootstrap.request_email_verification(
        host=host,
        bootstrap_token=opened.token,
        now=NOW,
        limiter=InMemoryRateLimiter(),
        keys=KEYS,
        provider=capture,
    )
    assert state is DeliveryState.SUBMITTED
    challenge = capture.last_challenge()

    with override_settings(ALLOWED_HOSTS=["testserver", host]):
        response = views.tenant_claim_verify_email(
            _request(f"/claim/verify-email?bootstrap={opened.token}&challenge={challenge}", host)
        )

    assert response.status_code == 303
    assert response["Location"] == "/claim"
    assert response["Referrer-Policy"] == "no-referrer"
    assert bootstrap_cookie_name() in response.cookies
    assert TENANT_COOKIE not in response.cookies
    assert challenge not in response["Location"]

    rotated = response.cookies[bootstrap_cookie_name()].value
    status = bootstrap.describe_bootstrap(host=host, bootstrap_token=rotated, now=NOW)
    assert status.email_verified is True
    assert status.authenticated is False


def test_a_replayed_email_challenge_sets_no_cookie(django_tx: None) -> None:
    from web import views

    provisioned = _provision()
    host = _host(provisioned.school)
    capture = _Capture()
    opened = bootstrap.open_bootstrap(
        host=host,
        invitation_token=provisioned.token,
        now=NOW,
        limiter=InMemoryRateLimiter(),
        keys=KEYS,
    )
    bootstrap.request_email_verification(
        host=host,
        bootstrap_token=opened.token,
        now=NOW,
        limiter=InMemoryRateLimiter(),
        keys=KEYS,
        provider=capture,
    )
    challenge = capture.last_challenge()

    path = f"/claim/verify-email?bootstrap={opened.token}&challenge={challenge}"
    with override_settings(ALLOWED_HOSTS=["testserver", host]):
        first = views.tenant_claim_verify_email(_request(path, host))
        second = views.tenant_claim_verify_email(_request(path, host))

    assert bootstrap_cookie_name() in first.cookies
    assert bootstrap_cookie_name() not in second.cookies
    assert second.status_code == 303


def test_the_claim_page_renders_the_journey_frame(django_tx: None) -> None:
    from web import views

    provisioned = _provision()
    host = _host(provisioned.school)
    with override_settings(ALLOWED_HOSTS=["testserver", host]):
        response = views.tenant_claim(_request("/claim", host))

    body = response.content.decode()
    assert response.status_code == 200
    assert response["Referrer-Policy"] == "no-referrer"
    assert "data-claim" in body
    assert 'data-claim-active="false"' in body
    assert "/api/v1/owner-bootstrap/status" in body
    assert "/api/v1/owner-bootstrap/accept" in body
    # The frame names endpoints and branding; it carries no secret.
    assert "invitation=" not in body
    assert "challenge=" not in body
    assert settings.AUTH_OWNER_BOOTSTRAP_COOKIE not in body


def test_the_claim_page_marks_an_active_bootstrap_without_revealing_the_secret(
    django_tx: None,
) -> None:
    from web import views

    provisioned = _provision()
    opened = _open_via_view(provisioned)
    token = opened.cookies[bootstrap_cookie_name()].value
    host = _host(provisioned.school)

    request = _request("/claim", host)
    request.COOKIES[bootstrap_cookie_name()] = token
    with override_settings(ALLOWED_HOSTS=["testserver", host]):
        response = views.tenant_claim(request)

    body = response.content.decode()
    assert 'data-claim-active="true"' in body
    assert token not in body


def test_the_claim_routes_are_wired_through_the_url_configuration(django_tx: None) -> None:
    """The emailed links must resolve to these views, not 404 (the audit finding this closes)."""
    provisioned = _provision()
    host = _host(provisioned.school)
    client = Client()

    with override_settings(ALLOWED_HOSTS=["testserver", host]):
        page = client.get("/claim", SERVER_NAME=host)
        consumed = client.get(f"/claim?invitation={provisioned.token}", SERVER_NAME=host)
        missing = client.get("/claim/verify-email", SERVER_NAME=host)

    assert page.status_code == 200
    assert page["Referrer-Policy"] == "no-referrer"
    assert consumed.status_code == 303
    assert consumed["Location"] == "/claim"
    assert bootstrap_cookie_name() in consumed.cookies
    assert missing.status_code == 303
    assert missing["Location"] == "/claim"
    assert bootstrap_cookie_name() not in missing.cookies
