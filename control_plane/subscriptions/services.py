"""Subscription billing services: the control-plane money and provisioning lifecycle.

The flow PD-048 approves is deliberately two-person at the authority level:

    institutional payment recorded  ->  a second, separately-permissioned operator verifies it
    ->  a fully-covered subscription activates or extends  ->  an activation code may be issued
    ->  Prompt 8 redeems the code to enter the canonical tenant lifecycle.

Nothing here trusts a client. ``paid=true`` or ``verified=true`` in a request body has no code path
into these functions: a payment is money only when a platform principal holding
``platform.verify_subscription_payment`` has said so, and that statement is a row.

Authorization runs before any object is loaded, so a principal without the codename cannot tell a real
payment id from a missing one. Every state transition that money depends on happens under
``select_for_update`` inside one transaction, so two concurrent verifications of the same payment
produce one verification, not two credits. Idempotency is a property of the state machine, not a
best-effort check: re-verifying an already-verified payment returns it unchanged and extends nothing.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import cast
from uuid import UUID

from django.conf import settings  # type: ignore[import-untyped]
from django.db import transaction  # type: ignore[import-untyped]
from django.db.models import Max, Sum  # type: ignore[import-untyped]

from control_plane.subscriptions import codes
from control_plane.subscriptions.models import (
    Plan,
    PricingModel,
    SaaSInvoice,
    SaaSPayment,
    Subscription,
    SubscriptionActivationCode,
    SubscriptionPeriod,
)
from platform_core.authorization.permissions import PLATFORM_PERMISSIONS, PermissionSpec
from platform_core.authorization.policies import (
    Principal,
    enforce,
    evaluate_layers,
    load_platform_permissions,
)
from platform_core.common.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    StepUpRequiredError,
)
from platform_core.identity.models import PlatformPrincipal, PlatformSession
from platform_core.tenancy.context import TenantContext

# The number of simultaneously-active codes a subscription may carry. A policy value, not a literal
# buried in the generation path, so an operator can change it without a code change. Read through a
# helper so tests can drive it with a setting override.
DEFAULT_MAX_ACTIVE_ACTIVATION_CODES = 5

# The default settlement channel for a manually recorded institutional payment. Exposed here so the
# HTTP layer can offer a default without importing a model module (ARC-006).
DEFAULT_PAYMENT_METHOD = SaaSPayment.Method.BANK_TRANSFER

VIEW_BILLING = "platform.view_subscription_billing"
RECORD_PAYMENT = "platform.record_subscription_payment"
VERIFY_PAYMENT = "platform.verify_subscription_payment"
REVERSE_PAYMENT = "platform.reverse_subscription_payment"
PROVISION_TENANT = "platform.provision_tenant"

_SPECS: dict[str, PermissionSpec] = {spec.codename: spec for spec in PLATFORM_PERMISSIONS}


def _spec(codename: str) -> PermissionSpec:
    try:
        return _SPECS[codename]
    except KeyError as exc:  # pragma: no cover - a missing registry row is a programming error
        raise RuntimeError(f"{codename} is not in the platform permission registry") from exc


def _max_active_activation_codes() -> int:
    value = getattr(
        settings, "SUBSCRIPTION_ACTIVATION_CODE_MAX_ACTIVE", DEFAULT_MAX_ACTIVE_ACTIVATION_CODES
    )
    return int(value)


def principal_from_session(session: PlatformSession) -> Principal:
    """Build the policy principal for an authenticated platform session.

    The platform plane is a different principal type in a different tenant context (ADR-0016), so the
    principal carries no membership and no school. Its permissions are resolved from the same rows the
    shell reads, so the backend and the navigation cannot disagree.
    """
    principal: PlatformPrincipal = session.platform_principal
    return Principal(
        user=None,
        platform_principal=principal,
        membership=None,
        tenant=TenantContext(school_id=None, is_platform=True),
        authenticated=True,
        mfa_satisfied=bool(session.mfa_satisfied),
        step_up_at=session.step_up_at,
        permissions=load_platform_permissions(principal),
    )


def _authorize(principal: Principal, codename: str, *, now: datetime) -> None:
    """Enforce the policy layers, then the sensitive/step-up markers the platform branch defers.

    ``evaluate_layers`` decides plane, authentication and the codename for a platform principal. The
    **[M]** and **[U]** markers of ``docs/security/PERMISSION-MATRIX.md`` section 14 are enforced here
    for the control-plane operations that carry them, because a money mutation must not run on a
    session that has not presented fresh evidence.
    """
    spec = _spec(codename)
    enforce(evaluate_layers(principal, permission=spec, object_school_id=None, now=now))
    if spec.is_sensitive and not principal.mfa_satisfied:
        raise ForbiddenError("mfa_required")
    if spec.requires_step_up:
        if principal.step_up_at is None:
            raise StepUpRequiredError("step_up_required")
        if spec.step_up_max_age is not None and now - principal.step_up_at > spec.step_up_max_age:
            raise StepUpRequiredError("step_up_required")


def _actor(principal: Principal) -> PlatformPrincipal:
    actor = principal.platform_principal
    if actor is None:  # pragma: no cover - _authorize refuses a principal with no platform identity
        raise ForbiddenError("Not permitted")
    return actor


# --------------------------------------------------------------------------------------------------
# Read access
# --------------------------------------------------------------------------------------------------


def list_subscriptions(principal: Principal, *, now: datetime) -> list[Subscription]:
    _authorize(principal, VIEW_BILLING, now=now)
    return list(Subscription.objects.select_related("plan", "school").order_by("created_at"))


def list_plans(principal: Principal, *, now: datetime) -> list[Plan]:
    _authorize(principal, VIEW_BILLING, now=now)
    return list(Plan.objects.order_by("name"))


def list_payments(
    principal: Principal, subscription_id: UUID, *, now: datetime
) -> list[SaaSPayment]:
    _authorize(principal, VIEW_BILLING, now=now)
    return list(SaaSPayment.objects.filter(subscription_id=subscription_id).order_by("recorded_at"))


def list_invoices(
    principal: Principal, subscription_id: UUID, *, now: datetime
) -> list[SaaSInvoice]:
    _authorize(principal, VIEW_BILLING, now=now)
    return list(SaaSInvoice.objects.filter(subscription_id=subscription_id).order_by("issued_at"))


# --------------------------------------------------------------------------------------------------
# Amounts (integer minor units only; ADR-0005)
# --------------------------------------------------------------------------------------------------


def required_amount_minor(subscription: Subscription, plan: Plan) -> int:
    """The amount a subscription must have verified before it activates or a code may be issued.

    A ``per_student`` plan bills ``licensed_quantity * unit_price_minor`` (seat/licence pricing,
    PD-050). The platform knows the licensed count; it deliberately does not know active usage.
    """
    if plan.pricing_model == PricingModel.PER_STUDENT:
        return int(plan.unit_price_minor) * int(subscription.licensed_quantity)
    return int(plan.unit_price_minor)


def _verified_total_minor(subscription: Subscription) -> int:
    total = SaaSPayment.objects.filter(
        subscription=subscription, status=SaaSPayment.Status.VERIFIED
    ).aggregate(total=Sum("amount_minor"))["total"]
    return int(total or 0)


def _is_covered(subscription: Subscription, plan: Plan) -> bool:
    if not subscription.requires_prepayment:
        return True
    return _verified_total_minor(subscription) >= required_amount_minor(subscription, plan)


# --------------------------------------------------------------------------------------------------
# Provisioning: create a subscription, activate/extend it, and snapshot the price
# --------------------------------------------------------------------------------------------------


def create_subscription(
    principal: Principal,
    *,
    school_id: UUID,
    plan_id: UUID,
    licensed_quantity: int,
    requires_prepayment: bool = True,
    now: datetime,
) -> Subscription:
    """Create a pending subscription for a school. Creating is not activating."""
    _authorize(principal, PROVISION_TENANT, now=now)
    if licensed_quantity < 0:
        raise ConflictError("licensed quantity cannot be negative")
    with transaction.atomic():
        plan = Plan.objects.get(id=plan_id)
        if not plan.is_active:
            raise ConflictError("plan is not active")
        return cast(
            Subscription,
            Subscription.objects.create(
                school_id=school_id,
                plan=plan,
                status=Subscription.Status.TRIAL,
                licensed_quantity=licensed_quantity,
                requires_prepayment=requires_prepayment,
                currency=plan.currency,
                created_at=now,
            ),
        )


def _next_period_sequence(subscription: Subscription) -> int:
    highest = SubscriptionPeriod.objects.filter(subscription=subscription).aggregate(
        highest=Max("sequence")
    )["highest"]
    return int(highest or 0) + 1


def _activate_or_extend(
    subscription: Subscription, plan: Plan, *, now: datetime
) -> SubscriptionPeriod:
    """Create one billed period and activate or extend. Called only on a money event.

    The activation timestamp is written once; a renewal moves ``ends_on`` forward and writes a new
    period snapshot, so the price charged for each term survives a later plan edit (INT-034).
    """
    today: date = now.date()
    if subscription.ends_on is not None and subscription.ends_on >= today:
        start = subscription.ends_on
    else:
        start = today
    end = start + timedelta(days=plan.billing_period_days)
    sequence = _next_period_sequence(subscription)
    period = cast(
        SubscriptionPeriod,
        SubscriptionPeriod.objects.create(
            subscription=subscription,
            sequence=sequence,
            starts_on=start,
            ends_on=end,
            licensed_quantity=subscription.licensed_quantity,
            unit_price_minor=plan.unit_price_minor,
            currency=subscription.currency,
            created_at=now,
        ),
    )
    subscription.status = Subscription.Status.ACTIVE
    subscription.starts_on = subscription.starts_on or start
    subscription.ends_on = end
    if subscription.activated_at is None:
        subscription.activated_at = now
    subscription.save(update_fields=["status", "starts_on", "ends_on", "activated_at"])
    invoice = _issue_invoice(subscription, period, plan, now=now)
    # A prepayment is recorded before the period it funds exists, so its receipt is unallocated at
    # verification time. Allocation happens here, once, when the period and its invoice are created:
    # every verified receipt not yet attached to an invoice funds this one, and the invoice's paid
    # amount and status follow from that allocation (PD-051). The rows are updated, not recreated.
    SaaSPayment.objects.filter(
        subscription=subscription,
        invoice__isnull=True,
        status=SaaSPayment.Status.VERIFIED,
    ).update(invoice=invoice)
    _recompute_invoice(invoice, now=now)
    return period


def _issue_invoice(
    subscription: Subscription, period: SubscriptionPeriod, plan: Plan, *, now: datetime
) -> SaaSInvoice:
    amount = (
        int(period.unit_price_minor) * int(period.licensed_quantity)
        if plan.pricing_model == PricingModel.PER_STUDENT
        else int(period.unit_price_minor)
    )
    number = f"INV-{subscription.id.hex[:8].upper()}-{period.sequence:04d}"
    return cast(
        SaaSInvoice,
        SaaSInvoice.objects.create(
            subscription=subscription,
            number=number,
            status=SaaSInvoice.Status.ISSUED,
            amount_minor=amount,
            amount_paid_minor=0,
            currency=period.currency,
            price_at_transaction_minor=period.unit_price_minor,
            created_at=now,
            issued_at=now,
            due_on=period.starts_on + timedelta(days=subscription.grace_days),
        ),
    )


# --------------------------------------------------------------------------------------------------
# The money lifecycle
# --------------------------------------------------------------------------------------------------


def record_payment(
    principal: Principal,
    *,
    subscription_id: UUID,
    amount_minor: int,
    currency: str,
    reference: str,
    reason: str,
    method: str = SaaSPayment.Method.BANK_TRANSFER,
    invoice_id: UUID | None = None,
    now: datetime,
) -> SaaSPayment:
    """Record a received payment as a claim. Recording never activates and never verifies.

    Recording is a reason-mandatory (**[R]**) act: the operator states why the money is being booked.
    The reason is stored on the row because the append-only audit kernel is not installed yet; it is
    required now, not deferred with the kernel, and a blank one is refused here and by a database
    constraint (PERMISSION-MATRIX section 14 note 6).
    """
    _authorize(principal, RECORD_PAYMENT, now=now)
    reference = reference.strip()
    reason = reason.strip()
    if not reference:
        raise ConflictError("a payment reference is required")
    if not reason:
        raise ConflictError("a typed reason is required to record a payment")
    if amount_minor <= 0:
        raise ConflictError("a payment amount must be positive")
    with transaction.atomic():
        subscription = Subscription.objects.select_for_update().get(id=subscription_id)
        if subscription.status == Subscription.Status.CANCELLED:
            raise ConflictError("a cancelled subscription cannot receive payments")
        if currency.upper() != subscription.currency:
            raise ConflictError("payment currency does not match the subscription")
        invoice: SaaSInvoice | None = None
        if invoice_id is not None:
            invoice = cast(SaaSInvoice, SaaSInvoice.objects.get(id=invoice_id))
            if invoice.subscription_id != subscription.id:
                raise ConflictError("invoice does not belong to the subscription")
            if invoice.status == SaaSInvoice.Status.VOID:
                raise ConflictError("a void invoice cannot receive payments")
        existing = cast(
            SaaSPayment | None,
            SaaSPayment.objects.select_for_update()
            .filter(subscription=subscription, reference=reference)
            .first(),
        )
        if existing is not None:
            if existing.amount_minor != amount_minor or existing.currency != currency.upper():
                raise ConflictError("payment reference already used for a different amount")
            return existing
        return cast(
            SaaSPayment,
            SaaSPayment.objects.create(
                subscription=subscription,
                invoice=invoice,
                amount_minor=amount_minor,
                currency=currency.upper(),
                method=method,
                reference=reference,
                status=SaaSPayment.Status.RECORDED,
                recording_reason=reason,
                recorded_by=_actor(principal),
                recorded_at=now,
            ),
        )


def _recompute_invoice(invoice: SaaSInvoice, *, now: datetime) -> None:
    """Derive ``amount_paid_minor`` and status from the authoritative verified payments.

    PD-051: a client cannot assign the status, and PAID/PARTIALLY_PAID follow from allocation. This is
    the only place allocation is computed, so there is one definition of "paid".
    """
    if invoice.status == SaaSInvoice.Status.VOID:
        return
    total = SaaSPayment.objects.filter(
        invoice=invoice, status=SaaSPayment.Status.VERIFIED
    ).aggregate(total=Sum("amount_minor"))["total"]
    paid = int(total or 0)
    invoice.amount_paid_minor = paid
    if paid <= 0:
        invoice.status = SaaSInvoice.Status.ISSUED
        invoice.paid_at = None
    elif paid < invoice.amount_minor:
        invoice.status = SaaSInvoice.Status.PARTIALLY_PAID
        invoice.paid_at = None
    else:
        invoice.status = SaaSInvoice.Status.PAID
        invoice.paid_at = now
    invoice.save(update_fields=["amount_paid_minor", "status", "paid_at"])


def verify_payment(
    principal: Principal, *, payment_id: UUID, now: datetime, note: str = ""
) -> SaaSPayment:
    """Verify a recorded payment. This is the only path from a claim to money.

    Re-verifying a payment that is already VERIFIED returns it without touching the subscription, so a
    duplicate request - or a second operator racing the first - cannot double-credit or double-extend.
    A reversed or rejected payment is terminal and cannot be resurrected.
    """
    _authorize(principal, VERIFY_PAYMENT, now=now)
    with transaction.atomic():
        payment = cast(SaaSPayment, SaaSPayment.objects.select_for_update().get(id=payment_id))
        if payment.status == SaaSPayment.Status.VERIFIED:
            return payment
        if payment.status in (SaaSPayment.Status.REVERSED, SaaSPayment.Status.REJECTED):
            raise ConflictError("this payment is no longer verifiable")
        subscription = Subscription.objects.select_for_update().get(id=payment.subscription_id)
        plan = Plan.objects.get(id=subscription.plan_id)
        if subscription.status == Subscription.Status.CANCELLED:
            raise ConflictError("a cancelled subscription cannot be activated")
        if payment.currency != subscription.currency:
            raise ConflictError("payment currency does not match the subscription")
        payment.status = SaaSPayment.Status.VERIFIED
        payment.verified_by = _actor(principal)
        payment.verified_at = now
        payment.verification_note = note.strip()
        payment.save(update_fields=["status", "verified_by", "verified_at", "verification_note"])
        if payment.invoice_id is not None:
            invoice = SaaSInvoice.objects.select_for_update().get(id=payment.invoice_id)
            _recompute_invoice(invoice, now=now)
        if _is_covered(subscription, plan):
            _activate_or_extend(subscription, plan, now=now)
        return payment


def reject_payment(
    principal: Principal, *, payment_id: UUID, reason: str, now: datetime
) -> SaaSPayment:
    """Reject a recorded payment. A rejected payment is terminal history, never deleted (ADR-0017)."""
    _authorize(principal, VERIFY_PAYMENT, now=now)
    reason = reason.strip()
    if not reason:
        raise ConflictError("a typed reason is required to reject a payment")
    with transaction.atomic():
        payment = cast(SaaSPayment, SaaSPayment.objects.select_for_update().get(id=payment_id))
        if payment.status != SaaSPayment.Status.RECORDED:
            raise ConflictError("only a recorded payment can be rejected")
        payment.status = SaaSPayment.Status.REJECTED
        payment.verified_by = _actor(principal)
        payment.verified_at = now
        payment.verification_note = reason
        payment.save(update_fields=["status", "verified_by", "verified_at", "verification_note"])
        return payment


def reverse_payment(
    principal: Principal, *, payment_id: UUID, reason: str, now: datetime
) -> SaaSPayment:
    """Reverse a verified payment through a controlled transition; the row and its history remain.

    Reversal is reason-mandatory (10-AUDIT section 5) and is a distinct platform authority from
    verification (``platform.reverse_subscription_payment``), so a principal who may verify a claim is
    not thereby able to undo money that has been declared true.
    """
    _authorize(principal, REVERSE_PAYMENT, now=now)
    reason = reason.strip()
    if not reason:
        raise ConflictError("a reversal reason is required")
    with transaction.atomic():
        payment = cast(SaaSPayment, SaaSPayment.objects.select_for_update().get(id=payment_id))
        if payment.status != SaaSPayment.Status.VERIFIED:
            raise ConflictError("only a verified payment can be reversed")
        payment.status = SaaSPayment.Status.REVERSED
        payment.reversed_at = now
        payment.reversal_reason = reason
        payment.save(update_fields=["status", "reversed_at", "reversal_reason"])
        if payment.invoice_id is not None:
            invoice = SaaSInvoice.objects.select_for_update().get(id=payment.invoice_id)
            _recompute_invoice(invoice, now=now)
        return payment


# --------------------------------------------------------------------------------------------------
# Activation codes
# --------------------------------------------------------------------------------------------------


def generate_activation_code(
    principal: Principal,
    *,
    subscription_id: UUID,
    now: datetime,
    expires_at: datetime | None = None,
) -> tuple[str, SubscriptionActivationCode]:
    """Issue a single-use provisioning code, returning the plaintext exactly once.

    A code cannot issue from an unverified payment when the subscription requires prepayment, and the
    number of live codes per subscription is bounded by policy. Neither fact is enforced by hiding a
    button; both are enforced here.
    """
    _authorize(principal, PROVISION_TENANT, now=now)
    with transaction.atomic():
        subscription = Subscription.objects.select_for_update().get(id=subscription_id)
        if subscription.status == Subscription.Status.CANCELLED:
            raise ConflictError("a cancelled subscription cannot be issued an activation code")
        plan = Plan.objects.get(id=subscription.plan_id)
        if not _is_covered(subscription, plan):
            raise ConflictError(
                "a verified payment is required before an activation code is issued"
            )
        active = SubscriptionActivationCode.objects.filter(
            subscription=subscription, status=SubscriptionActivationCode.Status.ISSUED
        ).count()
        if active >= _max_active_activation_codes():
            raise ConflictError("too many active activation codes for this subscription")
        plaintext = codes.generate_activation_code()
        row = cast(
            SubscriptionActivationCode,
            SubscriptionActivationCode.objects.create(
                subscription=subscription,
                school_id=subscription.school_id,
                code_hash=codes.activation_code_digest(plaintext),
                status=SubscriptionActivationCode.Status.ISSUED,
                issued_by=_actor(principal),
                issued_at=now,
                expires_at=expires_at,
            ),
        )
        return plaintext, row


@dataclass(frozen=True, slots=True)
class RedemptionResult:
    """What a successful redemption authorises. Prompt 8 consumes this; Prompt 7 only proves it."""

    subscription_id: UUID
    school_id: UUID
    plan_id: UUID
    already_redeemed: bool = False


def redeem_activation_code(
    code: str,
    *,
    now: datetime,
    expected_school_id: UUID | None = None,
    redeemed_by_user_id: UUID | None = None,
) -> RedemptionResult:
    """Redeem a code atomically, or fail with one generic error.

    Every failure - unknown code, expired code, revoked code, wrong school, already used - raises the
    same ``NotFoundError``. That is the "generic invalid-code response": a caller cannot use the shape
    of the error to probe which codes exist. The redeemed row is the record, not a delete.

    The refusal is raised *after* the transaction commits, so the one failure that writes - marking an
    expired code ``EXPIRED`` - is not undone by the exception that reports it. The lock is held until
    the write is durable, so a concurrent redemption still cannot slip between the read and the write.
    """
    try:
        digest = codes.activation_code_digest(code)
    except codes.ActivationCodeError as exc:
        raise NotFoundError("activation code is invalid") from exc
    result: RedemptionResult | None = None
    with transaction.atomic():
        row = (
            SubscriptionActivationCode.objects.select_for_update().filter(code_hash=digest).first()
        )
        if (
            row is not None
            and row.status == SubscriptionActivationCode.Status.ISSUED
            and (expected_school_id is None or row.school_id == expected_school_id)
        ):
            if row.expires_at is not None and row.expires_at <= now:
                row.status = SubscriptionActivationCode.Status.EXPIRED
                row.save(update_fields=["status"])
            else:
                row.status = SubscriptionActivationCode.Status.REDEEMED
                row.redeemed_at = now
                row.redeemed_by_id = redeemed_by_user_id
                row.save(update_fields=["status", "redeemed_at", "redeemed_by"])
                subscription = Subscription.objects.get(id=row.subscription_id)
                result = RedemptionResult(
                    subscription_id=subscription.id,
                    school_id=row.school_id,
                    plan_id=subscription.plan_id,
                )
    if result is None:
        raise NotFoundError("activation code is invalid")
    return result


def revoke_activation_code(
    principal: Principal, *, code_id: UUID, reason: str, now: datetime
) -> SubscriptionActivationCode:
    """Revoke an unredeemed code. A redeemed code is history and is not revoked."""
    _authorize(principal, PROVISION_TENANT, now=now)
    reason = reason.strip()
    if not reason:
        raise ConflictError("a typed reason is required to revoke an activation code")
    with transaction.atomic():
        row = cast(
            SubscriptionActivationCode,
            SubscriptionActivationCode.objects.select_for_update().get(id=code_id),
        )
        if row.status == SubscriptionActivationCode.Status.REDEEMED:
            raise ConflictError("a redeemed code cannot be revoked")
        if row.status == SubscriptionActivationCode.Status.REVOKED:
            return row
        row.status = SubscriptionActivationCode.Status.REVOKED
        row.revoked_at = now
        row.revoked_reason = reason
        row.save(update_fields=["status", "revoked_at", "revoked_reason"])
        return row
