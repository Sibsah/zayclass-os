"""Owner authority from the bootstrap is established only by the full acceptance transaction.

PRM-081: owner authority becomes usable only when the whole acceptance transaction commits - a valid
bootstrap, a valid pending invitation, the matching recipient binding, completed email verification, an
authenticated recipient, satisfied MFA and fresh step-up, an active ``SCHOOL_MEMBERSHIP`` and the owner
``ROLE_ASSIGNMENT``. A partial failure leaves no active membership, no owner role assignment and no
platform standing, and no authority exists before the commit.
"""

from __future__ import annotations

import re
from uuid import uuid4

import pytest

from config.cipher import default_secret_cipher
from domains.organization import bootstrap, services
from domains.organization.roles import OWNER_ROLE_TEMPLATE_ID
from platform_core.authorization.models import RoleAssignment
from platform_core.common.errors import NotFoundError
from platform_core.identity import authentication as auth
from platform_core.identity.models import MfaFactor, PlatformPrincipal, SchoolMembership, User
from platform_core.identity.owner_bootstrap import BootstrapAssurance
from platform_core.identity.rate_limits import InMemoryRateLimiter, RateLimitKey
from platform_core.identity.security_email import DeliveryState, SecurityMessage
from tests.organization.support import NOW, platform_actor, tenant_scope

PROVISION = "platform.provision_tenant"
PASSWORD = "Owner-" + "Passphrase-77!"
KEYS = RateLimitKey("tenant")


class _Capture:
    def __init__(self) -> None:
        self.messages: list[SecurityMessage] = []

    def send(self, message: SecurityMessage) -> DeliveryState:
        self.messages.append(message)
        return DeliveryState.SUBMITTED

    def challenge(self) -> str:
        match = re.search(r"[?&]challenge=([A-Za-z0-9_\-]+)", self.messages[-1].text_body)
        assert match is not None
        return match.group(1)


def _provision() -> services.ProvisionedSchool:
    actor, _ = platform_actor(PROVISION)
    return services.provision_school_with_owner_invitation(
        actor,
        name="Authority School",
        slug=f"auth-{uuid4().hex[:10]}",
        recipient_email="owner@example.com",
        reason="authority test",
        now=NOW,
    )


def _host(provisioned: services.ProvisionedSchool) -> str:
    return f"{provisioned.school.slug}.example.com"


def _owner_with_mfa() -> tuple[User, str]:
    user = User.objects.create(
        email="owner@example.com", password_hash=auth.hash_password(PASSWORD)
    )
    secret = auth.generate_totp_secret()
    MfaFactor.objects.create(
        user=user,
        type=MfaFactor.Type.TOTP,
        confirmed=True,
        secret_encrypted=default_secret_cipher().encrypt(secret),
    )
    return user, secret


def _verify_email(provisioned: services.ProvisionedSchool, token: str) -> str:
    limiter = InMemoryRateLimiter()
    capture = _Capture()
    bootstrap.request_email_verification(
        host=_host(provisioned),
        bootstrap_token=token,
        now=NOW,
        limiter=limiter,
        keys=KEYS,
        provider=capture,
    )
    return bootstrap.verify_email_challenge(
        host=_host(provisioned),
        bootstrap_token=token,
        challenge_token=capture.challenge(),
        now=NOW,
    ).token


def _drive_to_stepped_up(
    provisioned: services.ProvisionedSchool, *, verify_email: bool
) -> tuple[User, str]:
    user, secret = _owner_with_mfa()
    limiter = InMemoryRateLimiter()
    host = _host(provisioned)
    opened = bootstrap.open_bootstrap(
        host=host, invitation_token=provisioned.token, now=NOW, limiter=limiter, keys=KEYS
    )
    token = opened.token
    if verify_email:
        capture = _Capture()
        bootstrap.request_email_verification(
            host=host, bootstrap_token=token, now=NOW, limiter=limiter, keys=KEYS, provider=capture
        )
        token = bootstrap.verify_email_challenge(
            host=host, bootstrap_token=token, challenge_token=capture.challenge(), now=NOW
        ).token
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
    assert stepped.context.assurance is BootstrapAssurance.STEPPED_UP
    return user, stepped.token


def _owner_counts(school_id: object) -> tuple[int, int]:
    with tenant_scope(school_id):  # type: ignore[arg-type]
        members = SchoolMembership.objects.filter(school_id=school_id).count()
        assignments = RoleAssignment.objects.filter(
            membership__school_id=school_id, role_id=OWNER_ROLE_TEMPLATE_ID
        ).count()
    return members, assignments


def test_authentication_and_mfa_cannot_bypass_email_verification(django_tx: None) -> None:
    """PRM-081: the ordered assurance cannot stand in for the separate email-control assertion."""
    provisioned = _provision()
    _user, token = _drive_to_stepped_up(provisioned, verify_email=False)
    with pytest.raises(NotFoundError):
        bootstrap.accept_owner_bootstrap(host=_host(provisioned), bootstrap_token=token, now=NOW)
    assert _owner_counts(provisioned.school.id) == (0, 0)


def test_completing_email_verification_then_accepting_commits_exactly_once(django_tx: None) -> None:
    """PRM-081: with every assertion satisfied, acceptance creates one membership and one owner role."""
    provisioned = _provision()
    _user, token = _drive_to_stepped_up(provisioned, verify_email=True)
    acceptance = bootstrap.accept_owner_bootstrap(
        host=_host(provisioned), bootstrap_token=token, now=NOW
    )
    assert acceptance.membership.status == SchoolMembership.Status.ACTIVE
    assert _owner_counts(provisioned.school.id) == (1, 1)


def test_authentication_without_mfa_cannot_accept(django_tx: None) -> None:
    """PRM-081: an authenticated recipient who has not satisfied MFA cannot commit acceptance."""
    provisioned = _provision()
    user, _secret = _owner_with_mfa()
    limiter = InMemoryRateLimiter()
    host = _host(provisioned)
    opened = bootstrap.open_bootstrap(
        host=host, invitation_token=provisioned.token, now=NOW, limiter=limiter, keys=KEYS
    )
    verified_token = _verify_email(provisioned, opened.token)
    authed = bootstrap.authenticate_existing_user(
        host=host,
        bootstrap_token=verified_token,
        email=user.email,
        password=PASSWORD,
        now=NOW,
        limiter=limiter,
        keys=KEYS,
    )
    with pytest.raises(NotFoundError):
        bootstrap.accept_owner_bootstrap(host=host, bootstrap_token=authed.token, now=NOW)
    assert _owner_counts(provisioned.school.id) == (0, 0)


def test_email_verified_but_unauthenticated_cannot_accept(django_tx: None) -> None:
    """PRM-081: verified email control alone establishes no authority."""
    provisioned = _provision()
    opened = bootstrap.open_bootstrap(
        host=_host(provisioned),
        invitation_token=provisioned.token,
        now=NOW,
        limiter=InMemoryRateLimiter(),
        keys=KEYS,
    )
    token = _verify_email(provisioned, opened.token)
    with pytest.raises(NotFoundError):
        bootstrap.accept_owner_bootstrap(host=_host(provisioned), bootstrap_token=token, now=NOW)
    assert _owner_counts(provisioned.school.id) == (0, 0)


def test_acceptance_creates_no_platform_standing(django_tx: None) -> None:
    """PRM-081: the platform-principal table is untouched by a first-owner acceptance."""
    provisioned = _provision()
    _user, token = _drive_to_stepped_up(provisioned, verify_email=True)
    before = PlatformPrincipal.objects.count()
    bootstrap.accept_owner_bootstrap(host=_host(provisioned), bootstrap_token=token, now=NOW)
    assert PlatformPrincipal.objects.count() == before


def test_no_authority_exists_before_acceptance(django_tx: None) -> None:
    """PRM-081: a stepped-up bootstrap is not authority; the school is still unowned."""
    provisioned = _provision()
    _user, _token = _drive_to_stepped_up(provisioned, verify_email=True)
    assert _owner_counts(provisioned.school.id) == (0, 0)
