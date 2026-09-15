"""Owner-invitation token security: SEC-065.

SEC-065: an owner-invitation token is stored only as a keyed digest, is single-use, expiring and
revocable, and refuses replay, wrong-recipient and post-revocation use with a non-disclosing response;
issuance, acceptance, refusal and revocation produce security events.

The durable-sink half of SEC-065 stays PENDING: the append-only audit kernel (ADR-0007) is not
installed, so these tests prove the single emission point and the actor/reason persisted on the row,
not a durable event stream.
"""

from __future__ import annotations

import hashlib
from datetime import timedelta
from uuid import uuid4

import pytest

from domains.organization import events, services
from domains.organization.models import OwnerInvitation
from domains.organization.tokens import invitation_token_digest
from platform_core.common.errors import ConflictError, NotFoundError
from tests.organization.support import (
    NOW,
    grant_role,
    make_user,
    member,
    permissions_for,
    platform_actor,
    tenant_actor,
    tenant_scope,
)

PROVISION = "platform.provision_tenant"
ONBOARD = "organization.complete_onboarding"
INVALID = "invitation is invalid"


def _provision(
    *,
    recipient: str = "owner@example.com",
    expires_in: timedelta = timedelta(days=7),
    sink: object = None,
) -> services.ProvisionedSchool:
    actor, _ = platform_actor(PROVISION)
    return services.provision_school_with_owner_invitation(
        actor,
        name="School",
        slug=f"sec-{uuid4().hex[:10]}",
        recipient_email=recipient,
        reason="initial provisioning",
        now=NOW,
        expires_in=expires_in,
        events_sink=sink,  # type: ignore[arg-type]
    )


def test_the_plaintext_token_is_never_stored(django_tx: None) -> None:
    """SEC-065: the database holds a keyed digest; the plaintext exists only in the return value."""
    first = _provision()
    second = _provision()
    assert first.token != second.token

    row = first.invitation
    assert row.token_hash == invitation_token_digest(first.token)
    assert row.token_hash != hashlib.sha256(first.token.encode()).hexdigest()
    assert len(row.token_hash) == 64
    assert first.token not in row.token_hash


def test_acceptance_is_single_use(django_tx: None) -> None:
    """SEC-065: after acceptance the same token cannot be verified or accepted again."""
    provisioned = _provision()
    user = make_user("owner@example.com")
    principal = tenant_actor(user, provisioned.school.id, frozenset())
    with tenant_scope(provisioned.school.id):
        services.accept_owner_invitation(principal, token=provisioned.token, now=NOW)
        with pytest.raises(NotFoundError):
            services.accept_owner_invitation(principal, token=provisioned.token, now=NOW)
        with pytest.raises(NotFoundError):
            services.verify_owner_invitation(principal, token=provisioned.token, now=NOW)


def test_an_expired_invitation_is_refused(django_tx: None) -> None:
    """SEC-065: an invitation whose expiry has passed authorizes nothing."""
    provisioned = _provision(expires_in=timedelta(seconds=0))
    user = make_user("owner@example.com")
    principal = tenant_actor(user, provisioned.school.id, frozenset())
    with tenant_scope(provisioned.school.id):
        with pytest.raises(NotFoundError) as failure:
            services.verify_owner_invitation(principal, token=provisioned.token, now=NOW)
        assert str(failure.value) == INVALID
        with pytest.raises(NotFoundError):
            services.accept_owner_invitation(principal, token=provisioned.token, now=NOW)


def test_a_revoked_invitation_is_refused(django_tx: None) -> None:
    """SEC-065: revocation is terminal, and the row keeps the typed reason."""
    provisioned = _provision()
    officer, _ = platform_actor(PROVISION)
    services.revoke_owner_invitation(
        officer,
        school_id=provisioned.school.id,
        invitation_id=provisioned.invitation.id,
        reason="issued in error",
        now=NOW,
    )
    user = make_user("owner@example.com")
    principal = tenant_actor(user, provisioned.school.id, frozenset())
    with tenant_scope(provisioned.school.id):
        with pytest.raises(NotFoundError):
            services.verify_owner_invitation(principal, token=provisioned.token, now=NOW)
        provisioned.invitation.refresh_from_db()
        assert provisioned.invitation.status == provisioned.invitation.Status.REVOKED
        assert provisioned.invitation.revoked_reason == "issued in error"


def test_a_wrong_recipient_is_refused_without_disclosure(django_tx: None) -> None:
    """SEC-065: a wrong recipient and an unknown token are indistinguishable to the caller."""
    provisioned = _provision(recipient="owner@example.com")
    intruder = make_user("intruder@example.com")
    principal = tenant_actor(intruder, provisioned.school.id, frozenset())
    bogus_reference = "not-a-real-reference"
    with tenant_scope(provisioned.school.id):
        with pytest.raises(NotFoundError) as wrong:
            services.verify_owner_invitation(principal, token=provisioned.token, now=NOW)
        with pytest.raises(NotFoundError) as unknown:
            services.verify_owner_invitation(principal, token=bogus_reference, now=NOW)
    assert str(wrong.value) == str(unknown.value) == INVALID


def test_reissue_supersedes_and_retires_the_old_token(django_tx: None) -> None:
    """SEC-065: reissue produces a new single-use secret and retires the previous one."""
    provisioned = _provision()
    officer, _ = platform_actor(PROVISION)
    reissued = services.reissue_owner_invitation(
        officer,
        school_id=provisioned.school.id,
        recipient_email="owner@example.com",
        reason="recipient reported a lost link",
        now=NOW,
    )
    assert reissued.token != provisioned.token
    with tenant_scope(provisioned.school.id):
        provisioned.invitation.refresh_from_db()
        assert provisioned.invitation.status == provisioned.invitation.Status.SUPERSEDED

    user = make_user("owner@example.com")
    principal = tenant_actor(user, provisioned.school.id, frozenset())
    with tenant_scope(provisioned.school.id):
        with pytest.raises(NotFoundError):
            services.verify_owner_invitation(principal, token=provisioned.token, now=NOW)
        assert (
            services.verify_owner_invitation(principal, token=reissued.token, now=NOW).id
            == reissued.invitation.id
        )


def test_reissue_leaves_exactly_one_pending_invitation(django_tx: None) -> None:
    """SEC-065: reissue supersedes, never duplicates, the pending invitation and keeps the history."""
    provisioned = _provision()
    officer, _ = platform_actor(PROVISION)
    for attempt in ("first recovery", "second recovery"):
        services.reissue_owner_invitation(
            officer,
            school_id=provisioned.school.id,
            recipient_email="owner@example.com",
            reason=attempt,
            now=NOW,
        )
    with tenant_scope(provisioned.school.id):
        statuses = list(
            OwnerInvitation.objects.filter(school_id=provisioned.school.id).values_list(
                "status", flat=True
            )
        )
    assert statuses.count("pending") == 1
    assert statuses.count("superseded") == 2


def test_revoking_a_non_pending_invitation_is_refused(django_tx: None) -> None:
    """A non-pending invitation is history, not revocable, and carries no status change."""
    provisioned = _provision()
    user = make_user("owner@example.com")
    principal = tenant_actor(user, provisioned.school.id, frozenset())
    with tenant_scope(provisioned.school.id):
        services.accept_owner_invitation(principal, token=provisioned.token, now=NOW)
    officer, _ = platform_actor(PROVISION)
    with pytest.raises(ConflictError):
        services.revoke_owner_invitation(
            officer,
            school_id=provisioned.school.id,
            invitation_id=provisioned.invitation.id,
            reason="too late",
            now=NOW,
        )


def test_every_lifecycle_state_emits_a_security_event(django_tx: None) -> None:
    """SEC-065: issuance, refusal, acceptance and revocation each emit one event through the sink."""
    recorded: list[events.SecurityEvent] = []
    sink = recorded.append

    provisioned = _provision(sink=sink)
    assert recorded[-1].action == events.ISSUED

    other = _provision(recipient="other@example.com")
    intruder = make_user("intruder@example.com")
    principal = tenant_actor(intruder, other.school.id, frozenset())
    with tenant_scope(other.school.id), pytest.raises(NotFoundError):
        services.verify_owner_invitation(principal, token=other.token, now=NOW, events_sink=sink)
    assert recorded[-1].action == events.REFUSED

    user = make_user("owner@example.com")
    owner = tenant_actor(user, provisioned.school.id, frozenset())
    with tenant_scope(provisioned.school.id):
        services.accept_owner_invitation(owner, token=provisioned.token, now=NOW, events_sink=sink)
    assert recorded[-1].action == events.ACCEPTED

    third = _provision()
    officer, _ = platform_actor(PROVISION)
    services.revoke_owner_invitation(
        officer,
        school_id=third.school.id,
        invitation_id=third.invitation.id,
        reason="revoked for test",
        now=NOW,
        events_sink=sink,
    )
    assert recorded[-1].action == events.REVOKED
    assert {event.action for event in recorded} >= {
        events.ISSUED,
        events.REFUSED,
        events.ACCEPTED,
        events.REVOKED,
    }


def test_onboarding_emits_a_security_event(django_tx: None) -> None:
    """ONBOARDED is emitted once when a school is moved out of onboarding."""
    provisioned = _provision()
    user = make_user()
    membership = member(user, provisioned.school.id)
    grant_role(membership, (ONBOARD,), name="Onboarders")
    principal = tenant_actor(
        user, provisioned.school.id, permissions_for(membership), membership=membership
    )
    recorded: list[events.SecurityEvent] = []
    with tenant_scope(provisioned.school.id):
        services.complete_onboarding(principal, now=NOW, events_sink=recorded.append)
    assert recorded[-1].action == events.ONBOARDED
