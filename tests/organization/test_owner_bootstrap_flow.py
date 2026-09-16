"""The owner-invitation bootstrap journey, end to end, against the real schema (ADR-0025).

These are the organization domain's own surface tests for the pre-membership bootstrap. They are not in
a protected directory and carry no register id; the register-bearing evidence for the same code lives in
``tests/security`` (SEC-066, SEC-067) and ``tests/authorization`` (PRM-081), and the tenant-boundary
evidence in ``tests/tenancy`` (TEN-038).

Every test drives the real service functions inside ``django_tx`` so row-level security, the single-use
guarantees and the acceptance transaction are exercised where they actually run.
"""

from __future__ import annotations

import re
from datetime import timedelta
from uuid import uuid4

import pytest

from config.cipher import default_secret_cipher
from domains.organization import bootstrap, services
from platform_core.common.errors import NotFoundError
from platform_core.identity import authentication as auth
from platform_core.identity.models import MfaFactor, SchoolMembership, User
from platform_core.identity.owner_bootstrap import BootstrapAssurance
from platform_core.identity.rate_limits import InMemoryRateLimiter, RateLimitKey
from platform_core.identity.security_email import (
    DeliveryState,
    SecurityMessage,
)
from platform_core.tenancy.models import School
from tests.organization.support import NOW, make_school, platform_actor, tenant_scope

PROVISION = "platform.provision_tenant"
PASSWORD = "Str0ng-" + "Passphrase-42!"
KEYS = RateLimitKey("tenant")


class _Capture:
    """A security-email provider that records the messages it is handed, secret and all.

    The real provider submits to the Django backend, which is not readable from a service test; the
    service accepts a provider precisely so the flow can be driven without a mail backend. The captured
    body holds the one-time link, and the raw challenge is read from it exactly as the recipient would.
    """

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
    actor, _ = platform_actor(PROVISION)
    return services.provision_school_with_owner_invitation(
        actor,
        name="Bootstrap School",
        slug=f"boot-{uuid4().hex[:10]}",
        recipient_email=recipient,
        reason="initial provisioning",
        now=NOW,
        expires_in=expires_in,
    )


def _host(school: School) -> str:
    return f"{school.slug}.example.com"


def _limiter() -> InMemoryRateLimiter:
    return InMemoryRateLimiter()


def _enrol_confirmed_factor(user: User) -> str:
    secret = auth.generate_totp_secret()
    MfaFactor.objects.create(
        user=user,
        type=MfaFactor.Type.TOTP,
        confirmed=True,
        secret_encrypted=default_secret_cipher().encrypt(secret),
    )
    return secret


def _open_and_verify_email(
    provisioned: services.ProvisionedSchool,
    *,
    limiter: InMemoryRateLimiter,
    capture: _Capture | None = None,
) -> str:
    host = _host(provisioned.school)
    provider = capture if capture is not None else _Capture()
    opened = bootstrap.open_bootstrap(
        host=host, invitation_token=provisioned.token, now=NOW, limiter=limiter, keys=KEYS
    )
    state = bootstrap.request_email_verification(
        host=host,
        bootstrap_token=opened.token,
        now=NOW,
        limiter=limiter,
        keys=KEYS,
        provider=provider,
    )
    assert state is DeliveryState.SUBMITTED
    verified = bootstrap.verify_email_challenge(
        host=host,
        bootstrap_token=opened.token,
        challenge_token=provider.last_challenge(),
        now=NOW,
    )
    assert verified.context.assurance is BootstrapAssurance.EMAIL_VERIFIED
    return verified.token


# --------------------------------------------------------------------------------------------------
# Positive journeys
# --------------------------------------------------------------------------------------------------


def test_existing_user_bootstrap_establishes_the_owner(django_tx: None) -> None:
    """The full existing-user journey commits exactly one active membership and owner assignment."""
    provisioned = _provision()
    school = provisioned.school
    user = User.objects.create(
        email="owner@example.com", password_hash=auth.hash_password(PASSWORD)
    )
    secret = _enrol_confirmed_factor(user)
    host = _host(school)
    limiter = _limiter()

    token = _open_and_verify_email(provisioned, limiter=limiter)
    authed = bootstrap.authenticate_existing_user(
        host=host,
        bootstrap_token=token,
        email=user.email,
        password=PASSWORD,
        now=NOW,
        limiter=limiter,
        keys=KEYS,
    )
    assert authed.context.assurance is BootstrapAssurance.AUTHENTICATED
    stepped = bootstrap.satisfy_bootstrap_mfa(
        host=host,
        bootstrap_token=authed.token,
        now=NOW,
        limiter=limiter,
        keys=KEYS,
        totp=auth.totp_code(secret, timestamp=NOW.timestamp()),
    )
    assert stepped.context.assurance is BootstrapAssurance.STEPPED_UP
    acceptance = bootstrap.accept_owner_bootstrap(host=host, bootstrap_token=stepped.token, now=NOW)

    assert acceptance.membership.user_id == user.id
    assert acceptance.membership.status == SchoolMembership.Status.ACTIVE
    assert acceptance.invitation.accepted_by_id == user.id
    assert acceptance.invitation.accepted_at == NOW


def test_new_user_bootstrap_establishes_the_owner(django_tx: None) -> None:
    """Account creation is refused until email control is proven, then the journey completes."""
    provisioned = _provision("newowner@example.com")
    school = provisioned.school
    host = _host(school)
    limiter = _limiter()

    token = _open_and_verify_email(provisioned, limiter=limiter)
    enrollment = bootstrap.establish_new_user(
        host=host,
        bootstrap_token=token,
        password=PASSWORD,
        now=NOW,
        limiter=limiter,
        keys=KEYS,
    )
    assert User.objects.filter(email="newowner@example.com").exists()
    stepped = bootstrap.verify_new_user_mfa(
        host=host,
        bootstrap_token=enrollment.token,
        code=auth.totp_code(enrollment.material.secret, timestamp=NOW.timestamp()),
        now=NOW,
        limiter=limiter,
        keys=KEYS,
    )
    acceptance = bootstrap.accept_owner_bootstrap(host=host, bootstrap_token=stepped.token, now=NOW)

    owner = User.objects.get(email="newowner@example.com")
    assert acceptance.membership.user_id == owner.id
    assert acceptance.membership.school_id == school.id
    assert auth.owner_has_second_factor(owner=owner, is_platform=False) is True


# --------------------------------------------------------------------------------------------------
# Hostile and refusal cases
# --------------------------------------------------------------------------------------------------


def test_the_invitation_token_never_substitutes_for_email_control(django_tx: None) -> None:
    """Account creation by possession of the invitation secret is refused (ADR-0025 sections 4, 7)."""
    provisioned = _provision("unverified@example.com")
    limiter = _limiter()
    opened = bootstrap.open_bootstrap(
        host=_host(provisioned.school),
        invitation_token=provisioned.token,
        now=NOW,
        limiter=limiter,
        keys=KEYS,
    )
    with pytest.raises(NotFoundError):
        bootstrap.establish_new_user(
            host=_host(provisioned.school),
            bootstrap_token=opened.token,
            password=PASSWORD,
            now=NOW,
            limiter=limiter,
            keys=KEYS,
        )
    assert not User.objects.filter(email="unverified@example.com").exists()


def test_account_existence_is_not_disclosed_on_the_new_user_path(django_tx: None) -> None:
    """An address that already has an account yields the same generic refusal as any other."""
    provisioned = _provision("existing@example.com")
    User.objects.create(email="existing@example.com", password_hash=auth.hash_password(PASSWORD))
    limiter = _limiter()
    token = _open_and_verify_email(provisioned, limiter=limiter)
    with pytest.raises(NotFoundError):
        bootstrap.establish_new_user(
            host=_host(provisioned.school),
            bootstrap_token=token,
            password=PASSWORD,
            now=NOW,
            limiter=limiter,
            keys=KEYS,
        )


def test_an_invitation_for_another_school_cannot_open_a_bootstrap(django_tx: None) -> None:
    """The school is decided by the host, never by the token, so a cross-school token is refused."""
    provisioned = _provision()
    other = make_school(f"other-{uuid4().hex[:8]}")
    limiter = _limiter()
    with pytest.raises(NotFoundError):
        bootstrap.open_bootstrap(
            host=_host(other),
            invitation_token=provisioned.token,
            now=NOW,
            limiter=limiter,
            keys=KEYS,
        )


def test_an_expired_invitation_cannot_open_a_bootstrap(django_tx: None) -> None:
    provisioned = _provision(expires_in=timedelta(seconds=-1))
    with pytest.raises(NotFoundError):
        bootstrap.open_bootstrap(
            host=_host(provisioned.school),
            invitation_token=provisioned.token,
            now=NOW,
            limiter=_limiter(),
            keys=KEYS,
        )


def test_a_wrong_recipient_cannot_authenticate(django_tx: None) -> None:
    """Only the intended recipient, by email binding and credential, may authenticate."""
    provisioned = _provision("invited@example.com")
    User.objects.create(email="attacker@example.com", password_hash=auth.hash_password(PASSWORD))
    limiter = _limiter()
    token = _open_and_verify_email(provisioned, limiter=limiter)
    with pytest.raises(NotFoundError):
        bootstrap.authenticate_existing_user(
            host=_host(provisioned.school),
            bootstrap_token=token,
            email="attacker@example.com",
            password=PASSWORD,
            now=NOW,
            limiter=limiter,
            keys=KEYS,
        )


def test_an_email_challenge_cannot_be_replayed(django_tx: None) -> None:
    provisioned = _provision()
    limiter = _limiter()
    host = _host(provisioned.school)
    capture = _Capture()
    opened = bootstrap.open_bootstrap(
        host=host, invitation_token=provisioned.token, now=NOW, limiter=limiter, keys=KEYS
    )
    bootstrap.request_email_verification(
        host=host,
        bootstrap_token=opened.token,
        now=NOW,
        limiter=limiter,
        keys=KEYS,
        provider=capture,
    )
    challenge = capture.last_challenge()
    bootstrap.verify_email_challenge(
        host=host, bootstrap_token=opened.token, challenge_token=challenge, now=NOW
    )
    with pytest.raises(NotFoundError):
        bootstrap.verify_email_challenge(
            host=host, bootstrap_token=opened.token, challenge_token=challenge, now=NOW
        )


def test_an_expired_bootstrap_cannot_advance(django_tx: None) -> None:
    provisioned = _provision()
    limiter = _limiter()
    host = _host(provisioned.school)
    opened = bootstrap.open_bootstrap(
        host=host, invitation_token=provisioned.token, now=NOW, limiter=limiter, keys=KEYS
    )
    with tenant_scope(provisioned.school.id):
        opened.bootstrap.expires_at = NOW - timedelta(seconds=1)
        opened.bootstrap.save(update_fields=["expires_at"])
    with pytest.raises(NotFoundError):
        bootstrap.request_email_verification(
            host=host, bootstrap_token=opened.token, now=NOW, limiter=limiter, keys=KEYS
        )


def test_acceptance_cannot_be_replayed(django_tx: None) -> None:
    provisioned = _provision()
    user = User.objects.create(
        email="owner@example.com", password_hash=auth.hash_password(PASSWORD)
    )
    secret = _enrol_confirmed_factor(user)
    host = _host(provisioned.school)
    limiter = _limiter()
    token = _open_and_verify_email(provisioned, limiter=limiter)
    authed = bootstrap.authenticate_existing_user(
        host=host,
        bootstrap_token=token,
        email=user.email,
        password=PASSWORD,
        now=NOW,
        limiter=limiter,
        keys=KEYS,
    )
    stepped = bootstrap.satisfy_bootstrap_mfa(
        host=host,
        bootstrap_token=authed.token,
        now=NOW,
        limiter=limiter,
        keys=KEYS,
        totp=auth.totp_code(secret, timestamp=NOW.timestamp()),
    )
    bootstrap.accept_owner_bootstrap(host=host, bootstrap_token=stepped.token, now=NOW)
    with pytest.raises(NotFoundError):
        bootstrap.accept_owner_bootstrap(host=host, bootstrap_token=stepped.token, now=NOW)
    with tenant_scope(provisioned.school.id):
        assert (
            SchoolMembership.objects.filter(user=user, school_id=provisioned.school.id).count() == 1
        )
