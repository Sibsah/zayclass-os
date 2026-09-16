"""Control-plane school provisioning endpoint (ADR-0023 section 2, ADR-0025).

Provisioning a school and binding its first intended owner is a platform action. The handler is thin:
it resolves the caller's platform session to a policy principal, calls the organization service and
submits the invitation message. It creates no membership and no owner authority; the invited person
holds none until they complete the bootstrap and accept.
"""

from __future__ import annotations

from typing import Any

from django.http import HttpRequest  # type: ignore[import-untyped]
from ninja import Router, Schema

from control_plane.subscriptions.services import principal_from_session
from domains.organization import bootstrap
from domains.organization import services as organization_services
from platform_core.common.errors import UnauthorizedError
from platform_core.identity.authentication import utcnow

router = Router(tags=["platform-organization"])


class ProvisionSchoolIn(Schema):
    name: str
    slug: str
    recipient_email: str
    reason: str
    timezone: str = "Africa/Lagos"
    default_currency: str = "NGN"


def _principal(request: HttpRequest) -> Any:
    session = getattr(request, "platform_session", None)
    if session is None:
        raise UnauthorizedError("Authentication required")
    return principal_from_session(session)


@router.post("/schools")
def provision_school(request: HttpRequest, payload: ProvisionSchoolIn) -> dict[str, Any]:
    """Provision a school and bind one pending intended-owner invitation.

    Authority is ``platform.provision_tenant`` on a platform principal with MFA and fresh step-up
    (ADR-0023 section 2, ADR-0013). The invitation secret is emitted once, in the delivered message,
    never in this response or a log; the delivery state is reported honestly (ADR-0020).
    """
    principal = _principal(request)
    now = utcnow()
    provisioned = organization_services.provision_school_with_owner_invitation(
        principal,
        name=payload.name,
        slug=payload.slug,
        recipient_email=payload.recipient_email,
        reason=payload.reason,
        now=now,
        timezone=payload.timezone,
        default_currency=payload.default_currency,
    )
    delivery = bootstrap.send_invitation_email(
        school=provisioned.school,
        recipient_email=payload.recipient_email,
        token=provisioned.token,
        host=request.get_host(),
        now=now,
    )
    return {
        "school_slug": provisioned.school.slug,
        "school_status": provisioned.school.status,
        "invitation_status": provisioned.invitation.status,
        "delivery_state": delivery.value,
    }
