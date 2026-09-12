"""Control-plane subscription models (Prompt 7).

These tables are platform-scoped: they belong to a `School`, but they are not tenant-owned data and
carry no row-level-security policy. A school cannot read its own subscription through the tenant
plane; billing is a control-plane view. That is deliberate (SUBSCRIPTIONS section 2): the invoice the
operator issues and the price snapshot it preserves are not the school's to mutate, and the school's
own fee records live in `domains/finance`, which this module never touches (PD-021).

Money is integer minor units with an explicit currency (ADR-0005). A `float` never appears in this
module; `unit_price_minor`, `amount_minor` and `amount_paid_minor` are integers and every derived
amount is integer multiplication.

Naming follows `docs/database/ERD.md` section 10 where that section speaks. Fields ERD section 10 does
not yet carry - `licensed_quantity`, the payment table and the activation code - are named in the ERD
in the same change (see the module docstring of `services.py` for the flow they implement).
"""

from __future__ import annotations

import uuid
from typing import Any, ClassVar

from django.db import models  # type: ignore[import-untyped]
from django.utils import timezone  # type: ignore[import-untyped]


class PricingModel(models.TextChoices):  # type: ignore[misc]
    PER_STUDENT = "per_student"
    FIXED = "fixed"
    ENTERPRISE = "enterprise"


class Plan(models.Model):  # type: ignore[misc]
    """A sellable subscription plan. `unit_price_minor` is the list price, not a charged price.

    The price actually charged is snapshotted onto the invoice and the subscription period when they
    are created, so editing this row cannot rewrite a historical charge (INT-034).
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    code = models.SlugField(max_length=64, unique=True)
    pricing_model = models.CharField(
        max_length=32, choices=PricingModel.choices, default=PricingModel.PER_STUDENT
    )
    unit_price_minor = models.PositiveBigIntegerField(default=0)
    currency = models.CharField(max_length=3, default="NGN")
    # The billed term length is plan configuration, never a literal in the activation logic (the
    # configurability rule: the platform defines the capability, the plan defines its shape).
    billing_period_days = models.PositiveIntegerField(default=365)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "saas_plan"


class PlanEntitlement(models.Model):  # type: ignore[misc]
    """A module grant a plan confers, with an optional quota. `quota` is a licence count, not usage."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    plan = models.ForeignKey(Plan, on_delete=models.PROTECT, related_name="entitlements")
    module_key = models.CharField(max_length=64)
    quota = models.PositiveBigIntegerField(null=True, blank=True)

    class Meta:
        db_table = "saas_plan_entitlement"
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(
                fields=["plan", "module_key"], name="saas_plan_entitlement_plan_module_uniq"
            )
        ]


class Subscription(models.Model):  # type: ignore[misc]
    class Status(models.TextChoices):  # type: ignore[misc]
        TRIAL = "trial"
        ACTIVE = "active"
        PAST_DUE = "past_due"
        GRACE = "grace"
        SUSPENDED = "suspended"
        CANCELLED = "cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    school = models.ForeignKey(
        "tenancy.School", on_delete=models.PROTECT, related_name="subscriptions"
    )
    plan = models.ForeignKey(Plan, on_delete=models.PROTECT, related_name="subscriptions")
    status = models.CharField(max_length=32, choices=Status.choices, default=Status.TRIAL)
    # PD-050: the platform knows the licensed seat count. It deliberately does not know how many
    # students are active, because metering is deferred; usage is unavailable, never a fabricated 0.
    licensed_quantity = models.PositiveBigIntegerField(default=0)
    # A per-student plan cannot be activated or issued a code from an unverified payment. An
    # enterprise/fixed agreement settled outside the checkout flow can set this false.
    requires_prepayment = models.BooleanField(default=True)
    currency = models.CharField(max_length=3, default="NGN")
    starts_on = models.DateField(null=True, blank=True)
    ends_on = models.DateField(null=True, blank=True)
    grace_days = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(default=timezone.now)
    activated_at = models.DateTimeField(null=True, blank=True)
    suspended_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "saas_subscription"
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "id"], name="saas_subscription_school_idx"),
            models.Index(fields=["status", "id"], name="saas_subscription_status_idx"),
        ]


class SubscriptionPeriod(models.Model):  # type: ignore[misc]
    """One billed term. The price and quantity are snapshotted here, so a later plan edit is inert."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    subscription = models.ForeignKey(Subscription, on_delete=models.PROTECT, related_name="periods")
    sequence = models.PositiveIntegerField()
    starts_on = models.DateField()
    ends_on = models.DateField()
    licensed_quantity = models.PositiveBigIntegerField()
    unit_price_minor = models.PositiveBigIntegerField()
    currency = models.CharField(max_length=3)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "saas_subscription_period"
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(
                fields=["subscription", "sequence"], name="saas_subscription_period_sequence_uniq"
            ),
            models.CheckConstraint(
                condition=models.Q(ends_on__gte=models.F("starts_on")),
                name="saas_subscription_period_ends_after_starts",
            ),
        ]


class SaaSInvoice(models.Model):  # type: ignore[misc]
    """An invoice for one subscription period.

    PD-051 fixes the six states and the legal transitions between them. `status` is never assigned by
    a client and `PAID`/`PARTIALLY_PAID` are derived from the authoritative payment allocation, not
    typed in. `VOID` preserves the row and its history; there is no delete (ADR-0017).
    """

    class Status(models.TextChoices):  # type: ignore[misc]
        DRAFT = "draft"
        ISSUED = "issued"
        PARTIALLY_PAID = "partially_paid"
        PAID = "paid"
        OVERDUE = "overdue"
        VOID = "void"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    subscription = models.ForeignKey(
        Subscription, on_delete=models.PROTECT, related_name="invoices"
    )
    number = models.CharField(max_length=32, unique=True)
    status = models.CharField(max_length=32, choices=Status.choices, default=Status.DRAFT)
    amount_minor = models.PositiveBigIntegerField()
    amount_paid_minor = models.PositiveBigIntegerField(default=0)
    currency = models.CharField(max_length=3)
    # The charged price at transaction time. Historical invoices preserve it; a later price change
    # walks forward only (INT-034, SUBSCRIPTIONS section 6).
    price_at_transaction_minor = models.PositiveBigIntegerField()
    created_at = models.DateTimeField(default=timezone.now)
    issued_at = models.DateTimeField(null=True, blank=True)
    due_on = models.DateField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    voided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "saas_invoice"
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["subscription", "id"], name="saas_invoice_subscription_idx")
        ]


class SaaSPayment(models.Model):  # type: ignore[misc]
    """A payment recorded against a subscription, and the platform operator who verified it.

    Recording and verification are separate authorities (PD-052) and separate rows of history. A
    recorded payment is a claim, not money: it cannot activate a subscription and it cannot authorise
    an activation code until a second, separately-permissioned operator marks it VERIFIED. The
    `(subscription, reference)` constraint makes a duplicate double-post impossible at the database
    layer, so two concurrent recordings of one bank reference cannot both succeed.
    """

    class Method(models.TextChoices):  # type: ignore[misc]
        BANK_TRANSFER = "bank_transfer"
        CASH = "cash"
        CHEQUE = "cheque"
        OTHER = "other"

    class Status(models.TextChoices):  # type: ignore[misc]
        RECORDED = "recorded"
        VERIFIED = "verified"
        REJECTED = "rejected"
        REVERSED = "reversed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    subscription = models.ForeignKey(
        Subscription, on_delete=models.PROTECT, related_name="payments"
    )
    invoice = models.ForeignKey(
        SaaSInvoice, null=True, blank=True, on_delete=models.PROTECT, related_name="payments"
    )
    amount_minor = models.PositiveBigIntegerField()
    currency = models.CharField(max_length=3)
    method = models.CharField(max_length=32, choices=Method.choices, default=Method.BANK_TRANSFER)
    reference = models.CharField(max_length=128)
    status = models.CharField(max_length=32, choices=Status.choices, default=Status.RECORDED)
    # The typed reason of the **[R]** marker on the money permissions (PERMISSION-MATRIX section 14):
    # the recorder says why this money is being booked. The append-only audit kernel is not installed
    # (APPLICABILITY section 4), so the reason is stored on the row it concerns until that kernel exists,
    # and a database constraint refuses a blank one rather than trusting the caller.
    recording_reason = models.CharField(max_length=255)
    recorded_by = models.ForeignKey(
        "identity.PlatformPrincipal", on_delete=models.PROTECT, related_name="recorded_payments"
    )
    recorded_at = models.DateTimeField(default=timezone.now)
    verified_by = models.ForeignKey(
        "identity.PlatformPrincipal",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="verified_payments",
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    verification_note = models.CharField(max_length=255, blank=True, default="")
    reversed_at = models.DateTimeField(null=True, blank=True)
    reversal_reason = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        db_table = "saas_payment"
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(
                fields=["subscription", "reference"],
                name="saas_payment_subscription_reference_uniq",
            ),
            models.CheckConstraint(
                condition=models.Q(amount_minor__gt=0), name="saas_payment_amount_positive"
            ),
            # Recording a payment is an **[R]** action: the reason is required, and the database is
            # the last place that can refuse a blank one.
            models.CheckConstraint(
                condition=~models.Q(recording_reason=""),
                name="saas_payment_recording_reason_required",
            ),
            # Reversal is reason-mandatory (10-AUDIT section 5). A reversed row without a reason is
            # incoherent history, so the transition itself is constrained.
            models.CheckConstraint(
                condition=~models.Q(status="reversed") | ~models.Q(reversal_reason=""),
                name="saas_payment_reversal_reason_required",
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["subscription", "status"], name="saas_payment_sub_status_idx")
        ]


class SubscriptionActivationCode(models.Model):  # type: ignore[misc]
    """A single-use, expiring code that authorises provisioning for one intended subscription.

    The code is stored only as a keyed hash, never in plaintext: possession of the database is not
    possession of a redeemable code. Redemption is an atomic conditional update, so the same code
    cannot be redeemed twice even by two concurrent requests. A code grants no platform authority and
    is not an authentication credential (SUBSCRIPTIONS section 9); it is one provisioning mechanism,
    and Prompt 8 decides what a successful redemption is allowed to create.
    """

    class Status(models.TextChoices):  # type: ignore[misc]
        ISSUED = "issued"
        REDEEMED = "redeemed"
        REVOKED = "revoked"
        EXPIRED = "expired"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    subscription = models.ForeignKey(
        Subscription, on_delete=models.PROTECT, related_name="activation_codes"
    )
    # The intended school is part of the code's identity: a code issued for one school cannot provision
    # another, so an intercepted code is not a wildcard.
    school = models.ForeignKey(
        "tenancy.School", on_delete=models.PROTECT, related_name="activation_codes"
    )
    code_hash = models.CharField(max_length=128, unique=True)
    status = models.CharField(max_length=32, choices=Status.choices, default=Status.ISSUED)
    issued_by = models.ForeignKey(
        "identity.PlatformPrincipal",
        on_delete=models.PROTECT,
        related_name="issued_activation_codes",
    )
    issued_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField(null=True, blank=True)
    redeemed_at = models.DateTimeField(null=True, blank=True)
    redeemed_by = models.ForeignKey(
        "identity.User",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="redeemed_activation_codes",
    )
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_reason = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        db_table = "saas_subscription_activation_code"
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["subscription", "status"], name="saas_activation_sub_status_idx")
        ]
