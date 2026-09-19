"""Organization-domain activation, identity and branding behaviour.

These are the domain's own surface tests. They are not in a protected directory and carry no register
id; the register-bearing evidence for the same code lives in ``tests/authorization``, ``tests/tenancy``
and ``tests/security``.
"""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest

from control_plane.subscriptions import services as subscriptions
from control_plane.subscriptions.models import (
    Plan,
    Subscription,
    SubscriptionActivationCode,
)
from domains.organization import events, services
from platform_core.authorization.policies import Principal
from platform_core.common.errors import ConflictError, NotFoundError, RateLimitedError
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
VIEW = "organization.view_school_profile"
CONFIGURE = "organization.configure_school"
MANAGE_BRANDING = "organization.manage_branding"


def _subscription(school: School) -> tuple[Principal, Subscription]:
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
    return officer, subscription


def _issue(
    officer: Principal, subscription: Subscription
) -> tuple[str, SubscriptionActivationCode]:
    plaintext, row = subscriptions.generate_activation_code(
        officer, subscription_id=subscription.id, now=NOW
    )
    return plaintext, row


def _activation_principal(school_id: UUID, codenames: tuple[str, ...] = (COMPLETE,)):
    user = make_user()
    membership = member(user, school_id)
    return tenant_actor(
        user, school_id, frozenset(codenames), membership=membership, step_up=STEP_UP
    )


def _redeem(principal, school_id: UUID, code: str, *, limiter=None, events_sink=None):
    with tenant_scope(school_id):
        return services.redeem_school_activation(
            principal,
            code=code,
            redeem=subscriptions.redeem_activation_code,
            limiter=limiter or InMemoryRateLimiter(),
            keys=RateLimitKey("tenant"),
            now=NOW,
            events_sink=events_sink,
        )


def test_activation_moves_a_provisioned_school_into_onboarding(django_tx: None) -> None:
    """The canonical transition for the first stage: Provisioned -> Onboarding."""
    school = make_school(f"act-{uuid4().hex[:8]}")
    officer, subscription = _subscription(school)
    plaintext, row = _issue(officer, subscription)
    principal = _activation_principal(school.id)
    recorded: list[events.SecurityEvent] = []

    outcome = _redeem(principal, school.id, plaintext, events_sink=recorded.append)

    assert outcome.school.status == School.Status.ONBOARDING
    assert outcome.already_onboarded is False
    assert School.objects.get(id=school.id).status == School.Status.ONBOARDING
    assert [event.action for event in recorded] == [events.ACTIVATION_REDEEMED]
    with tenant_scope(school.id):
        row.refresh_from_db()
    assert row.status == SubscriptionActivationCode.Status.REDEEMED


def test_a_retried_redemption_does_not_consume_a_second_code(django_tx: None) -> None:
    """A lost response is recovered from durable state; a second code is left untouched."""
    school = make_school(f"retry-{uuid4().hex[:8]}")
    officer, subscription = _subscription(school)
    first, first_row = _issue(officer, subscription)
    second, second_row = _issue(officer, subscription)
    principal = _activation_principal(school.id)

    first_outcome = _redeem(principal, school.id, first)
    retry = _redeem(principal, school.id, second)

    assert first_outcome.already_onboarded is False
    assert retry.already_onboarded is True
    assert retry.school.status == School.Status.ONBOARDING
    first_row.refresh_from_db()
    second_row.refresh_from_db()
    assert first_row.status == SubscriptionActivationCode.Status.REDEEMED
    assert second_row.status == SubscriptionActivationCode.Status.ISSUED


def test_activation_view_reads_the_state_without_redeeming(django_tx: None) -> None:
    """The durable read is what makes a retry safe: it never touches a code."""
    school = make_school(f"viewact-{uuid4().hex[:8]}")
    principal = _activation_principal(school.id, (COMPLETE, VIEW))
    officer, subscription = _subscription(school)
    plaintext, row = _issue(officer, subscription)

    with tenant_scope(school.id):
        before = services.activation_view(principal, now=NOW)
        assert (before.onboarding, before.active, before.can_redeem) == (False, False, True)
        services.redeem_school_activation(
            principal,
            code=plaintext,
            redeem=subscriptions.redeem_activation_code,
            limiter=InMemoryRateLimiter(),
            keys=RateLimitKey("tenant"),
            now=NOW,
        )
        after = services.activation_view(principal, now=NOW)

    row.refresh_from_db()
    assert row.status == SubscriptionActivationCode.Status.REDEEMED
    assert (after.onboarding, after.active, after.can_redeem) == (True, False, False)


@pytest.mark.parametrize("illegal", ["active", "past_due", "suspended", "cancelled"])
def test_activation_refuses_a_school_that_left_the_path(django_tx: None, illegal: str) -> None:
    """Active is idempotent; past-due, suspended and cancelled are refused, not reactivated."""
    school = make_school(f"act-{illegal}-{uuid4().hex[:8]}", status=illegal)
    officer, subscription = _subscription(school)
    plaintext, row = _issue(officer, subscription)
    principal = _activation_principal(school.id)

    if illegal == "active":
        outcome = _redeem(principal, school.id, plaintext)
        assert outcome.already_onboarded is True
        assert outcome.school.status == School.Status.ACTIVE
        row.refresh_from_db()
        assert row.status == SubscriptionActivationCode.Status.ISSUED
        return

    with tenant_scope(school.id), pytest.raises(ConflictError):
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


def test_activation_refuses_a_code_bound_to_another_school(django_tx: None) -> None:
    """The server-derived school is the only school a code can be redeemed against."""
    issuer = make_school(f"issuer-{uuid4().hex[:8]}")
    other = make_school(f"other-{uuid4().hex[:8]}")
    officer, subscription = _subscription(issuer)
    plaintext, row = _issue(officer, subscription)
    principal = _activation_principal(other.id)

    with tenant_scope(other.id), pytest.raises(NotFoundError):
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
    assert School.objects.get(id=other.id).status == School.Status.PROVISIONED


def test_activation_attempts_are_bounded_per_school_and_account(django_tx: None) -> None:
    """Repeated invalid codes exhaust the activation surface with its own bounded counter."""
    school = make_school(f"limit-{uuid4().hex[:8]}")
    principal = _activation_principal(school.id)
    limiter = InMemoryRateLimiter()
    unknown = "AAAA-BBBB-CCCC-DDDD-EEEE"

    for _ in range(5):
        with tenant_scope(school.id), pytest.raises(NotFoundError):
            services.redeem_school_activation(
                principal,
                code=unknown,
                redeem=subscriptions.redeem_activation_code,
                limiter=limiter,
                keys=RateLimitKey("tenant"),
                now=NOW,
            )
    with tenant_scope(school.id), pytest.raises(RateLimitedError):
        services.redeem_school_activation(
            principal,
            code=unknown,
            redeem=subscriptions.redeem_activation_code,
            limiter=limiter,
            keys=RateLimitKey("tenant"),
            now=NOW,
        )


# --------------------------------------------------------------------------------------------------
# Identity and branding validation at the persistence boundary
# --------------------------------------------------------------------------------------------------


def test_an_empty_official_name_is_refused(django_tx: None) -> None:
    """School.name is required; whitespace is not a name."""
    school = make_school(f"name-{uuid4().hex[:8]}")
    principal = _activation_principal(school.id, (CONFIGURE,))
    with tenant_scope(school.id), pytest.raises(ConflictError):
        services.configure_school(principal, now=NOW, name="   ")
    assert School.objects.get(id=school.id).name.startswith("School ")


def test_official_phone_is_validated_as_contact_data(django_tx: None) -> None:
    """A phone is stored as dialable contact data and is never treated as an authentication factor."""
    school = make_school(f"phone-{uuid4().hex[:8]}")
    principal = _activation_principal(school.id, (CONFIGURE,))
    with tenant_scope(school.id):
        updated = services.configure_school(
            principal, now=NOW, official_phone="+234 (0) 800 000 0000"
        )
        assert updated.official_phone == "+234 (0) 800 000 0000"
    for bad in ("not a phone", "abcdef"):
        with tenant_scope(school.id), pytest.raises(ConflictError):
            services.configure_school(principal, now=NOW, official_phone=bad)


def test_official_website_only_accepts_an_absolute_http_url(django_tx: None) -> None:
    """A scheme such as javascript: or data: is refused rather than stored for a browser to replay."""
    school = make_school(f"site-{uuid4().hex[:8]}")
    principal = _activation_principal(school.id, (CONFIGURE,))
    with tenant_scope(school.id):
        updated = services.configure_school(
            principal, now=NOW, official_website="https://school.example.com"
        )
        assert updated.official_website == "https://school.example.com"
    for bad in ("javascript:alert(1)", "data:text/html,x", "/relative", "school.example.com"):
        with tenant_scope(school.id), pytest.raises(ConflictError):
            services.configure_school(principal, now=NOW, official_website=bad)


def test_changing_the_name_still_cannot_move_the_slug(django_tx: None) -> None:
    """The canonical name is free to change; tenant-resolution identity is not a parameter."""
    school = make_school(f"slug-{uuid4().hex[:8]}")
    slug = school.slug
    principal = _activation_principal(school.id, (CONFIGURE,))
    with tenant_scope(school.id):
        updated = services.configure_school(principal, now=NOW, name="Renamed Official")
    assert updated.name == "Renamed Official"
    assert updated.slug == slug


def test_mission_and_motto_are_independent_optional_identity_fields(django_tx: None) -> None:
    """Neither, motto only, mission only, or both are all valid combinations.

    The mission lives on ``School`` and the motto on ``SchoolBrand``; setting or clearing one never
    touches the other, and an empty mission clears it rather than storing whitespace.
    """
    school = make_school(f"identity-{uuid4().hex[:8]}")
    principal = _activation_principal(school.id, (CONFIGURE, MANAGE_BRANDING))
    with tenant_scope(school.id):
        # Neither supplied: both are optional and default to the empty string.
        assert School.objects.get(id=school.id).mission_statement == ""

        # Motto only.
        brand = services.manage_branding(principal, now=NOW, motto="  Learn and grow  ")
        assert brand.motto == "Learn and grow"
        assert School.objects.get(id=school.id).mission_statement == ""

        # Mission only.
        updated = services.configure_school(principal, now=NOW, mission_statement="  To serve  ")
        assert updated.mission_statement == "To serve"
        assert services.manage_branding(principal, now=NOW).motto == "Learn and grow"

        # Both, then clearing the mission leaves the motto intact.
        brand = services.manage_branding(principal, now=NOW, motto="Motto text")
        updated = services.configure_school(principal, now=NOW, mission_statement="Mission text")
        assert (updated.mission_statement, brand.motto) == ("Mission text", "Motto text")
        cleared = services.configure_school(principal, now=NOW, mission_statement="   ")
        assert cleared.mission_statement == ""
        assert services.manage_branding(principal, now=NOW).motto == "Motto text"


def test_the_mission_statement_is_bounded_server_side(django_tx: None) -> None:
    """A client cannot bypass the form's limit: the service refuses more than 2000 characters.

    The boundary is inclusive (2000 is accepted after trimming) and the check runs on the trimmed value,
    so padding whitespace cannot make an otherwise valid statement fail.
    """
    school = make_school(f"mission-{uuid4().hex[:8]}")
    principal = _activation_principal(school.id, (CONFIGURE,))
    with tenant_scope(school.id):
        updated = services.configure_school(principal, now=NOW, mission_statement="x" * 2000)
        assert len(updated.mission_statement) == 2000
        # Padding is trimmed before the bound is applied.
        padded = services.configure_school(
            principal, now=NOW, mission_statement="  " + "y" * 2000 + "  "
        )
        assert padded.mission_statement == "y" * 2000
        with pytest.raises(ConflictError):
            services.configure_school(principal, now=NOW, mission_statement="z" * 2001)
        # The rejected write is atomic: the stored value is still the last accepted one.
        assert School.objects.get(id=school.id).mission_statement == "y" * 2000
