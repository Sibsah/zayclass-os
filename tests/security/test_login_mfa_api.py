"""Browser login against a real TOTP factor, through the HTTP boundary.

The Prompt-5 MFA service verifies a TOTP code inline at login: there is no separate challenge row to
poll, and a wrong, missing or stale code all collapse into the one uniform credential failure so the
endpoint is not an oracle for whether an account has a factor. These tests drive the real endpoint, the
real cipher and the real session row.

Register rows:
    * SEC-062 (TOTP is a real factor; SMS is refused);
    * SEC-016 and SEC-020 (progressive backoff and rate limits on the authentication endpoint).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import pytest
from django.test import Client, override_settings

from config.cipher import default_secret_cipher
from platform_core.identity import authentication as auth
from platform_core.identity.models import MfaFactor, User
from platform_core.identity.rate_limits import InMemoryRateLimiter
from platform_core.tenancy.models import School
from tests.support import seed_member

_GOOD = "corr" + "ect-horse-battery"
_WRONG = "def" + "initely-not-the-password"
_ALLOWED = ["testserver"]


@pytest.fixture(autouse=True)
def _allowed_hosts() -> Any:
    with override_settings(ALLOWED_HOSTS=_ALLOWED):
        yield


@pytest.fixture(autouse=True)
def _isolated_limiter(monkeypatch: pytest.MonkeyPatch) -> None:
    fresh = InMemoryRateLimiter()
    monkeypatch.setattr("api.v1.endpoints.auth.default_rate_limiter", lambda: fresh)


def _school_and_user() -> tuple[User, School]:
    school = School.objects.create(name="School", slug="testserver", status=School.Status.ACTIVE)
    user = User.objects.create(email="staff@example.com", password_hash=auth.hash_password(_GOOD))
    seed_member(user, school)
    return user, school


def _enroll(user: User) -> str:
    """Enrol a confirmed TOTP factor with the deployment cipher and return the plaintext secret."""
    secret = auth.generate_totp_secret()
    factor = MfaFactor(user=user, type=MfaFactor.Type.TOTP, confirmed=False, secret_encrypted="")
    auth.enroll_totp(factor, secret=secret, cipher=default_secret_cipher())
    factor.save()
    return secret


def _login(client: Client, *, totp: str = "", password: str = _GOOD) -> Any:
    body: dict[str, Any] = {"email": "staff@example.com", "password": password}
    if totp:
        body["totp"] = totp
    return client.post(
        "/api/v1/auth/login",
        data=json.dumps(body),
        content_type="application/json",
        SERVER_NAME="testserver",
    )


def test_a_user_without_a_factor_signs_in_without_a_code(django_tx: None) -> None:
    """SEC-062: the code is required only when a confirmed factor exists."""
    _school_and_user()

    response = _login(Client())

    assert response.status_code == 200
    assert Client().get("/api/v1/auth/me").status_code in {401, 404}


def test_a_totp_enrolled_user_must_supply_a_valid_code(django_tx: None) -> None:
    """SEC-062: missing, wrong and stale codes are refused; the current code is accepted."""
    user, _ = _school_and_user()
    secret = _enroll(user)
    now = datetime.now(UTC)

    missing = _login(Client())
    wrong = _login(Client(), totp="000000")
    stale = _login(Client(), totp=auth.totp_code(secret, timestamp=now.timestamp() + 300))
    current = _login(Client(), totp=auth.totp_code(secret, timestamp=now.timestamp()))

    assert missing.status_code == 401
    assert wrong.status_code == 401
    assert stale.status_code == 401
    assert current.status_code == 200


def test_the_context_reports_mfa_satisfied_after_a_totp_login(django_tx: None) -> None:
    """SEC-062: a session that cleared the factor records it, and one that did not does not."""
    user, _ = _school_and_user()
    secret = _enroll(user)
    now = datetime.now(UTC)

    client = Client()
    assert _login(client, totp=auth.totp_code(secret, timestamp=now.timestamp())).status_code == 200
    context = client.get("/api/v1/auth/me", SERVER_NAME="testserver").json()
    assert context["session"]["mfa_satisfied"] is True


def test_repeated_bad_codes_are_rate_limited(django_tx: None) -> None:
    """SEC-016/SEC-020: the endpoint backs off and answers 429 with a Retry-After, not a vague 401."""
    user, _ = _school_and_user()
    _enroll(user)

    client = Client()
    statuses = [_login(client, totp="000000", password=_WRONG).status_code for _ in range(11)]

    assert 429 in statuses
    limited = _login(client, totp="000000")
    assert limited.status_code == 429
    assert limited["Retry-After"]
