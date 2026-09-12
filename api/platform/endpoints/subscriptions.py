"""Control-plane subscription endpoints (Prompt 7).

Every handler is thin: it resolves the platform session to a policy principal, calls one service and
serialises the result through ``presenters``. No handler decides money, checks a role name, imports a
model or writes to a table directly (ARC-006); the authority and the state machine live in
``control_plane/subscriptions/services.py``.

Redemption of an activation code is deliberately *not* exposed here. Prompt 7 proves the code is
single-use, bound to its school and authorises a stated result; Prompt 8 owns the onboarding flow that
consumes it, and adding a public redeem route before that flow exists would be an entry point with no
owner. The service is present and tested, and the route arrives with its caller.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from django.http import HttpRequest  # type: ignore[import-untyped]
from ninja import Router, Schema

from control_plane.subscriptions import presenters, services
from platform_core.common.errors import UnauthorizedError
from platform_core.identity.authentication import utcnow

router = Router(tags=["platform-subscriptions"])


class CreateSubscriptionIn(Schema):
    school_id: UUID
    plan_id: UUID
    licensed_quantity: int = 0
    requires_prepayment: bool = True


class RecordPaymentIn(Schema):
    amount_minor: int
    currency: str
    reference: str
    reason: str
    method: str = services.DEFAULT_PAYMENT_METHOD
    invoice_id: UUID | None = None


class NoteIn(Schema):
    note: str = ""


class ReasonIn(Schema):
    reason: str


class ActivationCodeIn(Schema):
    expires_at: datetime | None = None


def _principal(request: HttpRequest) -> Any:
    session = getattr(request, "platform_session", None)
    if session is None:
        raise UnauthorizedError("Authentication required")
    return services.principal_from_session(session)


@router.get("/plans")
def list_plans(request: HttpRequest) -> list[dict[str, Any]]:
    principal = _principal(request)
    return [presenters.plan_payload(plan) for plan in services.list_plans(principal, now=utcnow())]


@router.get("/subscriptions")
def list_subscriptions(request: HttpRequest) -> list[dict[str, Any]]:
    principal = _principal(request)
    rows = services.list_subscriptions(principal, now=utcnow())
    return [presenters.subscription_payload(row) for row in rows]


@router.post("/subscriptions")
def create_subscription(request: HttpRequest, payload: CreateSubscriptionIn) -> dict[str, Any]:
    principal = _principal(request)
    subscription = services.create_subscription(
        principal,
        school_id=payload.school_id,
        plan_id=payload.plan_id,
        licensed_quantity=payload.licensed_quantity,
        requires_prepayment=payload.requires_prepayment,
        now=utcnow(),
    )
    return presenters.subscription_payload(subscription)


@router.get("/subscriptions/{subscription_id}/payments")
def list_payments(request: HttpRequest, subscription_id: UUID) -> list[dict[str, Any]]:
    principal = _principal(request)
    rows = services.list_payments(principal, subscription_id, now=utcnow())
    return [presenters.payment_payload(row) for row in rows]


@router.get("/subscriptions/{subscription_id}/invoices")
def list_invoices(request: HttpRequest, subscription_id: UUID) -> list[dict[str, Any]]:
    principal = _principal(request)
    rows = services.list_invoices(principal, subscription_id, now=utcnow())
    return [presenters.invoice_payload(row) for row in rows]


@router.post("/subscriptions/{subscription_id}/payments")
def record_payment(
    request: HttpRequest, subscription_id: UUID, payload: RecordPaymentIn
) -> dict[str, Any]:
    """Record a received payment as a claim. This does not verify it and does not activate anything."""
    principal = _principal(request)
    payment = services.record_payment(
        principal,
        subscription_id=subscription_id,
        amount_minor=payload.amount_minor,
        currency=payload.currency,
        reference=payload.reference,
        reason=payload.reason,
        method=payload.method,
        invoice_id=payload.invoice_id,
        now=utcnow(),
    )
    return presenters.payment_payload(payment)


@router.post("/payments/{payment_id}/verify")
def verify_payment(request: HttpRequest, payment_id: UUID, payload: NoteIn) -> dict[str, Any]:
    """Verify a recorded payment. A separate authority from recording (PD-052)."""
    principal = _principal(request)
    payment = services.verify_payment(
        principal, payment_id=payment_id, now=utcnow(), note=payload.note
    )
    return presenters.payment_payload(payment)


@router.post("/payments/{payment_id}/reject")
def reject_payment(request: HttpRequest, payment_id: UUID, payload: ReasonIn) -> dict[str, Any]:
    principal = _principal(request)
    payment = services.reject_payment(
        principal, payment_id=payment_id, reason=payload.reason, now=utcnow()
    )
    return presenters.payment_payload(payment)


@router.post("/payments/{payment_id}/reverse")
def reverse_payment(request: HttpRequest, payment_id: UUID, payload: ReasonIn) -> dict[str, Any]:
    principal = _principal(request)
    payment = services.reverse_payment(
        principal, payment_id=payment_id, reason=payload.reason, now=utcnow()
    )
    return presenters.payment_payload(payment)


@router.post("/subscriptions/{subscription_id}/activation-codes")
def issue_activation_code(
    request: HttpRequest, subscription_id: UUID, payload: ActivationCodeIn
) -> dict[str, Any]:
    """Issue a single-use provisioning code. The plaintext is returned exactly once, here."""
    principal = _principal(request)
    plaintext, code = services.generate_activation_code(
        principal,
        subscription_id=subscription_id,
        now=utcnow(),
        expires_at=payload.expires_at,
    )
    return {"code": plaintext, **presenters.activation_code_payload(code)}


@router.post("/activation-codes/{code_id}/revoke")
def revoke_activation_code(
    request: HttpRequest, code_id: UUID, payload: ReasonIn
) -> dict[str, Any]:
    principal = _principal(request)
    code = services.revoke_activation_code(
        principal, code_id=code_id, reason=payload.reason, now=utcnow()
    )
    return presenters.activation_code_payload(code)
