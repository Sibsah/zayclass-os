"""Staff-invitation claim endpoints (PD-064).

The invited staff member is carried through this pre-membership journey before any ``SCHOOL_MEMBERSHIP``
exists. These handlers are thin: each opens or advances the claim through
``domains.enrollment.staff_claim`` and writes the rotated one-time claim secret to an HttpOnly cookie.
They never build a principal, never read a permission and never touch a model directly (ARC-006).

Route classification: every route here must be reachable *without* a tenant principal, so each view name
is listed in ``settings.TENANT_OPTIONAL_ROUTE_NAMES``. The claim never becomes a tenant principal: the
session it establishes at acceptance is the ordinary tenant session, issued later by login, and the claim
cookie is meaningless to every other route. The school is resolved from the host, never a request body
(TEN-038).
"""

from __future__ import annotations

from typing import Any

from django.http import HttpRequest, HttpResponse  # type: ignore[import-untyped]
from ninja import Router, Schema

from domains.enrollment import staff_claim
from platform_core.common.errors import UnauthorizedError
from platform_core.identity.authentication import utcnow
from platform_core.identity.rate_limits import RateLimitKey, default_rate_limiter

router = Router(tags=["staff-claim"])

_CLAIM_KEYS = RateLimitKey("tenant")


class OpenIn(Schema):
    invitation_token: str


class VerifyEmailIn(Schema):
    claim: str
    challenge: str


class AuthenticateIn(Schema):
    email: str
    password: str


class MfaIn(Schema):
    code: str = ""
    recovery_code: str = ""


class AccountIn(Schema):
    password: str


class CodeIn(Schema):
    code: str


def _client_ip(request: HttpRequest) -> str:
    return str(request.META.get("REMOTE_ADDR", ""))


def _claim_token(request: HttpRequest) -> str:
    token = str(request.COOKIES.get(staff_claim.staff_claim_cookie_name(), "") or "")
    if not token:
        raise UnauthorizedError("Authentication required")
    return token


@router.post("/staff/invitations/claim/open", auth=None)
def staff_claim_open(
    request: HttpRequest, response: HttpResponse, payload: OpenIn
) -> dict[str, str]:
    """Open the claim from a pending invitation and set the one-time claim cookie."""
    opened = staff_claim.open_staff_claim(
        host=request.get_host(),
        invitation_token=payload.invitation_token,
        now=utcnow(),
        limiter=default_rate_limiter(),
        keys=_CLAIM_KEYS,
        source_address=_client_ip(request),
    )
    staff_claim.set_staff_claim_cookie(response, opened.token)
    return {"school_name": opened.school.name, "status": "opened"}


@router.get("/staff/invitations/claim/status", auth=None)
def staff_claim_status(request: HttpRequest) -> dict[str, Any]:
    """The claim's own display state for the journey UI. Exposes no id, key or secret."""
    status = staff_claim.describe_staff_claim(
        host=request.get_host(), claim_token=_claim_token(request), now=utcnow()
    )
    return {
        "school_name": status.school_name,
        "recipient_name": status.recipient_name,
        "job_title": status.job_title,
        "responsibilities": list(status.responsibilities),
        "assurance": status.assurance.value,
        "email_verified": status.email_verified,
        "authenticated": status.authenticated,
        "mfa_satisfied": status.mfa_satisfied,
        "existing_account": status.existing_account,
    }


@router.post("/staff/invitations/claim/email-challenge", auth=None)
def staff_claim_email_challenge(request: HttpRequest) -> dict[str, str]:
    """Send the separate email-control challenge. Invitation possession never satisfies it."""
    state = staff_claim.request_staff_email_verification(
        host=request.get_host(),
        claim_token=_claim_token(request),
        now=utcnow(),
        limiter=default_rate_limiter(),
        keys=_CLAIM_KEYS,
    )
    return {"delivery_state": state.value}


@router.post("/staff/invitations/claim/verify-email", auth=None)
def staff_claim_verify_email(
    request: HttpRequest, response: HttpResponse, payload: VerifyEmailIn
) -> dict[str, str]:
    """Consume the email-control challenge from the delivered link and advance assurance.

    The claim secret is taken from the link as well as the cookie, because the recipient may open the
    link in a different browser; the challenge is the secret that proves control of the address.
    """
    rotated = staff_claim.verify_staff_email_challenge(
        host=request.get_host(),
        claim_token=payload.claim,
        challenge_token=payload.challenge,
        now=utcnow(),
    )
    staff_claim.set_staff_claim_cookie(response, rotated.token)
    return {"status": "verified", "assurance": rotated.context.assurance.value}


@router.post("/staff/invitations/claim/authenticate", auth=None)
def staff_claim_authenticate(
    request: HttpRequest, response: HttpResponse, payload: AuthenticateIn
) -> dict[str, str]:
    """Authenticate the intended recipient's existing account inside the claim."""
    rotated = staff_claim.authenticate_existing_staff_user(
        host=request.get_host(),
        claim_token=_claim_token(request),
        email=payload.email,
        password=payload.password,
        now=utcnow(),
        limiter=default_rate_limiter(),
        keys=_CLAIM_KEYS,
        source_address=_client_ip(request),
    )
    staff_claim.set_staff_claim_cookie(response, rotated.token)
    return {"status": "authenticated", "assurance": rotated.context.assurance.value}


@router.post("/staff/invitations/claim/mfa", auth=None)
def staff_claim_mfa(request: HttpRequest, response: HttpResponse, payload: MfaIn) -> dict[str, str]:
    """Satisfy the staff MFA policy and fresh step-up on an already-authenticated claim."""
    rotated = staff_claim.satisfy_staff_claim_mfa(
        host=request.get_host(),
        claim_token=_claim_token(request),
        now=utcnow(),
        limiter=default_rate_limiter(),
        keys=_CLAIM_KEYS,
        totp=payload.code,
        recovery_code=payload.recovery_code,
    )
    staff_claim.set_staff_claim_cookie(response, rotated.token)
    return {"status": "stepped_up", "assurance": rotated.context.assurance.value}


@router.post("/staff/invitations/claim/account", auth=None)
def staff_claim_account(
    request: HttpRequest, response: HttpResponse, payload: AccountIn
) -> dict[str, str]:
    """Establish the invited account after email control is proven, then enrol a first factor.

    The returned provisioning material is shown exactly once and confers no authority until a current
    code is verified.
    """
    enrollment = staff_claim.establish_new_staff_user(
        host=request.get_host(),
        claim_token=_claim_token(request),
        password=payload.password,
        now=utcnow(),
        limiter=default_rate_limiter(),
        keys=_CLAIM_KEYS,
        source_address=_client_ip(request),
    )
    staff_claim.set_staff_claim_cookie(response, enrollment.token)
    return {"secret": enrollment.material.secret, "otpauth_uri": enrollment.material.otpauth_uri}


@router.post("/staff/invitations/claim/account/mfa", auth=None)
def staff_claim_account_mfa(
    request: HttpRequest, response: HttpResponse, payload: CodeIn
) -> dict[str, str]:
    """Activate the new user's first factor and record staff-sensitivity assurance."""
    rotated = staff_claim.verify_new_staff_user_mfa(
        host=request.get_host(),
        claim_token=_claim_token(request),
        code=payload.code,
        now=utcnow(),
        limiter=default_rate_limiter(),
        keys=_CLAIM_KEYS,
    )
    staff_claim.set_staff_claim_cookie(response, rotated.token)
    return {"status": "stepped_up", "assurance": rotated.context.assurance.value}


@router.post("/staff/invitations/claim/accept", auth=None)
def staff_claim_accept(request: HttpRequest, response: HttpResponse) -> dict[str, str]:
    """Commit acceptance: the one atomic transaction that establishes staff authority.

    On success the claim and invitation are consumed and the claim cookie is cleared. Ordinary tenant
    authentication is available from this point; this route mints no session itself.
    """
    acceptance = staff_claim.accept_staff_claim(
        host=request.get_host(),
        claim_token=_claim_token(request),
        now=utcnow(),
    )
    staff_claim.clear_staff_claim_cookie(response)
    return {"status": "accepted", "school_name": acceptance.school.name}
