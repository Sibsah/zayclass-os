"""The supported founder journey, one continuous climb through the real HTTP boundary.

The repository-owned, sanitized descendant of the disposable founder walkthrough. It keeps the
walkthrough's composition guarantee -- operator bootstrap, platform sign-in and step-up, provisioning,
owner invitation and bootstrap, onboarding, academics, people and placement -- while dropping every
disposable artifact. There is no credential, TOTP seed, recovery code, session cookie, invitation or
challenge token, host, schema, preview domain or customer datum in this file. Passwords and TOTP seeds
are generated at run time, identities are fictitious, and the one-time tokens are read only from the
captured locmem mail backend.

What this adds over the register-bearing suites is the *composition*: the existing tests prove each
clause against a service or a single endpoint, and this proves the clauses join up as one supported
journey on the real host resolution, session and row-level-security path. The ceremony's own
assertions live in ``tests/security/test_first_platform_principal_bootstrap.py`` (SEC-068) and are
exercised here as the entry point rather than repeated.
"""

from __future__ import annotations

from datetime import date, timedelta
from uuid import uuid4

import pytest
from django.core import mail
from django.test import Client, override_settings

from platform_core.identity import platform_bootstrap
from platform_core.identity.authentication import utcnow
from platform_core.identity.rate_limits import InMemoryRateLimiter
from tests.integration.support import (
    first_id,
    first_match,
    get,
    last_mail_body,
    make_password,
    post,
    totp_sequence,
)


@pytest.fixture(autouse=True)
def _isolated_limiters(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give the journey its own rate-limit budget, so a prior test cannot spend it.

    The limiters are keyed by identity and source address, and the walkthrough's scripted calls would
    otherwise share the process-wide counters with unrelated tests.
    """
    fresh = InMemoryRateLimiter()
    for module in (
        "api.v1.endpoints.auth",
        "api.v1.endpoints.owner_bootstrap",
        "api.platform.endpoints.auth",
    ):
        monkeypatch.setattr(f"{module}.default_rate_limiter", lambda: fresh)


def test_supported_founder_journey(django_tx: None) -> None:
    # The locmem backend creates ``mail.outbox`` lazily; reset it so this journey owns its inbox.
    mail.outbox = []

    slug = f"journey-{uuid4().hex[:10]}"
    host = f"{slug}.example.com"
    operator_email = f"operator-{uuid4().hex[:8]}@example.com"
    owner_email = f"owner-{uuid4().hex[:8]}@example.com"
    operator_password = make_password()
    owner_password = make_password()

    with override_settings(ALLOWED_HOSTS=[host, "testserver"]):
        # --- operator ceremony: establishment is SEC-068's subject, used here as the entry point ---
        material = platform_bootstrap.generate_enrollment_material(
            issuer="ZayClass Test", account=operator_email
        )
        codes = totp_sequence(material.secret, 3)
        platform_bootstrap.establish_initial_platform_owner(
            email=operator_email,
            password=operator_password,
            secret=material.secret,
            totp=codes[0],
            now=utcnow(),
        )

        # --- platform sign-in and MFA, then the control-plane-only context ---
        operator = Client()
        response = post(
            operator,
            "/platform-api/v1/auth/login",
            {"email": operator_email, "password": operator_password, "totp": codes[1]},
        )
        assert response.status_code == 200, response.content
        context = get(operator, "/platform-api/v1/auth/me").json()
        assert context["plane"] == "platform"
        assert "school" not in context
        assert "membership" not in context and "memberships" not in context

        response = post(operator, "/platform-api/v1/auth/step-up", {"code": codes[2]})
        assert response.status_code == 200, response.content

        # --- provisioning the first school, with the invitation delivered by email ---
        response = post(
            operator,
            "/platform-api/v1/organization/schools",
            {
                "name": "Journey Academy",
                "slug": slug,
                "recipient_email": owner_email,
                "reason": "supported-path regression journey",
                "timezone": "Africa/Lagos",
                "default_currency": "NGN",
            },
        )
        assert response.status_code == 200, response.content
        assert response.json()["school_slug"] == slug

        invitation = first_match(r"invitation=([^\s&\"']+)", last_mail_body())
        assert invitation, "the invitation message carried no token"

        # --- owner bootstrap: invitation, email control, account, factor, acceptance ---
        owner = Client()
        response = post(
            owner,
            "/api/v1/owner-bootstrap/open",
            {"invitation_token": invitation},
            server_name=host,
        )
        assert response.status_code == 200, response.content

        response = post(owner, "/api/v1/owner-bootstrap/email-challenge", server_name=host)
        assert response.status_code == 200, response.content
        challenge_body = last_mail_body()
        bootstrap_token = first_match(r"bootstrap=([^\s&\"']+)", challenge_body)
        challenge = first_match(r"challenge=([^\s&\"']+)", challenge_body)
        assert bootstrap_token and challenge, "the verification message carried no token"

        response = post(
            owner,
            "/api/v1/owner-bootstrap/verify-email",
            {"bootstrap": bootstrap_token, "challenge": challenge},
            server_name=host,
        )
        assert response.status_code == 200, response.content

        response = post(
            owner,
            "/api/v1/owner-bootstrap/account",
            {"password": owner_password},
            server_name=host,
        )
        assert response.status_code == 200, response.content
        owner_secret = response.json()["secret"]
        owner_codes = totp_sequence(owner_secret, 3)

        response = post(
            owner,
            "/api/v1/owner-bootstrap/account/mfa",
            {"code": owner_codes[0]},
            server_name=host,
        )
        assert response.status_code == 200, response.content
        response = post(owner, "/api/v1/owner-bootstrap/accept", server_name=host)
        assert response.status_code == 200, response.content

        # Platform standing alone grants no tenant authority, even at the school's own host.
        assert get(operator, "/api/v1/auth/me", server_name=host).status_code != 200

        # --- ordinary tenant authentication as the accepted owner ---
        tenant = Client()
        response = post(
            tenant,
            "/api/v1/auth/login",
            {"email": owner_email, "password": owner_password, "totp": owner_codes[1]},
            server_name=host,
        )
        assert response.status_code == 200, response.content
        owner_user_id = response.json()["user_id"]

        context = get(tenant, "/api/v1/auth/me", server_name=host).json()
        assert context["plane"] == "tenant"
        assert context["school"]["slug"] == slug
        assert "organization.complete_onboarding" in context["permissions"]

        # --- onboarding completes the supported path to an active school ---
        response = post(tenant, "/api/v1/auth/step-up", {"code": owner_codes[2]}, server_name=host)
        assert response.status_code == 200, response.content
        response = post(tenant, "/api/v1/organization/onboarding/complete", server_name=host)
        assert response.status_code == 200, response.content
        assert response.json()["status"] == "active"

        # --- academics: the school defines its own structure ---
        assert get(tenant, "/api/v1/academics/overview", server_name=host).status_code == 200
        today = date.today()
        response = post(
            tenant,
            "/api/v1/academics/sessions",
            {
                "name": "2026/2027",
                "starts_on": str(today),
                "ends_on": str(today + timedelta(days=300)),
                "is_current": True,
            },
            server_name=host,
        )
        assert response.status_code == 200, response.content
        session_id = first_id(response.json(), "id", "session_id")

        response = post(
            tenant,
            "/api/v1/academics/classes",
            {"name": "Primary 1", "order_index": 1},
            server_name=host,
        )
        assert response.status_code == 200, response.content
        class_id = first_id(response.json(), "id", "class_id")

        response = post(
            tenant,
            f"/api/v1/academics/classes/{class_id}/arms",
            {"name": "A"},
            server_name=host,
        )
        assert response.status_code == 200, response.content
        arm_id = first_id(response.json(), "id", "arm_id")

        response = post(
            tenant,
            "/api/v1/academics/terms",
            {
                "session_id": session_id,
                "name": "First Term",
                "order_index": 1,
                "starts_on": str(today),
                "ends_on": str(today + timedelta(days=90)),
            },
            server_name=host,
        )
        assert response.status_code == 200, response.content

        response = post(
            tenant,
            "/api/v1/academics/subjects",
            {"name": "Mathematics", "code": "MTH"},
            server_name=host,
        )
        assert response.status_code == 200, response.content
        subject_id = first_id(response.json(), "id", "subject_id")

        response = post(
            tenant,
            "/api/v1/academics/offerings",
            {
                "subject_id": subject_id,
                "class_id": class_id,
                "arm_id": arm_id,
                "session_id": session_id,
            },
            server_name=host,
        )
        assert response.status_code == 200, response.content

        # --- people: a student, a guardian, the relationship and a staff record ---
        response = post(
            tenant,
            "/api/v1/enrollment/students",
            {
                "admission_number": f"JA-{uuid4().hex[:8]}",
                "first_name": "Ada",
                "last_name": "Okafor",
                "middle_name": "Chidi",
                "date_of_birth": "2016-04-12",
                "gender": "female",
                "admission_date": str(today),
            },
            server_name=host,
        )
        assert response.status_code == 200, response.content
        student_id = first_id(response.json(), "id", "student_id")

        response = post(
            tenant,
            "/api/v1/enrollment/guardians",
            {"full_name": "Ngozi Okafor", "reason": "Mother of Ada Okafor"},
            server_name=host,
        )
        assert response.status_code == 200, response.content
        guardian_id = first_id(response.json(), "id", "guardian_id")

        response = post(
            tenant,
            "/api/v1/enrollment/guardian-relationships",
            {
                "student_id": student_id,
                "guardian_id": guardian_id,
                "relationship": "mother",
                "reason": "Primary caregiver",
                "is_primary_contact": True,
                "is_emergency_contact": True,
            },
            server_name=host,
        )
        assert response.status_code == 200, response.content

        response = post(
            tenant,
            "/api/v1/enrollment/staff",
            {"user_id": owner_user_id, "first_name": "Invited", "last_name": "Owner"},
            server_name=host,
        )
        assert response.status_code == 200, response.content

        # --- placement happens through an enrollment, never a current-class shortcut ---
        response = post(
            tenant,
            "/api/v1/enrollment/enrollments",
            {
                "student_id": student_id,
                "session_id": session_id,
                "class_id": class_id,
                "arm_id": arm_id,
                "enrolled_on": str(today),
            },
            server_name=host,
        )
        assert response.status_code == 200, response.content

        response = get(tenant, "/api/v1/enrollment/enrollments", server_name=host)
        assert response.status_code == 200, response.content
        assert response.json()["enrollments"], "the listing was empty after a successful placement"

        # --- the owner dashboard composes the bound-tenant reads into one summary ---
        response = get(tenant, "/api/v1/organization/dashboard", server_name=host)
        assert response.status_code == 200, response.content
        dashboard = response.json()
        assert dashboard["school"]["slug"] == slug
        assert dashboard["current_session"]["name"] == "2026/2027"
        assert dashboard["current_term"]["name"] == "First Term"
        metrics = {item["key"]: item["value"] for item in dashboard["metrics"]}
        assert metrics == {
            "students": 1,
            "staff": 1,
            "guardians": 1,
            "classes": 1,
            "subjects": 1,
            # The bound tenant's single student has no attendance record, so the day the dashboard
            # reads is wholly unmarked: UNMARKED is the absence of a row, never a recorded ABSENT.
            "attendance_present": 0,
            "attendance_late": 0,
            "attendance_excused": 0,
            "attendance_absent": 0,
            "attendance_unmarked": 1,
        }
        # Every setup goal this journey completed is configured, so nothing is flagged for attention.
        assert dashboard["attention"] == []
