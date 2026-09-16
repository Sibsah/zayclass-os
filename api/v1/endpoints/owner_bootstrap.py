"""Owner-invitation bootstrap endpoints (ADR-0025).

The invited first owner is carried through this pre-membership journey before any ``SCHOOL_MEMBERSHIP``
exists. These handlers are thin: each opens or advances the bootstrap through
``domains.organization.bootstrap`` and writes the rotated one-time bootstrap secret to an HttpOnly
cookie. They never build a principal, never read a permission and never touch a model directly
(ARC-006).

Route classification: every route here must be reachable *without* a tenant principal, so each view
name is listed in ``settings.TENANT_OPTIONAL_ROUTE_NAMES``. The bootstrap never becomes a tenant
principal: the session it establishes at acceptance is the ordinary tenant session, issued later by
login, and the bootstrap cookie is meaningless to every other route (ADR-0025 section 5).
"""

from __future__ import annotations

from typing import Any

from django.http import HttpRequest, HttpResponse  # type: ignore[import-untyped]
from ninja import Router, Schema

from domains.organization import bootstrap
from platform_core.common.errors import UnauthorizedError
from platform_core.identity.authentication import utcnow
from platform_core.identity.owner_bootstrap import (
    bootstrap_cookie_name,
    clear_bootstrap_cookie,
    set_bootstrap_cookie,
)
from platform_core.identity.rate_limits import RateLimitKey, default_rate_limiter

router = Router(tags=["owner-bootstrap"])

_BOOTSTRAP_KEYS = RateLimitKey("tenant")


class OpenIn(Schema):
    invitation_token: str


class VerifyEmailIn(Schema):
    bootstrap: str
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


def _bootstrap_token(request: HttpRequest) -> str:
    token = str(request.COOKIES.get(bootstrap_cookie_name(), "") or "")
    if not token:
        raise UnauthorizedError("Authentication required")
    return token


@router.post("/open", auth=None)
def owner_bootstrap_open(
    request: HttpRequest, response: HttpResponse, payload: OpenIn
) -> dict[str, str]:
    """Open the bootstrap from a pending invitation and set the one-time bootstrap cookie.

    A caller that holds no valid invitation gets the same non-disclosing failure as any other here.
    """
    opened = bootstrap.open_bootstrap(
        host=request.get_host(),
        invitation_token=payload.invitation_token,
        now=utcnow(),
        limiter=default_rate_limiter(),
        keys=_BOOTSTRAP_KEYS,
        source_address=_client_ip(request),
    )
    set_bootstrap_cookie(response, opened.token)
    return {"school_name": opened.school.name, "status": "opened"}


@router.get("/status", auth=None)
def owner_bootstrap_status(request: HttpRequest) -> dict[str, Any]:
    """The bootstrap's own display state for the journey UI. Exposes no id, key or secret."""
    status = bootstrap.describe_bootstrap(
        host=request.get_host(), bootstrap_token=_bootstrap_token(request), now=utcnow()
    )
    return {
        "school_name": status.school_name,
        "assurance": status.assurance.value,
        "email_verified": status.email_verified,
        "authenticated": status.authenticated,
        "mfa_satisfied": status.mfa_satisfied,
        "existing_account": status.existing_account,
    }


@router.post("/email-challenge", auth=None)
def owner_bootstrap_email_challenge(request: HttpRequest) -> dict[str, str]:
    """Send the separate email-control challenge. Invitation possession never satisfies it."""
    state = bootstrap.request_email_verification(
        host=request.get_host(),
        bootstrap_token=_bootstrap_token(request),
        now=utcnow(),
        limiter=default_rate_limiter(),
        keys=_BOOTSTRAP_KEYS,
    )
    return {"delivery_state": state.value}


@router.post("/verify-email", auth=None)
def owner_bootstrap_verify_email(
    request: HttpRequest, response: HttpResponse, payload: VerifyEmailIn
) -> dict[str, str]:
    """Consume the email-control challenge from the delivered link and advance assurance.

    The bootstrap secret is taken from the link as well as the cookie, because the recipient may open
    the link in a different browser; the challenge is the secret that proves control of the address.
    """
    rotated = bootstrap.verify_email_challenge(
        host=request.get_host(),
        bootstrap_token=payload.bootstrap,
        challenge_token=payload.challenge,
        now=utcnow(),
    )
    set_bootstrap_cookie(response, rotated.token)
    return {"status": "verified", "assurance": rotated.context.assurance.value}


@router.post("/authenticate", auth=None)
def owner_bootstrap_authenticate(
    request: HttpRequest, response: HttpResponse, payload: AuthenticateIn
) -> dict[str, str]:
    """Authenticate the intended recipient's existing account inside the bootstrap."""
    rotated = bootstrap.authenticate_existing_user(
        host=request.get_host(),
        bootstrap_token=_bootstrap_token(request),
        email=payload.email,
        password=payload.password,
        now=utcnow(),
        limiter=default_rate_limiter(),
        keys=_BOOTSTRAP_KEYS,
        source_address=_client_ip(request),
    )
    set_bootstrap_cookie(response, rotated.token)
    return {"status": "authenticated", "assurance": rotated.context.assurance.value}


@router.post("/mfa", auth=None)
def owner_bootstrap_mfa(
    request: HttpRequest, response: HttpResponse, payload: MfaIn
) -> dict[str, str]:
    """Satisfy owner-sensitivity MFA and fresh step-up on an already-authenticated bootstrap."""
    rotated = bootstrap.satisfy_bootstrap_mfa(
        host=request.get_host(),
        bootstrap_token=_bootstrap_token(request),
        now=utcnow(),
        limiter=default_rate_limiter(),
        keys=_BOOTSTRAP_KEYS,
        totp=payload.code,
        recovery_code=payload.recovery_code,
    )
    set_bootstrap_cookie(response, rotated.token)
    return {"status": "stepped_up", "assurance": rotated.context.assurance.value}


@router.post("/account", auth=None)
def owner_bootstrap_account(
    request: HttpRequest, response: HttpResponse, payload: AccountIn
) -> dict[str, str]:
    """Establish the invited account after email control is proven, then enrol a first factor.

    Account creation by possession of the invitation secret is refused: the email-control challenge
    must be complete first. The returned provisioning material is shown exactly once and confers no
    authority until a current code is verified.
    """
    enrollment = bootstrap.establish_new_user(
        host=request.get_host(),
        bootstrap_token=_bootstrap_token(request),
        password=payload.password,
        now=utcnow(),
        limiter=default_rate_limiter(),
        keys=_BOOTSTRAP_KEYS,
        source_address=_client_ip(request),
    )
    set_bootstrap_cookie(response, enrollment.token)
    return {"secret": enrollment.material.secret, "otpauth_uri": enrollment.material.otpauth_uri}


@router.post("/account/mfa", auth=None)
def owner_bootstrap_account_mfa(
    request: HttpRequest, response: HttpResponse, payload: CodeIn
) -> dict[str, str]:
    """Activate the new user's first factor and record owner-sensitivity assurance."""
    rotated = bootstrap.verify_new_user_mfa(
        host=request.get_host(),
        bootstrap_token=_bootstrap_token(request),
        code=payload.code,
        now=utcnow(),
        limiter=default_rate_limiter(),
        keys=_BOOTSTRAP_KEYS,
    )
    set_bootstrap_cookie(response, rotated.token)
    return {"status": "stepped_up", "assurance": rotated.context.assurance.value}


@router.post("/accept", auth=None)
def owner_bootstrap_accept(request: HttpRequest, response: HttpResponse) -> dict[str, str]:
    """Commit acceptance: the one atomic transaction that establishes owner authority.

    On success the bootstrap and invitation are consumed and the bootstrap cookie is cleared. Ordinary
    tenant authentication is available from this point; this route mints no session itself.
    """
    acceptance = bootstrap.accept_owner_bootstrap(
        host=request.get_host(),
        bootstrap_token=_bootstrap_token(request),
        now=utcnow(),
    )
    clear_bootstrap_cookie(response)
    return {"status": "accepted", "school_name": acceptance.school.name}
