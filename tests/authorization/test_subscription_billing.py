"""Control-plane subscription authority, money integrity and activation-code single-use.

These tests are accountable to the platform-authority clauses they exercise:

    PRM-003  - a principal lacking the required codename is refused.
    PRM-047  - a tenant user cannot become a platform administrator by an attribute change.
    PRM-048  - no tenant role references a ``platform.*`` permission, and a tenant principal cannot
               reach the control plane even if one were assembled.
    PRM-061  - a tenant session cannot act on the platform plane, and the reverse.

They also carry the Prompt-7 integrity obligations that have no register row yet: verification is
separate authority from recording (PD-052); an unverified payment activates nothing and authorises
no code; re-verification is idempotent; a reference cannot be reused for a different amount; and a
code redeems exactly once.
"""

from __future__ import annotations

import json
import threading
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from django.db import IntegrityError, close_old_connections, transaction
from django.test import Client

from control_plane.subscriptions import services
from control_plane.subscriptions.models import (
    Plan,
    PricingModel,
    SaaSInvoice,
    SaaSPayment,
    Subscription,
    SubscriptionActivationCode,
    SubscriptionPeriod,
)
from platform_core.authorization.policies import Principal
from platform_core.common.errors import ConflictError, ForbiddenError, NotFoundError
from platform_core.identity.authentication import build_tenant_session
from platform_core.identity.models import PlatformPrincipal, PlatformSession, User
from platform_core.tenancy.context import TenantContext
from platform_core.tenancy.models import School

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
STEP_UP = NOW - timedelta(minutes=1)

RECORD = "platform.record_subscription_payment"
VERIFY = "platform.verify_subscription_payment"
REVERSE = "platform.reverse_subscription_payment"
PROVISION = "platform.provision_tenant"

_UNUSABLE = "--"
_UNIT_PRICE = 100_000


def _platform_principal(email: str) -> PlatformPrincipal:
    return PlatformPrincipal.objects.create(email=email, password_hash=_UNUSABLE)


def _platform_actor(
    permission: str, *, email: str | None = None, mfa: bool = True, step_up: object = STEP_UP
) -> tuple[Principal, PlatformPrincipal]:
    address = email or f"{permission.rsplit('.', 1)[-1]}-{uuid4().hex[:10]}@example.com"
    actor = _platform_principal(address)
    principal = Principal(
        user=None,
        platform_principal=actor,
        membership=None,
        tenant=TenantContext(school_id=None, is_platform=True),
        authenticated=True,
        mfa_satisfied=mfa,
        step_up_at=step_up,  # type: ignore[arg-type]
        permissions=frozenset({permission}),
    )
    return principal, actor


def _tenant_principal(school: School, *, permissions: frozenset[str] = frozenset()) -> Principal:
    user = User.objects.create(email=f"user-{school.slug}@example.com", password_hash=_UNUSABLE)
    return Principal(
        user=user,
        platform_principal=None,
        membership=None,
        tenant=TenantContext(school_id=school.id, is_platform=False),
        authenticated=True,
        mfa_satisfied=True,
        step_up_at=STEP_UP,
        permissions=permissions,
    )


def _school(slug: str) -> School:
    return School.objects.create(name=f"School {slug}", slug=slug, status=School.Status.ACTIVE)


def _plan(*, pricing_model: str = PricingModel.PER_STUDENT, price: int = _UNIT_PRICE) -> Plan:
    return Plan.objects.create(
        name="Standard",
        code=f"std-{pricing_model}-{price}",
        pricing_model=pricing_model,
        unit_price_minor=price,
        currency="NGN",
        billing_period_days=365,
    )


def _subscription(
    *,
    school: School,
    plan: Plan,
    licensed_quantity: int = 10,
    requires_prepayment: bool = True,
    actors: list[PlatformPrincipal] | None = None,
) -> Subscription:
    principal, actor = _platform_actor(PROVISION)
    if actors is not None:
        actors.append(actor)
    return services.create_subscription(
        principal,
        school_id=school.id,
        plan_id=plan.id,
        licensed_quantity=licensed_quantity,
        requires_prepayment=requires_prepayment,
        now=NOW,
    )


def _record(
    subscription: Subscription,
    *,
    amount: int,
    reference: str,
    actors: list[PlatformPrincipal] | None = None,
) -> SaaSPayment:
    principal, actor = _platform_actor(RECORD)
    if actors is not None:
        actors.append(actor)
    return services.record_payment(
        principal,
        subscription_id=subscription.id,
        amount_minor=amount,
        currency=subscription.currency,
        reference=reference,
        reason="bank statement line for " + reference,
        now=NOW,
    )


# --------------------------------------------------------------------------------------------------
# Authority separation (PRM-003, PRM-047, PRM-048, PRM-061, PD-052)
# --------------------------------------------------------------------------------------------------


def test_a_principal_without_the_codename_is_refused(django_tx: None) -> None:
    """PRM-003: an authenticated platform principal with no grant is refused before any row loads."""
    actor = _platform_principal("no-grant@example.com")
    principal = Principal(
        user=None,
        platform_principal=actor,
        membership=None,
        tenant=TenantContext(school_id=None, is_platform=True),
        authenticated=True,
        mfa_satisfied=True,
        step_up_at=STEP_UP,
        permissions=frozenset(),
    )
    with pytest.raises(ForbiddenError):
        services.list_plans(principal, now=NOW)


def test_a_tenant_principal_cannot_reach_the_control_plane(django_tx: None) -> None:
    """PRM-047/PRM-048: even with a platform codename faked onto a tenant principal, the plane check
    refuses - and it refuses as ``not found``, so a caller learns nothing about the object."""
    school = _school("tenant-plane")
    plan = _plan()
    subscription = _subscription(school=school, plan=plan)
    principal = _tenant_principal(school, permissions=frozenset({RECORD}))
    with pytest.raises(NotFoundError):
        services.record_payment(
            principal,
            subscription_id=subscription.id,
            amount_minor=_UNIT_PRICE,
            currency=subscription.currency,
            reference="tenant-faked",
            reason="attempted tenant record",
            now=NOW,
        )


def test_a_tenant_principal_cannot_read_billing(django_tx: None) -> None:
    """A school, however privileged, cannot read the control-plane billing view even when handed the
    view codename. Platform billing is not tenant data, and School A cannot see School B's."""
    school_a = _school("billing-a")
    school_b = _school("billing-b")
    plan = _plan()
    _subscription(school=school_a, plan=plan)
    _subscription(school=school_b, plan=plan)
    tenant = _tenant_principal(
        school_a, permissions=frozenset({"platform.view_subscription_billing"})
    )
    with pytest.raises(NotFoundError):
        services.list_subscriptions(tenant, now=NOW)


def test_a_tenant_session_cannot_open_a_platform_billing_route(django_tx: None) -> None:
    """PRM-061: the platform plane reads a different cookie and a different session table. A tenant
    token does not open billing, even if it is placed in the platform cookie."""
    school = _school("tenant-cookie")
    user = User.objects.create(email="tenant-cookie@example.com", password_hash=_UNUSABLE)
    session, raw_token = build_tenant_session(
        user=user, school_id=school.id, now=NOW, ttl=timedelta(hours=1)
    )
    session.save()

    tenant_client = Client()
    tenant_client.cookies["session"] = raw_token
    assert tenant_client.get("/platform-api/v1/billing/subscriptions").status_code == 401

    crossed = Client()
    crossed.cookies["platform_session"] = raw_token
    assert crossed.get("/platform-api/v1/billing/subscriptions").status_code == 401


def test_a_recorder_cannot_verify_the_payment_it_recorded(django_tx: None) -> None:
    """PD-052: recording and verifying are separate authorities. The recorder's codename does not
    carry the verifier's, so the claim stays a claim until a separately-permissioned operator acts."""
    school = _school("separation")
    plan = _plan()
    subscription = _subscription(school=school, plan=plan)
    payment = _record(subscription, amount=_UNIT_PRICE * 10, reference="bank-001")

    recorder, _ = _platform_actor(RECORD)
    with pytest.raises(ForbiddenError):
        services.verify_payment(recorder, payment_id=payment.id, now=NOW)

    subscription.refresh_from_db()
    assert subscription.status == Subscription.Status.TRIAL
    assert SubscriptionPeriod.objects.filter(subscription=subscription).count() == 0


def test_verification_without_mfa_is_refused(django_tx: None) -> None:
    """The **[M]** marker: a money mutation needs a session that has satisfied MFA."""
    school = _school("mfa")
    plan = _plan()
    subscription = _subscription(school=school, plan=plan)
    payment = _record(subscription, amount=_UNIT_PRICE * 10, reference="bank-mfa")

    principal, _ = _platform_actor(VERIFY, mfa=False)
    with pytest.raises(ForbiddenError):
        services.verify_payment(principal, payment_id=payment.id, now=NOW)


def test_verification_without_fresh_step_up_is_refused(django_tx: None) -> None:
    """The **[U]** marker: MFA is not enough; the step-up must be present and recent."""
    school = _school("stepup")
    plan = _plan()
    subscription = _subscription(school=school, plan=plan)
    payment = _record(subscription, amount=_UNIT_PRICE * 10, reference="bank-stepup")

    principal, _ = _platform_actor(VERIFY, step_up=None)
    with pytest.raises(ForbiddenError):
        services.verify_payment(principal, payment_id=payment.id, now=NOW)


def test_a_platform_session_carries_no_tenant_standing(django_tx: None) -> None:
    """PRM-061: the principal built for a platform session is platform-plane and has no user."""
    actor = _platform_principal("session@example.com")
    session = PlatformSession.objects.create(
        platform_principal=actor,
        expires_at=NOW + timedelta(hours=1),
        mfa_satisfied=True,
        step_up_at=STEP_UP,
    )
    principal = services.principal_from_session(session)
    assert principal.platform_principal == actor
    assert principal.user is None
    assert principal.membership is None
    assert principal.tenant.is_platform is True
    assert principal.authenticated is True


# --------------------------------------------------------------------------------------------------
# Money integrity (PD-048, PD-051, PD-052)
# --------------------------------------------------------------------------------------------------


def test_an_unverified_payment_activates_nothing_and_authorises_no_code(django_tx: None) -> None:
    """A recorded payment is a claim: it does not cover the subscription, so it activates nothing and
    a provisioning code is refused with no path around it."""
    school = _school("unverified")
    plan = _plan()
    subscription = _subscription(school=school, plan=plan, licensed_quantity=10)
    _record(subscription, amount=_UNIT_PRICE * 10, reference="bank-unverified")

    subscription.refresh_from_db()
    assert subscription.status == Subscription.Status.TRIAL
    assert subscription.ends_on is None

    officer, _ = _platform_actor(PROVISION)
    with pytest.raises(ConflictError):
        services.generate_activation_code(officer, subscription_id=subscription.id, now=NOW)


def test_verification_activates_once_and_reverification_is_idempotent(django_tx: None) -> None:
    """PD-048/PD-052: verification is the only activation path, and re-verifying an already-verified
    payment returns it unchanged - one period, one extension, no double credit."""
    school = _school("idempotent")
    plan = _plan()
    subscription = _subscription(school=school, plan=plan, licensed_quantity=10)
    payment = _record(subscription, amount=_UNIT_PRICE * 10, reference="bank-idem")

    verifier, verifier_actor = _platform_actor(VERIFY, email="verifier@example.com")
    first = services.verify_payment(verifier, payment_id=payment.id, now=NOW)
    assert first.status == SaaSPayment.Status.VERIFIED
    first_ends_on = Subscription.objects.get(id=subscription.id).ends_on

    later = NOW + timedelta(hours=1)
    verifier_later, _ = _platform_actor(VERIFY, step_up=later - timedelta(minutes=1))
    second = services.verify_payment(verifier_later, payment_id=payment.id, now=later)
    subscription.refresh_from_db()
    assert second.verified_at == NOW  # unchanged: the first verification is the record
    assert subscription.ends_on == first_ends_on
    assert SubscriptionPeriod.objects.filter(subscription=subscription).count() == 1
    assert SaaSPayment.objects.get(id=payment.id).verified_by == verifier_actor


def test_a_cancelled_subscription_cannot_be_reactivated_by_verification(
    django_tx: None,
) -> None:
    """A payment recorded before cancellation cannot later be verified into an activation."""
    school = _school("cancelled")
    plan = _plan()
    subscription = _subscription(school=school, plan=plan, licensed_quantity=10)
    payment = _record(subscription, amount=_UNIT_PRICE * 10, reference="bank-cancelled")
    Subscription.objects.filter(id=subscription.id).update(status=Subscription.Status.CANCELLED)

    verifier, _ = _platform_actor(VERIFY)
    with pytest.raises(ConflictError):
        services.verify_payment(verifier, payment_id=payment.id, now=NOW)
    assert SubscriptionPeriod.objects.filter(subscription=subscription).count() == 0


def test_an_insufficient_verified_total_does_not_activate(django_tx: None) -> None:
    """A per-student subscription needs the licensed quantity times the unit price. A partial
    verified total is not coverage."""
    school = _school("partial")
    plan = _plan()
    subscription = _subscription(school=school, plan=plan, licensed_quantity=10)
    payment = _record(subscription, amount=_UNIT_PRICE, reference="bank-partial")

    verifier, _ = _platform_actor(VERIFY)
    services.verify_payment(verifier, payment_id=payment.id, now=NOW)

    subscription.refresh_from_db()
    assert subscription.status == Subscription.Status.TRIAL
    assert SubscriptionPeriod.objects.filter(subscription=subscription).count() == 0


def test_an_enterprise_agreement_settled_offline_needs_no_prepayment(django_tx: None) -> None:
    """A subscription whose terms are settled outside the checkout flow may issue without a payment,
    but only because the plan explicitly says so - not because a field was trusted from a request."""
    school = _school("enterprise")
    plan = _plan(pricing_model=PricingModel.ENTERPRISE)
    subscription = _subscription(school=school, plan=plan, requires_prepayment=False)

    officer, _ = _platform_actor(PROVISION)
    plaintext, row = services.generate_activation_code(
        officer, subscription_id=subscription.id, now=NOW
    )
    assert plaintext
    assert row.status == SubscriptionActivationCode.Status.ISSUED


def test_a_reference_reused_for_a_different_amount_is_refused(django_tx: None) -> None:
    """A bank reference identifies one receipt; reusing it for another amount is a double-post."""
    school = _school("reference")
    plan = _plan()
    subscription = _subscription(school=school, plan=plan)
    _record(subscription, amount=_UNIT_PRICE, reference="bank-ref")

    principal, _ = _platform_actor(RECORD)
    with pytest.raises(ConflictError):
        services.record_payment(
            principal,
            subscription_id=subscription.id,
            amount_minor=_UNIT_PRICE * 2,
            currency=subscription.currency,
            reference="bank-ref",
            reason="duplicate attempt",
            now=NOW,
        )


def test_the_reference_constraint_is_enforced_by_the_database(django_tx: None) -> None:
    """Two concurrent recordings of one reference cannot both commit: the uniqueness is a database
    constraint, not a check the application hopes to win."""
    school = _school("constraint")
    plan = _plan()
    subscription = _subscription(school=school, plan=plan)
    _record(subscription, amount=_UNIT_PRICE, reference="bank-uniq")
    with pytest.raises(IntegrityError), transaction.atomic():
        SaaSPayment.objects.create(
            subscription=subscription,
            amount_minor=_UNIT_PRICE,
            currency=subscription.currency,
            reference="bank-uniq",
            status=SaaSPayment.Status.RECORDED,
            recording_reason="database constraint probe",
            recorded_by=_platform_principal("constraint-db@example.com"),
            recorded_at=NOW,
        )


def test_the_blank_recording_reason_is_refused_by_the_database(django_tx: None) -> None:
    """The **[R]** reason is not merely a service check: a blank one cannot be committed."""
    school = _school("reason-constraint")
    plan = _plan()
    subscription = _subscription(school=school, plan=plan)
    with pytest.raises(IntegrityError), transaction.atomic():
        SaaSPayment.objects.create(
            subscription=subscription,
            amount_minor=_UNIT_PRICE,
            currency=subscription.currency,
            reference="bank-blank",
            status=SaaSPayment.Status.RECORDED,
            recording_reason="",
            recorded_by=_platform_principal("blank-reason@example.com"),
            recorded_at=NOW,
        )


def test_a_payment_in_the_wrong_currency_is_refused(django_tx: None) -> None:
    """Currency is explicit and must match the subscription; a mismatched payment is not recorded."""
    school = _school("currency")
    plan = _plan()
    subscription = _subscription(school=school, plan=plan)
    principal, _ = _platform_actor(RECORD)
    with pytest.raises(ConflictError):
        services.record_payment(
            principal,
            subscription_id=subscription.id,
            amount_minor=_UNIT_PRICE,
            currency="USD",
            reference="bank-usd",
            reason="wrong currency",
            now=NOW,
        )
    assert not SaaSPayment.objects.filter(subscription=subscription).exists()


def test_a_later_plan_price_change_does_not_rewrite_an_issued_invoice(django_tx: None) -> None:
    """INT-034: the invoice and its period snapshot the price at transaction time. Editing the plan
    afterwards cannot silently change an amount that was already billed."""
    school = _school("price-snapshot")
    plan = _plan(price=_UNIT_PRICE)
    subscription = _subscription(school=school, plan=plan, licensed_quantity=10)
    payment = _record(subscription, amount=_UNIT_PRICE * 10, reference="bank-price")
    verifier, _ = _platform_actor(VERIFY)
    services.verify_payment(verifier, payment_id=payment.id, now=NOW)

    invoice = SaaSInvoice.objects.get(subscription=subscription)
    period = SubscriptionPeriod.objects.get(subscription=subscription)
    original_amount = invoice.amount_minor
    original_price = invoice.price_at_transaction_minor

    Plan.objects.filter(id=plan.id).update(unit_price_minor=_UNIT_PRICE * 5)
    invoice.refresh_from_db()
    period.refresh_from_db()
    assert invoice.amount_minor == original_amount
    assert invoice.price_at_transaction_minor == original_price
    assert period.unit_price_minor == _UNIT_PRICE


def test_a_client_cannot_assign_a_money_status(django_tx: None) -> None:
    """PD-051/PD-052: neither the payment status nor the invoice status is a request field, so a
    client cannot post ``verified=true`` or ``status=paid`` into existence."""
    from api.platform.endpoints.subscriptions import RecordPaymentIn

    fields = RecordPaymentIn.model_fields
    assert "status" not in fields
    assert "verified" not in fields
    assert "paid" not in fields


def test_invoice_status_follows_verified_allocation(django_tx: None) -> None:
    """PD-051: PAID is derived from the authoritative allocation, not typed in. Reversing a verified
    payment walks the invoice back through a controlled state transition and keeps the row."""
    school = _school("invoice")
    plan = _plan()
    subscription = _subscription(school=school, plan=plan, licensed_quantity=10)
    payment = _record(subscription, amount=_UNIT_PRICE * 10, reference="bank-invoice")

    verifier, _ = _platform_actor(VERIFY)
    services.verify_payment(verifier, payment_id=payment.id, now=NOW)
    invoice = SaaSInvoice.objects.get(subscription=subscription)
    assert invoice.status == SaaSInvoice.Status.PAID
    assert invoice.amount_paid_minor == _UNIT_PRICE * 10

    reverser, _ = _platform_actor(REVERSE)
    services.reverse_payment(reverser, payment_id=payment.id, reason="chargeback", now=NOW)
    invoice.refresh_from_db()
    payment.refresh_from_db()
    assert payment.status == SaaSPayment.Status.REVERSED
    assert SaaSPayment.objects.filter(id=payment.id).exists()
    assert invoice.amount_paid_minor == 0
    assert invoice.status == SaaSInvoice.Status.ISSUED


def test_a_verifier_cannot_reverse_a_payment(django_tx: None) -> None:
    """Reversal is a distinct authority (10-AUDIT section 5). The verifier's codename does not undo
    money that was declared true; only a reverser's does."""
    school = _school("reverse-authority")
    plan = _plan()
    subscription = _subscription(school=school, plan=plan, licensed_quantity=10)
    payment = _record(subscription, amount=_UNIT_PRICE * 10, reference="bank-revauth")
    verifier, _ = _platform_actor(VERIFY)
    services.verify_payment(verifier, payment_id=payment.id, now=NOW)

    with pytest.raises(ForbiddenError):
        services.reverse_payment(verifier, payment_id=payment.id, reason="no authority", now=NOW)
    payment.refresh_from_db()
    assert payment.status == SaaSPayment.Status.VERIFIED


def test_reversal_without_a_reason_is_refused(django_tx: None) -> None:
    """Reversal is reason-mandatory; a blank reason is refused and the money stays verified."""
    school = _school("reverse-reason")
    plan = _plan()
    subscription = _subscription(school=school, plan=plan, licensed_quantity=10)
    payment = _record(subscription, amount=_UNIT_PRICE * 10, reference="bank-revreason")
    verifier, _ = _platform_actor(VERIFY)
    services.verify_payment(verifier, payment_id=payment.id, now=NOW)

    reverser, _ = _platform_actor(REVERSE)
    with pytest.raises(ConflictError):
        services.reverse_payment(reverser, payment_id=payment.id, reason="   ", now=NOW)
    payment.refresh_from_db()
    assert payment.status == SaaSPayment.Status.VERIFIED
    assert payment.reversal_reason == ""


def test_recording_a_payment_requires_a_typed_reason(django_tx: None) -> None:
    """The **[R]** restoration: recording is reason-mandatory, and the reason is durable on the row."""
    school = _school("record-reason")
    plan = _plan()
    subscription = _subscription(school=school, plan=plan)
    recorder, _ = _platform_actor(RECORD)

    with pytest.raises(ConflictError):
        services.record_payment(
            recorder,
            subscription_id=subscription.id,
            amount_minor=_UNIT_PRICE,
            currency=subscription.currency,
            reference="bank-noreason",
            reason="  ",
            now=NOW,
        )
    assert not SaaSPayment.objects.filter(reference="bank-noreason").exists()

    payment = services.record_payment(
        recorder,
        subscription_id=subscription.id,
        amount_minor=_UNIT_PRICE,
        currency=subscription.currency,
        reference="bank-withreason",
        reason="March bank statement, line 12",
        now=NOW,
    )
    payment.refresh_from_db()
    assert payment.recording_reason == "March bank statement, line 12"


def test_rejection_requires_a_reason_and_is_terminal(django_tx: None) -> None:
    """A rejection denies money; the reason is required friction, stored in ``verification_note``, and
    the rejected row is terminal history rather than a delete."""
    school = _school("reject")
    plan = _plan()
    subscription = _subscription(school=school, plan=plan)
    payment = _record(subscription, amount=_UNIT_PRICE, reference="bank-reject")
    verifier, _ = _platform_actor(VERIFY)

    with pytest.raises(ConflictError):
        services.reject_payment(verifier, payment_id=payment.id, reason="   ", now=NOW)

    rejected = services.reject_payment(
        verifier, payment_id=payment.id, reason="not on the bank statement", now=NOW
    )
    assert rejected.status == SaaSPayment.Status.REJECTED
    assert rejected.verification_note == "not on the bank statement"
    subscription.refresh_from_db()
    assert subscription.status == Subscription.Status.TRIAL
    with pytest.raises(ConflictError):
        services.verify_payment(verifier, payment_id=payment.id, now=NOW)


# --------------------------------------------------------------------------------------------------
# Activation codes
# --------------------------------------------------------------------------------------------------


def _issued_code(
    subscription: Subscription, *, at: datetime = NOW
) -> tuple[str, SubscriptionActivationCode]:
    officer, _ = _platform_actor(PROVISION)
    return services.generate_activation_code(officer, subscription_id=subscription.id, now=at)


def _covered_subscription(slug: str, *, quantity: int = 10) -> Subscription:
    school = _school(slug)
    plan = _plan()
    subscription = _subscription(school=school, plan=plan, licensed_quantity=quantity)
    payment = _record(subscription, amount=_UNIT_PRICE * quantity, reference=f"bank-{slug}")
    verifier, _ = _platform_actor(VERIFY)
    services.verify_payment(verifier, payment_id=payment.id, now=NOW)
    return subscription


def test_the_plaintext_code_is_never_stored(django_tx: None) -> None:
    """The database holds a keyed digest; the plaintext exists only in the return value."""
    subscription = _covered_subscription("no-plaintext")
    plaintext, row = _issued_code(subscription)
    row.refresh_from_db()
    assert row.code_hash != plaintext
    assert plaintext not in row.code_hash
    assert len(row.code_hash) == 64


def test_a_code_redeems_exactly_once(django_tx: None) -> None:
    """Concurrent redemption cannot both succeed: the second sees a non-ISSUED row and fails with the
    same generic error as every other invalid code."""
    subscription = _covered_subscription("single-use")
    plaintext, row = _issued_code(subscription)

    result = services.redeem_activation_code(
        plaintext, now=NOW, expected_school_id=subscription.school_id
    )
    assert result.subscription_id == subscription.id
    assert result.school_id == subscription.school_id
    assert result.already_redeemed is False

    with pytest.raises(NotFoundError):
        services.redeem_activation_code(plaintext, now=NOW + timedelta(seconds=1))
    row.refresh_from_db()
    assert row.status == SubscriptionActivationCode.Status.REDEEMED


def test_a_code_is_bound_to_its_intended_school(django_tx: None) -> None:
    """An intercepted code is not a wildcard: it authorises only the school it was issued for."""
    subscription = _covered_subscription("bound")
    other = _school("not-the-target")
    plaintext, _ = _issued_code(subscription)

    with pytest.raises(NotFoundError):
        services.redeem_activation_code(plaintext, now=NOW, expected_school_id=other.id)

    result = services.redeem_activation_code(
        plaintext, now=NOW, expected_school_id=subscription.school_id
    )
    assert result.school_id == subscription.school_id


def test_an_unknown_code_and_a_malformed_code_look_alike(django_tx: None) -> None:
    """A generic invalid-code response: the shape of the failure does not reveal whether a code exists."""
    with pytest.raises(NotFoundError) as unknown:
        services.redeem_activation_code("ZZZZ-ZZZZ-ZZZZ-ZZZZ-ZZZZ", now=NOW)
    with pytest.raises(NotFoundError) as malformed:
        services.redeem_activation_code("not a code", now=NOW)
    assert str(unknown.value) == str(malformed.value)


def test_an_expired_code_is_refused_and_marked_expired(django_tx: None) -> None:
    """Expiry is a stored fact, and it is terminal: the row is kept, never deleted."""
    subscription = _covered_subscription("expired")
    officer, _ = _platform_actor(PROVISION)
    plaintext, row = services.generate_activation_code(
        officer, subscription_id=subscription.id, now=NOW, expires_at=NOW
    )
    with pytest.raises(NotFoundError):
        services.redeem_activation_code(plaintext, now=NOW + timedelta(days=1))
    row.refresh_from_db()
    assert row.status == SubscriptionActivationCode.Status.EXPIRED


def test_a_revoked_code_is_refused(django_tx: None) -> None:
    """Revocation is terminal and the row is kept; a revoked code redeems like any invalid code."""
    subscription = _covered_subscription("revoked")
    plaintext, row = _issued_code(subscription)
    officer, _ = _platform_actor(PROVISION)
    services.revoke_activation_code(officer, code_id=row.id, reason="issued in error", now=NOW)
    with pytest.raises(NotFoundError):
        services.redeem_activation_code(plaintext, now=NOW)
    row.refresh_from_db()
    assert row.status == SubscriptionActivationCode.Status.REVOKED
    assert row.revoked_reason == "issued in error"


def test_revoking_a_code_without_a_reason_is_refused(django_tx: None) -> None:
    """Revocation is friction and history: the reason is required and retained."""
    subscription = _covered_subscription("revoke-reason")
    _, row = _issued_code(subscription)
    officer, _ = _platform_actor(PROVISION)
    with pytest.raises(ConflictError):
        services.revoke_activation_code(officer, code_id=row.id, reason="  ", now=NOW)
    row.refresh_from_db()
    assert row.status == SubscriptionActivationCode.Status.ISSUED


def test_a_redeemed_code_confers_no_platform_authority(django_tx: None) -> None:
    """A code is a provisioning credential, not authentication: redeeming it creates no platform
    principal and grants no platform permission (SUBSCRIPTIONS section 9)."""
    subscription = _covered_subscription("no-authority")
    user = User.objects.create(email="redeemer@example.com", password_hash=_UNUSABLE)
    plaintext, row = _issued_code(subscription)
    before = PlatformPrincipal.objects.count()

    result = services.redeem_activation_code(plaintext, now=NOW, redeemed_by_user_id=user.id)

    assert PlatformPrincipal.objects.count() == before
    assert not hasattr(result, "permissions")
    row.refresh_from_db()
    assert row.redeemed_by_id == user.id
    assert isinstance(row.redeemed_by, User)


def test_active_code_issuance_is_bounded_by_policy(
    django_tx: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The maximum live codes is a policy value, held in settings rather than scattered as a literal."""
    monkeypatch.setattr(
        services.settings, "SUBSCRIPTION_ACTIVATION_CODE_MAX_ACTIVE", 1, raising=False
    )
    subscription = _covered_subscription("bounded")
    _issued_code(subscription)
    officer, _ = _platform_actor(PROVISION)
    with pytest.raises(ConflictError):
        services.generate_activation_code(officer, subscription_id=subscription.id, now=NOW)


def test_a_redeemed_code_cannot_be_revoked(django_tx: None) -> None:
    """Redemption is history; revocation only withdraws an unredeemed code."""
    subscription = _covered_subscription("revoke")
    plaintext, row = _issued_code(subscription)
    services.redeem_activation_code(plaintext, now=NOW)
    officer, _ = _platform_actor(PROVISION)
    with pytest.raises(ConflictError):
        services.revoke_activation_code(officer, code_id=row.id, reason="too late", now=NOW)


def test_a_platform_context_endpoint_refuses_an_unauthenticated_caller(django_tx: None) -> None:
    """PRM-061: the platform plane fails closed. This anchors the service tests to the real route."""
    response = Client().get("/platform-api/v1/auth/me")
    assert response.status_code == 401


def test_subscription_routes_fail_closed_without_a_platform_session(django_tx: None) -> None:
    """Every subscription route is a control-plane route: no platform session, no answer but 401."""
    client = Client()
    assert client.get("/platform-api/v1/billing/plans").status_code == 401
    assert client.get("/platform-api/v1/billing/subscriptions").status_code == 401
    assert (
        client.post(
            "/platform-api/v1/billing/subscriptions",
            data=json.dumps({"school_id": str(uuid4()), "plan_id": str(uuid4())}),
            content_type="application/json",
        ).status_code
        == 401
    )


# --------------------------------------------------------------------------------------------------
# Concurrency: two real connections, not an interleaving the test hopes for
# --------------------------------------------------------------------------------------------------


def _committed_plan() -> Plan:
    return Plan.objects.create(
        name="Standard",
        code=f"conc-{uuid4().hex}",
        pricing_model=PricingModel.PER_STUDENT,
        unit_price_minor=_UNIT_PRICE,
        currency="NGN",
        billing_period_days=365,
    )


def _committed_subscription(
    slug: str,
) -> tuple[School, Plan, Subscription, SaaSPayment, list[PlatformPrincipal]]:
    """Commit a per-student subscription and an unverified payment so a second connection can see it.

    A concurrency case drives the real service from two threads, each with its own connection, so the
    rows must be committed. The caller removes them in ``finally``, together with the control-plane
    actors this committed work created (``_subscription`` and ``_record`` mint their own principals),
    so the shared control plane is left exactly as it was found.
    """
    actors: list[PlatformPrincipal] = []
    school = School.objects.create(
        name=f"School {slug}",
        slug=f"conc-{slug}-{uuid4().hex[:8]}",
        status=School.Status.ACTIVE,
    )
    plan = _committed_plan()
    subscription = _subscription(school=school, plan=plan, licensed_quantity=10, actors=actors)
    payment = _record(
        subscription,
        amount=_UNIT_PRICE * 10,
        reference=f"bank-{slug}-{uuid4().hex[:8]}",
        actors=actors,
    )
    return school, plan, subscription, payment, actors


def _remove_committed(school: School, plan: Plan, subscription: Subscription) -> None:
    SaaSPayment.objects.filter(subscription=subscription).delete()
    SubscriptionActivationCode.objects.filter(subscription=subscription).delete()
    SubscriptionPeriod.objects.filter(subscription=subscription).delete()
    SaaSInvoice.objects.filter(subscription=subscription).delete()
    Subscription.objects.filter(id=subscription.id).delete()
    Plan.objects.filter(id=plan.id).delete()
    School.objects.filter(id=school.id).delete()


def _remove_platform_actors(actors: list[PlatformPrincipal]) -> None:
    """Delete the control-plane actors a committing concurrency case created.

    These cases must commit so a second connection can see their rows, and they therefore leave the
    test database behind. The platform plane is control-plane state other suites treat as disposable
    (``tests/security`` bootstraps only against an uninitialised control plane), so a committing case
    owns its actors and removes them, exactly as it removes its committed subscription.
    """
    if actors:
        PlatformPrincipal.objects.filter(id__in=[actor.id for actor in actors]).delete()


def test_two_concurrent_verifications_cannot_double_credit() -> None:
    """PD-052: the money guard is a row lock, not a hope. Two threads verify one payment; exactly one
    billed period exists and the invoice is paid once."""
    school, plan, subscription, payment, actors = _committed_subscription("verify-race")
    barrier = threading.Barrier(2)
    results: list[SaaSPayment] = []
    errors: list[BaseException] = []

    def attempt() -> None:
        close_old_connections()
        try:
            principal, actor = _platform_actor(VERIFY)
            actors.append(actor)
            barrier.wait(timeout=10)
            results.append(services.verify_payment(principal, payment_id=payment.id, now=NOW))
        except BaseException as exc:
            errors.append(exc)
        finally:
            close_old_connections()

    try:
        threads = [threading.Thread(target=attempt) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)
        assert not errors, errors
        assert len(results) == 2
        assert SubscriptionPeriod.objects.filter(subscription=subscription).count() == 1
        invoice = SaaSInvoice.objects.get(subscription=subscription)
        assert invoice.amount_paid_minor == _UNIT_PRICE * 10
        assert invoice.status == SaaSInvoice.Status.PAID
    finally:
        _remove_committed(school, plan, subscription)
        _remove_platform_actors(actors)


def test_two_concurrent_redemptions_cannot_both_succeed() -> None:
    """The code is single-use under a real race: one thread redeems, the other sees the committed
    ``redeemed`` state and fails with the same generic error as every invalid code."""
    school, plan, subscription, payment, actors = _committed_subscription("redeem-race")
    verifier, verifier_actor = _platform_actor(VERIFY)
    actors.append(verifier_actor)
    services.verify_payment(verifier, payment_id=payment.id, now=NOW)
    officer, officer_actor = _platform_actor(PROVISION)
    actors.append(officer_actor)
    plaintext, row = services.generate_activation_code(
        officer, subscription_id=subscription.id, now=NOW
    )
    barrier = threading.Barrier(2)
    successes: list[services.RedemptionResult] = []
    failures: list[BaseException] = []
    guard = threading.Lock()

    def attempt() -> None:
        close_old_connections()
        try:
            barrier.wait(timeout=10)
            result = services.redeem_activation_code(
                plaintext, now=NOW, expected_school_id=school.id
            )
            with guard:
                successes.append(result)
        except BaseException as exc:
            with guard:
                failures.append(exc)
        finally:
            close_old_connections()

    try:
        threads = [threading.Thread(target=attempt) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)
        assert len(successes) == 1
        assert len(failures) == 1
        assert isinstance(failures[0], NotFoundError)
        row.refresh_from_db()
        assert row.status == SubscriptionActivationCode.Status.REDEEMED
    finally:
        _remove_committed(school, plan, subscription)
        _remove_platform_actors(actors)
