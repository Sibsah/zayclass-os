"""The bootstrap and its invitation are bound to exactly one school at the database layer.

TEN-038: a pending owner invitation, and the ``SCHOOL_MEMBERSHIP`` it activates, are bound to exactly
one school. An invitation for one school cannot activate membership or authority in another, and a
cross-tenant invitation reference is refused rather than resolved.

The school is decided by the request host, never by a token or a body, and row-level security is the
independent second layer: even if application scoping were bypassed, School B's connection cannot see
School A's invitation or bootstrap rows.
"""

from __future__ import annotations

import re
from uuid import uuid4

import pytest

from domains.organization import bootstrap, services
from domains.organization.models import OwnerBootstrapSession, OwnerInvitation
from platform_core.common.errors import NotFoundError
from platform_core.identity.models import SchoolMembership
from platform_core.identity.owner_bootstrap import bootstrap_cookie_name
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


def _provision(name: str, recipient: str) -> services.ProvisionedSchool:
    actor, _ = platform_actor(PROVISION)
    return services.provision_school_with_owner_invitation(
        actor,
        name=name,
        slug=f"ten-{uuid4().hex[:10]}",
        recipient_email=recipient,
        reason="isolation test",
        now=NOW,
    )


def _host(provisioned: services.ProvisionedSchool) -> str:
    return f"{provisioned.school.slug}.example.com"


def test_an_invitation_is_visible_only_to_its_own_school(django_tx: None) -> None:
    """TEN-038: row-level security hides School A's invitation from School B's connection."""
    school_a = _provision("A", "a-owner@example.com")
    school_b = _provision("B", "b-owner@example.com")
    with tenant_scope(school_a.school.id):
        assert OwnerInvitation.objects.filter(id=school_a.invitation.id).count() == 1
    with tenant_scope(school_b.school.id):
        assert OwnerInvitation.objects.filter(id=school_a.invitation.id).count() == 0


def test_a_bootstrap_cannot_be_opened_on_another_schools_host(django_tx: None) -> None:
    """TEN-038: the host decides the school, so School A's token on School B's origin is refused."""
    school_a = _provision("A", "a-owner@example.com")
    school_b = _provision("B", "b-owner@example.com")
    with pytest.raises(NotFoundError) as failure:
        bootstrap.open_bootstrap(
            host=_host(school_b),
            invitation_token=school_a.token,
            now=NOW,
            limiter=InMemoryRateLimiter(),
            keys=KEYS,
        )
    assert str(failure.value) == INVALID


def test_a_live_bootstrap_cannot_advance_on_another_schools_host(django_tx: None) -> None:
    """TEN-038: a bootstrap opened for A is meaningless on B's origin."""
    school_a = _provision("A", "a-owner@example.com")
    school_b = _provision("B", "b-owner@example.com")
    limiter = InMemoryRateLimiter()
    opened = bootstrap.open_bootstrap(
        host=_host(school_a),
        invitation_token=school_a.token,
        now=NOW,
        limiter=limiter,
        keys=KEYS,
    )
    with pytest.raises(NotFoundError):
        bootstrap.request_email_verification(
            host=_host(school_b),
            bootstrap_token=opened.token,
            now=NOW,
            limiter=limiter,
            keys=KEYS,
        )


def test_acceptance_on_another_schools_host_creates_nothing(django_tx: None) -> None:
    """TEN-038: a cross-tenant acceptance is refused and leaves School B with no membership."""
    school_a = _provision("A", "a-owner@example.com")
    school_b = _provision("B", "b-owner@example.com")
    opened = bootstrap.open_bootstrap(
        host=_host(school_a),
        invitation_token=school_a.token,
        now=NOW,
        limiter=InMemoryRateLimiter(),
        keys=KEYS,
    )
    with pytest.raises(NotFoundError):
        bootstrap.accept_owner_bootstrap(
            host=_host(school_b), bootstrap_token=opened.token, now=NOW
        )
    with tenant_scope(school_b.school.id):
        assert SchoolMembership.objects.filter(school_id=school_b.school.id).count() == 0


def test_bootstrap_rows_are_invisible_to_another_school(django_tx: None) -> None:
    """TEN-038: the bootstrap row itself is tenant-isolated, not just its application scoping."""
    school_a = _provision("A", "a-owner@example.com")
    school_b = _provision("B", "b-owner@example.com")
    opened = bootstrap.open_bootstrap(
        host=_host(school_a),
        invitation_token=school_a.token,
        now=NOW,
        limiter=InMemoryRateLimiter(),
        keys=KEYS,
    )
    with tenant_scope(school_a.school.id):
        assert OwnerBootstrapSession.objects.filter(id=opened.bootstrap.id).count() == 1
    with tenant_scope(school_b.school.id):
        assert OwnerBootstrapSession.objects.filter(id=opened.bootstrap.id).count() == 0


def test_the_bootstrap_cookie_is_distinct_from_the_tenant_session_cookie() -> None:
    """TEN-038, SEC-066: the bootstrap travels on its own cookie name, never the tenant session."""
    from platform_core.identity.middleware import tenant_cookie_name

    assert bootstrap_cookie_name() != tenant_cookie_name()
