"""Activation-code redemption is authorized, gated and authorization-neutral.

PRM-001  - every state-changing endpoint refuses an unauthenticated request.
PRM-056  - a sensitive permission cannot be exercised without enrolled MFA.
PRM-057  - a step-up operation is refused without fresh step-up.
PRM-075  - authority comes from an active membership plus registered codenames, never a flag or a code.
PRM-077  - redeeming a School Activation Code is authorization-neutral.
PRM-048  - a platform principal acquires no tenant authority.

These exercise the real policy path: authorization runs before any code row is read, so a caller
without the authority cannot tell a real code from a missing one.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from uuid import UUID, uuid4

import pytest
from django.test import Client, override_settings

from control_plane.subscriptions import services as subscriptions
from control_plane.subscriptions.models import Plan, SubscriptionActivationCode
from domains.organization import services
from platform_core.authorization.models import RoleAssignment
from platform_core.authorization.policies import Principal
from platform_core.common.errors import ForbiddenError, NotFoundError
from platform_core.identity.models import PlatformPrincipal, SchoolMembership
from platform_core.identity.rate_limits import InMemoryRateLimiter, RateLimitKey
from platform_core.tenancy.models import School
from tests.organization.support import (
    NOW,
    STEP_UP,
    make_school,
    make_user,
    member,
    platform_actor,
    tenant_actor,
    tenant_scope,
)

PROVISION = "platform.provision_tenant"
COMPLETE = "organization.complete_onboarding"
OTHER_PLATFORM = "platform.view_tenant_directory"
UNKNOWN_CODE = "AAAA-BBBB-CCCC-DDDD-EEEE"


def _code_for(school: School) -> tuple[str, SubscriptionActivationCode]:
    plan = Plan.objects.create(
        name="Standard",
        code=f"std-{uuid4().hex[:8]}",
        unit_price_minor=100_000,
        currency="NGN",
        billing_period_days=365,
    )
    officer, _ = platform_actor(PROVISION)
    subscription = subscriptions.create_subscription(
        officer,
        school_id=school.id,
        plan_id=plan.id,
        licensed_quantity=1,
        requires_prepayment=False,
        now=NOW,
    )
    return subscriptions.generate_activation_code(officer, subscription_id=subscription.id, now=NOW)


def _redeem(principal: Principal, school_id: UUID, code: str) -> services.ActivationOutcome:
    with tenant_scope(school_id):
        return services.redeem_school_activation(
            principal,
            code=code,
            redeem=subscriptions.redeem_activation_code,
            limiter=InMemoryRateLimiter(),
            keys=RateLimitKey("tenant"),
            now=NOW,
        )


def _actor(
    school_id: UUID,
    codenames: tuple[str, ...],
    *,
    mfa: bool = True,
    step_up: datetime | None = STEP_UP,
    with_membership: bool = True,
) -> Principal:
    user = make_user()
    membership = member(user, school_id) if with_membership else None
    return tenant_actor(
        user, school_id, frozenset(codenames), membership=membership, mfa=mfa, step_up=step_up
    )


def test_activation_refuses_a_principal_without_the_codename(django_tx: None) -> None:
    """PRM-075: holding some other permission does not redeem a code."""
    school = make_school(f"no-perm-{uuid4().hex[:8]}")
    _code_for(school)
    principal = _actor(school.id, ("organization.view_school_profile",))
    with pytest.raises(ForbiddenError):
        _redeem(principal, school.id, UNKNOWN_CODE)
    assert School.objects.get(id=school.id).status == School.Status.PROVISIONED


def test_activation_refuses_a_missing_or_inactive_membership(django_tx: None) -> None:
    """PRM-075: the codename alone is not authority; an active membership is required."""
    school = make_school(f"no-mem-{uuid4().hex[:8]}")
    no_membership = _actor(school.id, (COMPLETE,), with_membership=False)
    with pytest.raises(ForbiddenError):
        _redeem(no_membership, school.id, UNKNOWN_CODE)

    user = make_user()
    inactive = member(user, school.id, status=SchoolMembership.Status.INACTIVE)
    principal = tenant_actor(
        user, school.id, frozenset({COMPLETE}), membership=inactive, step_up=STEP_UP
    )
    with pytest.raises(ForbiddenError):
        _redeem(principal, school.id, UNKNOWN_CODE)


def test_activation_refuses_without_mfa(django_tx: None) -> None:
    """PRM-056: the sensitive codename cannot be exercised on a session without a factor.

    The same principal with a factor clears authorization and reaches the code lookup, so MFA is the
    only layer that changed.
    """
    school = make_school(f"mfa-{uuid4().hex[:8]}")
    _code_for(school)
    without = _actor(school.id, (COMPLETE,), mfa=False)
    with pytest.raises(ForbiddenError):
        _redeem(without, school.id, UNKNOWN_CODE)

    with_factor = _actor(school.id, (COMPLETE,), mfa=True)
    with pytest.raises(NotFoundError):
        _redeem(with_factor, school.id, UNKNOWN_CODE)


def test_activation_refuses_a_stale_step_up(django_tx: None) -> None:
    """PRM-057: a step-up permission needs fresh proof, per its configured maximum age."""
    school = make_school(f"step-{uuid4().hex[:8]}")
    _code_for(school)
    stale = _actor(school.id, (COMPLETE,), step_up=NOW - timedelta(minutes=10))
    with pytest.raises(ForbiddenError):
        _redeem(stale, school.id, UNKNOWN_CODE)

    fresh = _actor(school.id, (COMPLETE,), step_up=STEP_UP)
    with pytest.raises(NotFoundError):
        _redeem(fresh, school.id, UNKNOWN_CODE)


def test_a_platform_principal_is_refused_the_tenant_activation(django_tx: None) -> None:
    """PRM-048: platform authority is not tenant authority, even when it is presented here."""
    school = make_school(f"plane-{uuid4().hex[:8]}")
    _code_for(school)
    actor, _ = platform_actor(OTHER_PLATFORM)
    with pytest.raises(ForbiddenError):
        _redeem(actor, school.id, UNKNOWN_CODE)
    assert School.objects.get(id=school.id).status == School.Status.PROVISIONED


def test_redeeming_a_code_confers_no_authority(django_tx: None) -> None:
    """PRM-077: the transition creates no membership, role assignment or platform standing."""
    school = make_school(f"neutral-{uuid4().hex[:8]}")
    plaintext, row = _code_for(school)
    principal = _actor(school.id, (COMPLETE,))

    with tenant_scope(school.id):
        members_before = SchoolMembership.objects.filter(school_id=school.id).count()
    assignments_before = RoleAssignment.objects.count()
    platform_before = PlatformPrincipal.objects.count()

    outcome = _redeem(principal, school.id, plaintext)

    assert outcome.school.status == School.Status.ONBOARDING
    with tenant_scope(school.id):
        members_after = SchoolMembership.objects.filter(school_id=school.id).count()
    assert members_after == members_before
    assert RoleAssignment.objects.count() == assignments_before
    assert PlatformPrincipal.objects.count() == platform_before
    row.refresh_from_db()
    assert row.status == SubscriptionActivationCode.Status.REDEEMED
    assert not hasattr(outcome, "permissions")


@override_settings(ALLOWED_HOSTS=["testserver"])
def test_the_tenant_activation_endpoints_refuse_an_unauthenticated_request(django_tx: None) -> None:
    """PRM-001: the routes are tenant-required by default and fail closed without a principal."""
    client = Client()
    assert (
        client.get("/api/v1/organization/activation", SERVER_NAME="testserver").status_code == 401
    )
    assert client.get("/api/v1/organization/profile", SERVER_NAME="testserver").status_code == 401
    assert (
        client.post(
            "/api/v1/organization/activation",
            data=json.dumps({"code": UNKNOWN_CODE}),
            content_type="application/json",
            SERVER_NAME="testserver",
        ).status_code
        == 401
    )


def test_an_unknown_code_is_the_same_generic_refusal(django_tx: None) -> None:
    """An authorized caller receives the same generic not-found for a code that does not exist.

    The refusal carries no detail, so the shape of the error cannot be used as an existence oracle.
    """
    school = make_school(f"oracle-{uuid4().hex[:8]}")
    _code_for(school)
    principal = _actor(school.id, (COMPLETE,))
    with pytest.raises(NotFoundError):
        _redeem(principal, school.id, UNKNOWN_CODE)
    assert School.objects.get(id=school.id).status == School.Status.PROVISIONED
