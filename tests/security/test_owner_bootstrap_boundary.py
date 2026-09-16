"""The owner-bootstrap boundary: a purpose-limited context, never a principal.

SEC-066: the bootstrap is a distinct, purpose-limited context carried by its own cookie; it is
invitation-bound, recipient-bound and purpose-bound, expires, is independently revocable, is replaced
on reissue, is consumed on acceptance and is rotated across transitions; it is not a ``TenantPrincipal``
nor a ``PLATFORM_PRINCIPAL`` nor a normal tenant session, and both the tenant API and the platform API
refuse a bootstrap credential rather than resolving it to a principal.

SEC-067: the email-verification challenge is separate from the invitation token; it is CSPRNG-generated,
single-use, expiring, stored as a keyed digest and bound to the bootstrap, intended email and flow;
invitation-token possession never satisfies it, and replay, substitution, reuse, expired or revoked
bootstrap use and enumeration are refused without disclosing account existence.
"""

from __future__ import annotations

import hashlib
import re
from datetime import timedelta
from uuid import uuid4

import pytest
from django.test import Client  # type: ignore[import-untyped]

from config.cipher import default_secret_cipher
from domains.organization import bootstrap, services
from domains.organization.models import OwnerBootstrapSession, OwnerEmailVerification
from platform_core.common.errors import NotFoundError
from platform_core.identity import authentication as auth
from platform_core.identity.authentication import utcnow
from platform_core.identity.models import MfaFactor, User
from platform_core.identity.owner_bootstrap import (
    EMAIL_CHALLENGE_PURPOSE,
    BootstrapAssurance,
    bootstrap_cookie_name,
    keyed_digest,
)
from platform_core.identity.rate_limits import InMemoryRateLimiter, RateLimitKey
from platform_core.identity.security_email import DeliveryState, SecurityMessage
from tests.organization.support import NOW, platform_actor, tenant_scope

PROVISION = "platform.provision_tenant"
KEYS = RateLimitKey("tenant")
INVALID = "owner bootstrap is invalid"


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
        name="Boundary School",
        slug=f"sec-{uuid4().hex[:10]}",
        recipient_email="owner@example.com",
        reason="boundary test",
        now=NOW,
    )


def _host(provisioned: services.ProvisionedSchool) -> str:
    return f"{provisioned.school.slug}.example.com"


def _open(provisioned: services.ProvisionedSchool, limiter: InMemoryRateLimiter) -> object:
    return bootstrap.open_bootstrap(
        host=_host(provisioned),
        invitation_token=provisioned.token,
        now=NOW,
        limiter=limiter,
        keys=KEYS,
    )


def test_the_bootstrap_secret_is_stored_only_as_a_keyed_digest(django_tx: None) -> None:
    """SEC-066: the database holds a purpose-keyed digest; the plaintext never lands in a column."""
    provisioned = _provision()
    opened = _open(provisioned, InMemoryRateLimiter())
    row = opened.bootstrap
    assert row.session_hash == keyed_digest("complete_owner_bootstrap", opened.token)
    assert row.session_hash != hashlib.sha256(opened.token.encode()).hexdigest()
    assert opened.token not in row.session_hash


def test_the_bootstrap_secret_rotates_on_every_transition(django_tx: None) -> None:
    """SEC-066: opening, verification and authentication each mint a fresh single-use secret."""
    provisioned = _provision()
    limiter = InMemoryRateLimiter()
    opened = _open(provisioned, limiter)
    capture = _Capture()
    bootstrap.request_email_verification(
        host=_host(provisioned),
        bootstrap_token=opened.token,
        now=NOW,
        limiter=limiter,
        keys=KEYS,
        provider=capture,
    )
    verified = bootstrap.verify_email_challenge(
        host=_host(provisioned),
        bootstrap_token=opened.token,
        challenge_token=capture.challenge(),
        now=NOW,
    )
    assert verified.token != opened.token
    assert verified.context.assurance is BootstrapAssurance.EMAIL_VERIFIED
    with pytest.raises(NotFoundError):
        bootstrap.describe_bootstrap(host=_host(provisioned), bootstrap_token=opened.token, now=NOW)
    with tenant_scope(provisioned.school.id):
        row = OwnerBootstrapSession.objects.get(id=opened.bootstrap.id)
    assert row.session_hash == keyed_digest("complete_owner_bootstrap", verified.token)


def test_the_email_challenge_is_a_separate_single_use_secret(django_tx: None) -> None:
    """SEC-067: the challenge is a distinct keyed digest, and the invitation token cannot satisfy it."""
    provisioned = _provision()
    limiter = InMemoryRateLimiter()
    opened = _open(provisioned, limiter)
    capture = _Capture()
    bootstrap.request_email_verification(
        host=_host(provisioned),
        bootstrap_token=opened.token,
        now=NOW,
        limiter=limiter,
        keys=KEYS,
        provider=capture,
    )
    challenge = capture.challenge()
    with tenant_scope(provisioned.school.id):
        row = OwnerEmailVerification.objects.get(bootstrap_id=opened.bootstrap.id)
    assert row.challenge_hash == keyed_digest(EMAIL_CHALLENGE_PURPOSE, challenge)
    assert row.challenge_hash != hashlib.sha256(challenge.encode()).hexdigest()
    assert row.purpose == EMAIL_CHALLENGE_PURPOSE
    assert challenge not in row.challenge_hash

    with pytest.raises(NotFoundError):
        bootstrap.verify_email_challenge(
            host=_host(provisioned),
            bootstrap_token=opened.token,
            challenge_token=provisioned.token,
            now=NOW,
        )
    verified = bootstrap.verify_email_challenge(
        host=_host(provisioned),
        bootstrap_token=opened.token,
        challenge_token=challenge,
        now=NOW,
    )
    assert verified.context.email_verified is True
    with tenant_scope(provisioned.school.id):
        row = OwnerEmailVerification.objects.get(bootstrap_id=opened.bootstrap.id)
        assert row.consumed_at == NOW
    with pytest.raises(NotFoundError):
        bootstrap.verify_email_challenge(
            host=_host(provisioned),
            bootstrap_token=opened.token,
            challenge_token=challenge,
            now=NOW,
        )


def test_revoking_the_invitation_revokes_a_live_bootstrap(django_tx: None) -> None:
    """SEC-066: revocation reaches the bootstrap, so an already-opened link dies with its invitation."""
    provisioned = _provision()
    limiter = InMemoryRateLimiter()
    opened = _open(provisioned, limiter)
    officer, _ = platform_actor(PROVISION)
    services.revoke_owner_invitation(
        officer,
        school_id=provisioned.school.id,
        invitation_id=provisioned.invitation.id,
        reason="issued in error",
        now=NOW,
    )
    with tenant_scope(provisioned.school.id):
        row = OwnerBootstrapSession.objects.get(id=opened.bootstrap.id)
        assert row.revoked_at == NOW
    with pytest.raises(NotFoundError):
        bootstrap.request_email_verification(
            host=_host(provisioned),
            bootstrap_token=opened.token,
            now=NOW,
            limiter=limiter,
            keys=KEYS,
        )


def test_reissue_supersedes_and_revokes_a_live_bootstrap(django_tx: None) -> None:
    """SEC-066: reissue replaces the invitation and revokes every bootstrap opened for the old one."""
    provisioned = _provision()
    limiter = InMemoryRateLimiter()
    opened = _open(provisioned, limiter)
    officer, _ = platform_actor(PROVISION)
    services.reissue_owner_invitation(
        officer,
        school_id=provisioned.school.id,
        recipient_email="owner@example.com",
        reason="recipient lost the link",
        now=NOW,
    )
    with tenant_scope(provisioned.school.id):
        row = OwnerBootstrapSession.objects.get(id=opened.bootstrap.id)
        assert row.revoked_at is not None
        assert row.revoked_reason == "superseded"


def test_an_idle_bootstrap_expires_and_cannot_advance(django_tx: None) -> None:
    """SEC-066: the bootstrap has its own idle and absolute expiries, independent of the invitation."""
    provisioned = _provision()
    limiter = InMemoryRateLimiter()
    opened = _open(provisioned, limiter)
    with tenant_scope(provisioned.school.id):
        row = OwnerBootstrapSession.objects.get(id=opened.bootstrap.id)
        row.last_seen_at = NOW - timedelta(minutes=30)
        row.save(update_fields=["last_seen_at"])
    with pytest.raises(NotFoundError):
        bootstrap.request_email_verification(
            host=_host(provisioned),
            bootstrap_token=opened.token,
            now=NOW,
            limiter=limiter,
            keys=KEYS,
        )


def test_a_bootstrap_credential_is_refused_by_both_planes(django_tx: None) -> None:
    """SEC-066: the bootstrap cookie is meaningless to the tenant API and to the platform API."""
    provisioned = _provision()
    opened = _open(provisioned, InMemoryRateLimiter())

    client = Client()
    client.cookies[bootstrap_cookie_name()] = opened.token
    tenant = client.get("/api/v1/auth/me")
    platform = client.get("/platform-api/v1/auth/me")
    assert tenant.status_code in {401, 404}
    assert platform.status_code in {401, 404}


def test_an_unknown_bootstrap_and_a_wrong_school_are_indistinguishable(django_tx: None) -> None:
    """SEC-067: an unknown reference and a cross-school open fail with the same generic message."""
    provisioned = _provision()
    other = _provision()
    limiter = InMemoryRateLimiter()
    bogus = "not-a-" + "secret"
    with pytest.raises(NotFoundError) as unknown:
        bootstrap.describe_bootstrap(host=_host(provisioned), bootstrap_token=bogus, now=NOW)
    opened = _open(provisioned, limiter)
    with pytest.raises(NotFoundError) as crossed:
        bootstrap.describe_bootstrap(host=_host(other), bootstrap_token=opened.token, now=NOW)
    assert str(unknown.value) == str(crossed.value) == INVALID


def test_acceptance_consumes_the_bootstrap(django_tx: None) -> None:
    """SEC-066: the bootstrap is consumed when acceptance commits and cannot be replayed."""
    provisioned = _provision()
    user = User.objects.create(
        email="owner@example.com", password_hash=auth.hash_password("Str0ng-" + "Passph-42!")
    )
    secret = auth.generate_totp_secret()
    MfaFactor.objects.create(
        user=user,
        type=MfaFactor.Type.TOTP,
        confirmed=True,
        secret_encrypted=default_secret_cipher().encrypt(secret),
    )
    limiter = InMemoryRateLimiter()
    opened = _open(provisioned, limiter)
    capture = _Capture()
    bootstrap.request_email_verification(
        host=_host(provisioned),
        bootstrap_token=opened.token,
        now=NOW,
        limiter=limiter,
        keys=KEYS,
        provider=capture,
    )
    verified = bootstrap.verify_email_challenge(
        host=_host(provisioned),
        bootstrap_token=opened.token,
        challenge_token=capture.challenge(),
        now=NOW,
    )
    authed = bootstrap.authenticate_existing_user(
        host=_host(provisioned),
        bootstrap_token=verified.token,
        email=user.email,
        password="Str0ng-" + "Passph-42!",
        now=NOW,
        limiter=limiter,
        keys=KEYS,
    )
    stepped = bootstrap.satisfy_bootstrap_mfa(
        host=_host(provisioned),
        bootstrap_token=authed.token,
        now=NOW,
        limiter=limiter,
        keys=KEYS,
        totp=auth.totp_code(secret, timestamp=NOW.timestamp()),
    )
    bootstrap.accept_owner_bootstrap(
        host=_host(provisioned), bootstrap_token=stepped.token, now=NOW
    )
    with tenant_scope(provisioned.school.id):
        row = OwnerBootstrapSession.objects.get(id=opened.bootstrap.id)
        assert row.consumed_at is not None
    with pytest.raises(NotFoundError):
        bootstrap.accept_owner_bootstrap(
            host=_host(provisioned), bootstrap_token=stepped.token, now=utcnow()
        )
