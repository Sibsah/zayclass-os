"""Adversarial MFA lifecycle and step-up coverage through the real HTTP boundary.

The kernel tests in ``test_authentication_mfa.py`` prove the cryptographic properties; these drive the
endpoints so the workflow around them is shown to hold: a generated secret grants nothing, recovery
codes are one-time and a new generation invalidates the old, step-up is a distinct and fresh proof, a
stolen session cannot remove MFA, and a factor bound to one plane cannot satisfy the other.

The per-factor monotonic replay counter (``last_totp_counter``) is real here: a code accepted once is
refused again even inside the drift window, so a test that needs a second proof asks for the next
window. Where a single test needs two independent live sessions it enrols a second factor, mirroring
how a real account may hold more than one authenticator.

Register rows: SEC-017, SEC-019, SEC-020, SEC-021, SEC-060, SEC-062, SEC-063, SEC-064; PRM-001,
PRM-056, PRM-057, PRM-059, PRM-072; ADR-0016.
"""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

import pytest
from django.test import Client, override_settings

from platform_core.identity import authentication as auth
from platform_core.identity.models import (
    MfaFactor,
    PlatformMfaFactor,
    PlatformPrincipal,
    Session,
    User,
)
from platform_core.identity.rate_limits import InMemoryRateLimiter
from platform_core.tenancy.models import School
from tests.support import enroll_platform_totp, enroll_user_totp, seed_member

_GOOD = "corr" + "ect-horse-battery"
_ALLOWED = ["testserver"]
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


def _code(secret: str, *, window: int = 0) -> str:
    """A TOTP code for the current window plus ``window`` steps, so consecutive calls never replay."""
    timestamp = auth.utcnow().timestamp() + window * 30
    return auth.totp_code(secret, timestamp=timestamp)


def _wrong_code(secret: str) -> str:
    candidate = "000000"
    return candidate if candidate != _code(secret) else "111111"


def _school_and_user() -> tuple[User, School]:
    school = School.objects.create(name="School", slug="testserver", status=School.Status.ACTIVE)
    user = User.objects.create(email="staff@example.com", password_hash=auth.hash_password(_GOOD))
    seed_member(user, school)
    return user, school


def _login(client: Client, *, totp: str = "", recovery_code: str = "") -> Any:
    body: dict[str, Any] = {"email": "staff@example.com", "password": _GOOD}
    if totp:
        body["totp"] = totp
    if recovery_code:
        body["recovery_code"] = recovery_code
    return client.post(
        "/api/v1/auth/login",
        data=json.dumps(body),
        content_type="application/json",
        SERVER_NAME="testserver",
    )


def _platform_login(client: Client, *, totp: str = "") -> Any:
    body: dict[str, Any] = {"email": "ops@example.com", "password": _GOOD}
    if totp:
        body["totp"] = totp
    return client.post(
        "/platform-api/v1/auth/login",
        data=json.dumps(body),
        content_type="application/json",
    )


def _me(client: Client) -> dict[str, Any]:
    return client.get("/api/v1/auth/me", SERVER_NAME="testserver").json()


def _enroll(client: Client, *, password: str = _GOOD) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/mfa/enroll",
        data=json.dumps({"password": password}),
        content_type="application/json",
        SERVER_NAME="testserver",
    )
    assert response.status_code == 200
    return response.json()


def _verify(client: Client, *, code: str) -> Any:
    return client.post(
        "/api/v1/auth/mfa/enroll/verify",
        data=json.dumps({"code": code}),
        content_type="application/json",
        SERVER_NAME="testserver",
    )


def _step_up(client: Client, *, code: str) -> Any:
    return client.post(
        "/api/v1/auth/step-up",
        data=json.dumps({"code": code}),
        content_type="application/json",
        SERVER_NAME="testserver",
    )


def _enrolled_client(secret: str, *, window: int = 0) -> Client:
    client = Client()
    assert _login(client, totp=_code(secret, window=window)).status_code == 200
    return client


# --------------------------------------------------------------------------------------------------
# Enrollment: a generated secret is not an active factor
# --------------------------------------------------------------------------------------------------


def test_enrollment_does_not_activate_until_a_code_is_verified(django_tx: None) -> None:
    """SEC-063/SEC-064: an unverified secret cannot log in and does not flip MFA satisfaction."""
    user, _ = _school_and_user()
    client = Client()
    assert _login(client).status_code == 200

    material = _enroll(client)
    assert material["secret"]
    assert material["otpauth_uri"].startswith("otpauth://totp/")

    # The pending row is stored unconfirmed and the plaintext secret is never persisted verbatim.
    pending = MfaFactor.objects.get(user=user, confirmed=False)
    assert pending.secret_encrypted
    assert material["secret"] not in pending.secret_encrypted
    assert _me(client)["session"]["mfa_satisfied"] is False

    # A wrong code leaves it inactive; a fresh client still signs in with the password alone.
    assert _verify(client, code=_wrong_code(material["secret"])).status_code == 403
    assert MfaFactor.objects.filter(user=user, confirmed=True).count() == 0
    assert _login(Client()).status_code == 200

    assert _verify(client, code=_code(material["secret"])).status_code == 200
    assert MfaFactor.objects.filter(user=user, confirmed=True).count() == 1


def test_activation_makes_the_code_required_at_the_next_login(django_tx: None) -> None:
    """SEC-062: after verification the factor is enforced, and only the next current code is accepted."""
    user, _ = _school_and_user()
    client = Client()
    _login(client)
    material = _enroll(client)
    assert _verify(client, code=_code(material["secret"])).status_code == 200

    assert _login(Client()).status_code == 401
    assert _login(Client(), totp=_code(material["secret"], window=1)).status_code == 200
    assert user.id is not None


def test_reinitiating_enrollment_supersedes_the_previous_secret(django_tx: None) -> None:
    """SEC-064: only the latest provisioning material is live; the earlier secret cannot activate."""
    user, _ = _school_and_user()
    client = Client()
    _login(client)
    first = _enroll(client)
    second = _enroll(client)

    assert first["secret"] != second["secret"]
    assert MfaFactor.objects.filter(user=user, confirmed=False).count() == 1
    assert _verify(client, code=_code(first["secret"])).status_code == 403
    assert _verify(client, code=_code(second["secret"])).status_code == 200


def test_the_provisioning_secret_never_appears_in_a_later_response(django_tx: None) -> None:
    """SEC-019/SEC-064: the secret is returned once and not echoed by the context or session listing."""
    _school_and_user()
    client = Client()
    _login(client)
    secret = _enroll(client)["secret"]

    context = client.get("/api/v1/auth/me", SERVER_NAME="testserver").content.decode()
    sessions = client.get("/api/v1/auth/sessions", SERVER_NAME="testserver").content.decode()

    assert secret not in context
    assert secret not in sessions


# --------------------------------------------------------------------------------------------------
# Recovery codes: one-time use and full-set invalidation
# --------------------------------------------------------------------------------------------------


def test_issuing_recovery_codes_requires_fresh_step_up(django_tx: None) -> None:
    """SEC-017/PRM-057: issuing a recovery sheet requires fresh step-up, not just a valid session."""
    user, _ = _school_and_user()
    secret = enroll_user_totp(user)
    client = _enrolled_client(secret)

    assert (
        client.post("/api/v1/auth/mfa/recovery-codes", SERVER_NAME="testserver").status_code == 403
    )
    assert _step_up(client, code=_code(secret, window=1)).status_code == 200
    issued = client.post("/api/v1/auth/mfa/recovery-codes", SERVER_NAME="testserver")
    assert issued.status_code == 200
    assert len(issued.json()["codes"]) == 10


def test_a_recovery_code_is_single_use_at_login(django_tx: None) -> None:
    """SEC-017: a recovery code signs in once, then is refused on reuse."""
    user, _ = _school_and_user()
    secret = enroll_user_totp(user)
    client = _enrolled_client(secret)
    assert _step_up(client, code=_code(secret, window=1)).status_code == 200
    codes = client.post("/api/v1/auth/mfa/recovery-codes", SERVER_NAME="testserver").json()["codes"]

    assert _login(Client(), recovery_code=codes[0]).status_code == 200
    assert _login(Client(), recovery_code=codes[0]).status_code == 401


def test_regenerating_recovery_codes_invalidates_the_previous_generation(django_tx: None) -> None:
    """SEC-017: the old sheet stops working the moment a new one is issued."""
    user, _ = _school_and_user()
    secret = enroll_user_totp(user)
    client = _enrolled_client(secret)
    assert _step_up(client, code=_code(secret, window=1)).status_code == 200
    old_codes = client.post("/api/v1/auth/mfa/recovery-codes", SERVER_NAME="testserver").json()[
        "codes"
    ]
    new_codes = client.post("/api/v1/auth/mfa/recovery-codes", SERVER_NAME="testserver").json()[
        "codes"
    ]

    assert set(old_codes).isdisjoint(new_codes)
    assert _login(Client(), recovery_code=old_codes[0]).status_code == 401
    assert _login(Client(), recovery_code=new_codes[0]).status_code == 200


# --------------------------------------------------------------------------------------------------
# Step-up: distinct from login, fresh, revocable, factor-bound, permission-neutral
# --------------------------------------------------------------------------------------------------


def test_ordinary_login_is_not_step_up(django_tx: None) -> None:
    """SEC-021/PRM-057: clearing MFA at login records satisfaction but not step-up."""
    user, _ = _school_and_user()
    secret = enroll_user_totp(user)
    client = _enrolled_client(secret)

    session = _me(client)["session"]
    assert session["mfa_satisfied"] is True
    assert session["step_up_at"] is None


def test_a_fresh_factor_satisfies_step_up_without_widening_permissions(django_tx: None) -> None:
    """SEC-021: step-up succeeds and leaves the effective permission set unchanged."""
    user, _ = _school_and_user()
    secret = enroll_user_totp(user)
    client = _enrolled_client(secret)
    before = _me(client)

    assert _step_up(client, code=_code(secret, window=1)).status_code == 200
    after = _me(client)

    assert after["session"]["step_up_at"] is not None
    assert after["permissions"] == before["permissions"]


def test_a_wrong_code_does_not_satisfy_step_up(django_tx: None) -> None:
    """SEC-021: a wrong factor is refused with the uniform step-up-required signal."""
    user, _ = _school_and_user()
    secret = enroll_user_totp(user)
    client = _enrolled_client(secret)

    assert _step_up(client, code=_wrong_code(secret)).status_code == 403
    assert _me(client)["session"]["step_up_at"] is None
    assert _step_up(client, code=_code(secret, window=1)).status_code == 200


def test_a_stale_step_up_is_refused(django_tx: None) -> None:
    """SEC-021/PRM-057: step-up older than the configured age is refused."""
    user, _ = _school_and_user()
    secret = enroll_user_totp(user)
    client = _enrolled_client(secret)
    assert _step_up(client, code=_code(secret, window=1)).status_code == 200

    session = Session.objects.get(user=user, revoked_at__isnull=True)
    session.step_up_at = auth.utcnow() - timedelta(minutes=6)
    session.save(update_fields=["step_up_at"])

    assert (
        client.post("/api/v1/auth/mfa/recovery-codes", SERVER_NAME="testserver").status_code == 403
    )


def test_a_revoked_session_cannot_step_up(django_tx: None) -> None:
    """PRM-059/SEC-021: revocation ends both the session and its ability to clear a challenge."""
    user, _ = _school_and_user()
    secret = enroll_user_totp(user)
    client = _enrolled_client(secret)

    listing = client.get("/api/v1/auth/sessions", SERVER_NAME="testserver").json()["sessions"]
    current = next(item for item in listing if item["current"])
    revoke = client.post(f"/api/v1/auth/sessions/{current['id']}/revoke", SERVER_NAME="testserver")
    assert revoke.status_code == 200

    assert _step_up(client, code=_code(secret, window=1)).status_code in {401, 404}


def test_a_factor_cannot_step_up_the_other_plane(django_tx: None) -> None:
    """PRM-061/ADR-0016: the owner and plane come from the session, so a code from one plane is inert."""
    user, _ = _school_and_user()
    tenant_secret = enroll_user_totp(user)
    tenant = _enrolled_client(tenant_secret)

    principal = PlatformPrincipal.objects.create(
        email="ops@example.com", password_hash=auth.hash_password(_GOOD)
    )
    platform_secret = enroll_platform_totp(principal)
    platform = Client()
    assert _platform_login(platform, totp=_code(platform_secret)).status_code == 200

    cross_tenant = platform.post(
        "/platform-api/v1/auth/step-up",
        data=json.dumps({"code": _code(tenant_secret, window=1)}),
        content_type="application/json",
    )
    assert cross_tenant.status_code == 403
    assert _step_up(tenant, code=_code(platform_secret, window=1)).status_code == 403

    # The refusals are the plane binding, not a broken route or factor.
    assert _step_up(tenant, code=_code(tenant_secret, window=1)).status_code == 200
    assert (
        platform.post(
            "/platform-api/v1/auth/step-up",
            data=json.dumps({"code": _code(platform_secret, window=1)}),
            content_type="application/json",
        ).status_code
        == 200
    )


# --------------------------------------------------------------------------------------------------
# Disable / reset: a stolen ordinary session cannot remove MFA
# --------------------------------------------------------------------------------------------------


def test_a_stolen_ordinary_session_cannot_disable_mfa(django_tx: None) -> None:
    """SEC-021/SEC-062: removing MFA requires fresh step-up; only then does the factor clear."""
    user, _ = _school_and_user()
    secret = enroll_user_totp(user)
    client = _enrolled_client(secret)

    assert client.post("/api/v1/auth/mfa/disable", SERVER_NAME="testserver").status_code == 403
    assert MfaFactor.objects.filter(user=user, confirmed=True).count() == 1
    assert _login(Client()).status_code == 401

    assert _step_up(client, code=_code(secret, window=1)).status_code == 200
    assert client.post("/api/v1/auth/mfa/disable", SERVER_NAME="testserver").status_code == 200
    assert MfaFactor.objects.filter(user=user, confirmed=True).count() == 0
    assert _login(Client()).status_code == 200


def test_disabling_mfa_revokes_the_owners_other_sessions(django_tx: None) -> None:
    """04-AUTHENTICATION section 5: an MFA removal logs the other devices out, not just the current one.

    Two factors are enrolled so the two sessions use independent replay counters; that keeps the test
    on revocation rather than on the monotonic-counter mechanism.
    """
    user, _ = _school_and_user()
    primary_secret = enroll_user_totp(user)
    other_secret = enroll_user_totp(user)
    primary = _enrolled_client(primary_secret)
    other = Client()
    assert _login(other, totp=_code(other_secret)).status_code == 200
    other_token = other.cookies[_TENANT_COOKIE].value

    assert _step_up(primary, code=_code(primary_secret, window=1)).status_code == 200
    assert primary.post("/api/v1/auth/mfa/disable", SERVER_NAME="testserver").status_code == 200

    probe = Client()
    probe.cookies[_TENANT_COOKIE] = other_token
    assert probe.get("/api/v1/auth/me", SERVER_NAME="testserver").status_code in {401, 404}


def test_platform_login_is_refused_without_a_factor(django_tx: None) -> None:
    """04-AUTHENTICATION section 9: platform MFA is mandatory, so a password alone yields nothing."""
    PlatformPrincipal.objects.create(
        email="ops@example.com", password_hash=auth.hash_password(_GOOD)
    )

    assert _platform_login(Client()).status_code == 401


def test_platform_mfa_cannot_be_removed_without_step_up(django_tx: None) -> None:
    """SEC-021: a platform session must step up before it can clear its mandatory factor."""
    principal = PlatformPrincipal.objects.create(
        email="ops@example.com", password_hash=auth.hash_password(_GOOD)
    )
    secret = enroll_platform_totp(principal)
    client = Client()
    assert _platform_login(client, totp=_code(secret)).status_code == 200

    assert client.post("/platform-api/v1/auth/mfa/disable").status_code == 403
    assert PlatformMfaFactor.objects.filter(platform_principal=principal, confirmed=True).exists()

    assert (
        client.post(
            "/platform-api/v1/auth/step-up",
            data=json.dumps({"code": _code(secret, window=1)}),
            content_type="application/json",
        ).status_code
        == 200
    )
    assert client.post("/platform-api/v1/auth/mfa/disable").status_code == 200
    assert _platform_login(Client()).status_code == 401


# --------------------------------------------------------------------------------------------------
# CSRF: every browser state change in the lifecycle needs the double-submit token
# --------------------------------------------------------------------------------------------------


def _seed_csrf(client: Client) -> str:
    client.get("/login", SERVER_NAME="testserver")
    return client.cookies[_CSRF_COOKIE].value


def test_the_mfa_lifecycle_requires_csrf_for_cookie_clients(django_tx: None) -> None:
    """PRM-001: enrollment, activation, step-up and recovery are all CSRF-protected."""
    _school_and_user()
    client = Client(enforce_csrf_checks=True)
    token = _seed_csrf(client)
    headers = {_CSRF_HEADER: token}

    login = client.post(
        "/api/v1/auth/login",
        data=json.dumps({"email": "staff@example.com", "password": _GOOD}),
        content_type="application/json",
        SERVER_NAME="testserver",
        **headers,
    )
    assert login.status_code == 200

    denied = client.post(
        "/api/v1/auth/mfa/enroll",
        data=json.dumps({"password": _GOOD}),
        content_type="application/json",
        SERVER_NAME="testserver",
    )
    assert denied.status_code == 403

    enroll = client.post(
        "/api/v1/auth/mfa/enroll",
        data=json.dumps({"password": _GOOD}),
        content_type="application/json",
        SERVER_NAME="testserver",
        **headers,
    )
    assert enroll.status_code == 200
    secret = enroll.json()["secret"]

    assert (
        client.post(
            "/api/v1/auth/mfa/enroll/verify",
            data=json.dumps({"code": _code(secret)}),
            content_type="application/json",
            SERVER_NAME="testserver",
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/auth/mfa/enroll/verify",
            data=json.dumps({"code": _code(secret)}),
            content_type="application/json",
            SERVER_NAME="testserver",
            **headers,
        ).status_code
        == 200
    )

    step_up_body = json.dumps({"code": _code(secret, window=1)})
    assert (
        client.post(
            "/api/v1/auth/step-up",
            data=step_up_body,
            content_type="application/json",
            SERVER_NAME="testserver",
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/auth/step-up",
            data=step_up_body,
            content_type="application/json",
            SERVER_NAME="testserver",
            **headers,
        ).status_code
        == 200
    )

    assert (
        client.post("/api/v1/auth/mfa/recovery-codes", SERVER_NAME="testserver").status_code == 403
    )
    assert (
        client.post(
            "/api/v1/auth/mfa/recovery-codes", SERVER_NAME="testserver", **headers
        ).status_code
        == 200
    )
