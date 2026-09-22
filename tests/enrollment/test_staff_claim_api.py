"""HTTP-layer coverage for the recipient-facing staff-invitation claim journey (PD-064).

These tests drive the real request path end to end - the claim's own cookie, the separate email-control
challenge read from the delivered message, the authentication step, the MFA policy and the one atomic
acceptance - because the properties that matter here are reachability and sequencing, not the domain
rules alone. They pin the founder's requirements: the invitation is emailed with an honest delivery
state, the recipient proves the invited email independently, a new credential or an existing account is
bound, authority exists only after acceptance, and every premature step fails closed.
"""

from __future__ import annotations

import json
import re
from typing import Any
from uuid import UUID, uuid4

import pytest
from django.core import mail
from django.test import Client, override_settings

from domains.enrollment.models import StaffClaimSession, StaffInvitation, StaffProfile
from domains.organization.roles import OWNER_ROLE_TEMPLATE_ID
from platform_core.authorization.models import RoleAssignment
from platform_core.identity import authentication as auth
from platform_core.identity.models import SchoolMembership, User
from platform_core.identity.rate_limits import InMemoryRateLimiter
from platform_core.tenancy.models import School
from tests.organization.support import bind, tenant_scope
from tests.support import enroll_user_totp, seed_member

PASSWORD = "corr" + "ect-horse-battery"
SLUG = "staff-claim"
HOST = "staff-claim.testserver"
TEACHER_TEMPLATE_ID = UUID("b0b1a5e2-0000-4000-8000-000000000004")
CLAIM_COOKIE = "zayclass_staff_claim"
SESSION_COOKIE = "zayclass_session"

CLAIM = "/api/v1/enrollment/staff/invitations/claim"
ISSUE = "/api/v1/enrollment/staff/invitations"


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
    monkeypatch.setattr(
        "api.v1.endpoints.staff_claim.default_rate_limiter", lambda: InMemoryRateLimiter()
    )
    monkeypatch.setattr("web.views.default_rate_limiter", lambda: InMemoryRateLimiter())


def _school() -> School:
    return School.objects.create(name="Staff Claim School", slug=SLUG, status=School.Status.ACTIVE)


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


def _post(client: Client, path: str, body: dict[str, Any] | None = None) -> Any:
    return client.post(
        path,
        data=json.dumps(body or {}),
        content_type="application/json",
        SERVER_NAME=HOST,
    )


def _get(client: Client, path: str) -> Any:
    return client.get(path, SERVER_NAME=HOST)


def _body(response: Any) -> dict[str, Any]:
    data = response.json()
    assert isinstance(data, dict)
    return data


def _ready_owner() -> tuple[Client, School]:
    school = _school()
    user, secret = _owner(school)
    client = Client()
    logged = _post(
        client,
        "/api/v1/auth/login",
        {
            "email": user.email,
            "password": PASSWORD,
            "totp": auth.totp_code(secret, timestamp=auth.utcnow().timestamp()),
        },
    )
    assert logged.status_code == 200, logged.content
    stepped = _post(
        client,
        "/api/v1/auth/step-up",
        {"code": auth.totp_code(secret, timestamp=auth.utcnow().timestamp() + 30)},
    )
    assert stepped.status_code == 200, stepped.content
    return client, school


def _issue(client: Client, email: str, *, roles: list[UUID] | None = None) -> dict[str, Any]:
    response = _post(
        client,
        ISSUE,
        {
            "recipient_email": email,
            "first_name": "New",
            "last_name": "Teacher",
            "reason": "Initial appointment",
            "job_title": "Class teacher",
            "category": "academic",
            "employee_number": "",
            "personal_phone": "",
            "role_ids": [str(role) for role in (roles or [])],
        },
    )
    assert response.status_code == 200, response.content
    return _body(response)


def _open(client: Client, token: str) -> Any:
    response = _post(client, f"{CLAIM}/open", {"invitation_token": token})
    assert response.status_code == 200, response.content
    return response


def _claim_cookie(client: Client) -> str:
    cookie = client.cookies[CLAIM_COOKIE]
    value = cookie.value
    assert isinstance(value, str)
    return value


def _challenge_from_last_email() -> str:
    body = mail.outbox[-1].body
    match = re.search(r"[?&]challenge=([A-Za-z0-9_\-]+)", body)
    assert match is not None, body
    return match.group(1)


def _verify_email(client: Client) -> None:
    response = _post(client, f"{CLAIM}/email-challenge")
    assert response.status_code == 200, response.content
    challenge = _challenge_from_last_email()
    verified = _post(
        client, f"{CLAIM}/verify-email", {"claim": _claim_cookie(client), "challenge": challenge}
    )
    assert verified.status_code == 200, verified.content
    assert _body(verified)["status"] == "verified"


def _establish_new(client: Client) -> str:
    response = _post(client, f"{CLAIM}/account", {"password": PASSWORD})
    assert response.status_code == 200, response.content
    secret = _body(response)["secret"]
    assert isinstance(secret, str) and secret != ""
    return secret


def _activate(client: Client, secret: str) -> None:
    response = _post(
        client,
        f"{CLAIM}/account/mfa",
        {"code": auth.totp_code(secret, timestamp=auth.utcnow().timestamp())},
    )
    assert response.status_code == 200, response.content


def test_invitation_issuance_emails_the_recipient_with_an_honest_state(django_tx: None) -> None:
    """Issuing an invitation submits a security email and reports the honest state, not a delivery."""
    client, _ = _ready_owner()
    mail.outbox = []

    issued = _issue(client, "emailed@example.com", roles=[TEACHER_TEMPLATE_ID])

    assert issued["delivery_state"] == "submitted"
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == ["emailed@example.com"]
    assert issued["token"] in mail.outbox[0].body
    assert issued["claim_url"].endswith("invitation=" + issued["token"])
    assert "/claim/staff" in issued["claim_url"]


def test_invitation_issuance_reports_a_failed_email_honestly(
    django_tx: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A provider failure is an honest FAILED, never a false SUBMITTED, and the invitation still exists."""
    from platform_core.identity import security_email

    class _FailingProvider:
        def send(self, message: security_email.SecurityMessage) -> security_email.DeliveryState:
            return security_email.DeliveryState.FAILED

    monkeypatch.setattr(security_email, "default_security_email_provider", _FailingProvider)
    client, _ = _ready_owner()
    issued = _issue(client, "unreachable@example.com", roles=[TEACHER_TEMPLATE_ID])

    assert issued["delivery_state"] == "failed"
    assert issued["token"] != ""
    assert issued["claim_url"] != ""


def test_new_user_claim_journey_establishes_staff_authority_only_at_acceptance(
    django_tx: None,
) -> None:
    """The whole journey: open, prove email, create credentials, MFA, then the atomic acceptance."""
    owner, school = _ready_owner()
    issued = _issue(owner, "claim-new@example.com", roles=[TEACHER_TEMPLATE_ID])

    member = Client()
    _open(member, issued["token"])
    assert CLAIM_COOKIE in member.cookies
    assert SESSION_COOKIE not in member.cookies

    opened = _body(_get(member, f"{CLAIM}/status"))
    assert opened["email_verified"] is False
    assert opened["authenticated"] is False
    assert opened["responsibilities"] == ["Teacher"]

    _verify_email(member)
    secret = _establish_new(member)
    _activate(member, secret)

    accepted = _post(member, f"{CLAIM}/accept")
    assert accepted.status_code == 200, accepted.content
    assert _body(accepted)["status"] == "accepted"

    with tenant_scope(school.id):
        user = User.objects.get(email="claim-new@example.com")
        membership = SchoolMembership.objects.get(user=user, school_id=school.id)
        assert membership.status == SchoolMembership.Status.ACTIVE
        assert membership.person_type == SchoolMembership.PersonType.STAFF
        assert StaffProfile.objects.filter(school_id=school.id, user=user).exists()
        assert RoleAssignment.objects.filter(
            membership=membership, role_id=TEACHER_TEMPLATE_ID
        ).exists()
        invitation = StaffInvitation.objects.get(id=UUID(issued["invitation_id"]))
        assert invitation.status == StaffInvitation.Status.ACCEPTED
        assert StaffClaimSession.objects.get(invitation=invitation).consumed_at is not None


def test_acceptance_is_refused_before_the_email_is_proven(django_tx: None) -> None:
    """Possession of the invitation secret alone establishes nothing; acceptance needs email control."""
    owner, _ = _ready_owner()
    issued = _issue(owner, "no-email@example.com")
    member = Client()
    _open(member, issued["token"])

    response = _post(member, f"{CLAIM}/accept")

    assert response.status_code == 404
    assert _body(response)["error"]["code"] == "not_found"


def test_new_account_is_refused_before_the_email_is_proven(django_tx: None) -> None:
    """Account creation is behind the email challenge; the invitation secret cannot create an account."""
    owner, _ = _ready_owner()
    issued = _issue(owner, "no-account@example.com")
    member = Client()
    _open(member, issued["token"])

    response = _post(member, f"{CLAIM}/account", {"password": PASSWORD})

    assert response.status_code == 404


def test_acceptance_is_refused_without_a_fresh_second_factor(django_tx: None) -> None:
    """An authenticated claim without satisfied MFA/step-up still refuses acceptance."""
    owner, _ = _ready_owner()
    issued = _issue(owner, "no-mfa@example.com")
    member = Client()
    _open(member, issued["token"])
    _verify_email(member)
    _establish_new(member)

    response = _post(member, f"{CLAIM}/accept")

    assert response.status_code == 404


def test_an_existing_account_is_bound_after_authentication(django_tx: None) -> None:
    """A pre-existing user with the invited email authenticates, satisfies MFA, and is bound."""
    owner, school = _ready_owner()
    issued = _issue(owner, "existing@example.com", roles=[TEACHER_TEMPLATE_ID])

    existing = User.objects.create(
        email="existing@example.com", password_hash=auth.hash_password(PASSWORD)
    )
    existing_secret = enroll_user_totp(existing)

    member = Client()
    _open(member, issued["token"])
    _verify_email(member)
    authenticated = _post(
        member, f"{CLAIM}/authenticate", {"email": "existing@example.com", "password": PASSWORD}
    )
    assert authenticated.status_code == 200, authenticated.content
    mfa = _post(
        member,
        f"{CLAIM}/mfa",
        {"code": auth.totp_code(existing_secret, timestamp=auth.utcnow().timestamp())},
    )
    assert mfa.status_code == 200, mfa.content
    accepted = _post(member, f"{CLAIM}/accept")
    assert accepted.status_code == 200, accepted.content

    with tenant_scope(school.id):
        membership = SchoolMembership.objects.get(user=existing, school_id=school.id)
        assert RoleAssignment.objects.filter(
            membership=membership, role_id=TEACHER_TEMPLATE_ID
        ).exists()


def test_an_unknown_invitation_code_is_refused_generically(django_tx: None) -> None:
    """Opening with a bogus code is the same non-disclosing failure as any other."""
    response = _post(Client(), f"{CLAIM}/open", {"invitation_token": "not-a-real-code"})

    assert response.status_code == 404
    assert _body(response)["error"]["code"] == "not_found"


def test_the_claim_cookie_is_distinct_from_the_tenant_session(django_tx: None) -> None:
    """The claim travels on its own cookie and never mints a tenant session."""
    owner, _ = _ready_owner()
    issued = _issue(owner, "cookie@example.com")
    member = Client()

    response = _open(member, issued["token"])

    assert CLAIM_COOKIE in response.cookies
    assert SESSION_COOKIE not in response.cookies


def test_the_web_invitation_link_exchanges_for_the_claim_cookie_only(django_tx: None) -> None:
    """The emailed link opens the claim server-side, redirects to a clean URL and leaks no secret."""
    owner, _ = _ready_owner()
    issued = _issue(owner, "web-link@example.com")
    member = Client()

    response = member.get(f"/claim/staff?invitation={issued['token']}", SERVER_NAME=HOST)

    assert response.status_code == 303
    assert response["Location"] == "/claim/staff"
    assert response["Referrer-Policy"] == "no-referrer"
    assert CLAIM_COOKIE in response.cookies
    assert SESSION_COOKIE not in response.cookies
    assert issued["token"] not in response["Location"]
    assert issued["token"] not in response.content.decode()


def test_the_web_frame_offers_manual_code_entry_without_a_claim(django_tx: None) -> None:
    """A recipient who has only the code, not a working link, gets the manual entry form."""
    response = Client().get("/claim/staff", SERVER_NAME=HOST)

    assert response.status_code == 200
    html = response.content.decode()
    assert "data-claim-open-form" in html
    assert "invitation code" in html.lower()


def test_the_web_email_link_advances_email_control_and_redirects(django_tx: None) -> None:
    """The emailed confirmation link consumes the challenge in the web view and enters the clean frame."""
    owner, _ = _ready_owner()
    issued = _issue(owner, "web-verify@example.com")
    member = Client()
    _open(member, issued["token"])
    response = _post(member, f"{CLAIM}/email-challenge")
    assert response.status_code == 200
    challenge = _challenge_from_last_email()
    claim_token = _claim_cookie(member)

    verified = member.get(
        f"/claim/staff/verify-email?claim={claim_token}&challenge={challenge}", SERVER_NAME=HOST
    )

    assert verified.status_code == 303
    assert verified["Location"] == "/claim/staff"
    assert CLAIM_COOKIE in verified.cookies
    assert challenge not in verified["Location"]
