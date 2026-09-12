"""Wire-format presentation for control-plane subscription records.

Serialisation lives beside the module that owns the fields, not in the HTTP layer, because the API
layer is forbidden from importing a model module: interface code calls a service (ARC-006). The
handler receives plain dictionaries and never touches a model class, so a field rename cannot reach
into an endpoint, and a payload cannot quietly expose a field a permission did not intend to expose.

The activation-code presenter deliberately omits the plaintext. By the time it runs, the plaintext
exists only in the issuance response that the service returned; the stored digest is not a code.
"""

from __future__ import annotations

from typing import Any

from control_plane.subscriptions.models import (
    Plan,
    SaaSInvoice,
    SaaSPayment,
    Subscription,
    SubscriptionActivationCode,
)


def plan_payload(plan: Plan) -> dict[str, Any]:
    return {
        "id": str(plan.id),
        "name": plan.name,
        "code": plan.code,
        "pricing_model": plan.pricing_model,
        "unit_price_minor": int(plan.unit_price_minor),
        "currency": plan.currency,
        "billing_period_days": int(plan.billing_period_days),
        "is_active": bool(plan.is_active),
    }


def subscription_payload(subscription: Subscription) -> dict[str, Any]:
    return {
        "id": str(subscription.id),
        "school_id": str(subscription.school_id),
        "plan_id": str(subscription.plan_id),
        "status": subscription.status,
        # PD-050: the licensed quantity is known; active usage is not metered and is never reported as
        # a fabricated zero. It is simply absent from the payload.
        "licensed_quantity": int(subscription.licensed_quantity),
        "requires_prepayment": bool(subscription.requires_prepayment),
        "currency": subscription.currency,
        "starts_on": subscription.starts_on.isoformat() if subscription.starts_on else None,
        "ends_on": subscription.ends_on.isoformat() if subscription.ends_on else None,
    }


def payment_payload(payment: SaaSPayment) -> dict[str, Any]:
    return {
        "id": str(payment.id),
        "subscription_id": str(payment.subscription_id),
        "invoice_id": str(payment.invoice_id) if payment.invoice_id else None,
        "amount_minor": int(payment.amount_minor),
        "currency": payment.currency,
        "method": payment.method,
        "reference": payment.reference,
        "status": payment.status,
        "recorded_at": payment.recorded_at.isoformat(),
        "verified_at": payment.verified_at.isoformat() if payment.verified_at else None,
        "reversed_at": payment.reversed_at.isoformat() if payment.reversed_at else None,
    }


def invoice_payload(invoice: SaaSInvoice) -> dict[str, Any]:
    return {
        "id": str(invoice.id),
        "number": invoice.number,
        "status": invoice.status,
        "amount_minor": int(invoice.amount_minor),
        "amount_paid_minor": int(invoice.amount_paid_minor),
        "currency": invoice.currency,
        "price_at_transaction_minor": int(invoice.price_at_transaction_minor),
    }


def activation_code_payload(code: SubscriptionActivationCode) -> dict[str, Any]:
    return {
        "id": str(code.id),
        "subscription_id": str(code.subscription_id),
        "school_id": str(code.school_id),
        "status": code.status,
        "issued_at": code.issued_at.isoformat(),
        "expires_at": code.expires_at.isoformat() if code.expires_at else None,
        "redeemed_at": code.redeemed_at.isoformat() if code.redeemed_at else None,
    }
