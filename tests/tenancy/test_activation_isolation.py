"""Cross-tenant isolation for activation-code redemption.

    TEN-001  - a user of School A receives nothing for a School B object.
    TEN-038  - a provisioning credential is bound to exactly one school and cannot be redeemed for
               another.

The school a code is redeemed against is the server-resolved bound tenant, never a request field, and
the redemption is bound to that school through ``expected_school_id``. These tests drive the real
service and policy path.
"""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest

from control_plane.subscriptions import services as subscriptions
from control_plane.subscriptions.models import Plan, SubscriptionActivationCode
from domains.organization import services
from platform_core.common.errors import NotFoundError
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


def _actor(school_id: UUID):
    user = make_user()
    membership = member(user, school_id)
    return tenant_actor(
        user, school_id, frozenset({COMPLETE}), membership=membership, step_up=STEP_UP
    )


def test_a_code_for_one_school_cannot_activate_another(django_tx: None) -> None:
    """TEN-038: a code issued for School A is refused while School B is the bound tenant."""
    school_a = make_school(f"code-a-{uuid4().hex[:8]}")
    school_b = make_school(f"code-b-{uuid4().hex[:8]}")
    plaintext, row = _code_for(school_a)
    principal = _actor(school_b.id)

    with tenant_scope(school_b.id), pytest.raises(NotFoundError):
        services.redeem_school_activation(
            principal,
            code=plaintext,
            redeem=subscriptions.redeem_activation_code,
            limiter=InMemoryRateLimiter(),
            keys=RateLimitKey("tenant"),
            now=NOW,
        )

    row.refresh_from_db()
    assert row.status == SubscriptionActivationCode.Status.ISSUED
    assert School.objects.get(id=school_a.id).status == School.Status.PROVISIONED
    assert School.objects.get(id=school_b.id).status == School.Status.PROVISIONED


def test_activating_one_school_leaves_the_other_untouched(django_tx: None) -> None:
    """TEN-001: redemption moves the bound school only; the other school is byte-identical."""
    school_a = make_school(f"iso-a-{uuid4().hex[:8]}")
    school_b = make_school(f"iso-b-{uuid4().hex[:8]}")
    before_b = School.objects.get(id=school_b.id).status
    plaintext, _row = _code_for(school_a)
    principal = _actor(school_a.id)

    with tenant_scope(school_a.id):
        outcome = services.redeem_school_activation(
            principal,
            code=plaintext,
            redeem=subscriptions.redeem_activation_code,
            limiter=InMemoryRateLimiter(),
            keys=RateLimitKey("tenant"),
            now=NOW,
        )

    assert outcome.school.status == School.Status.ONBOARDING
    assert School.objects.get(id=school_a.id).status == School.Status.ONBOARDING
    assert School.objects.get(id=school_b.id).status == before_b
