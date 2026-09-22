"""Tenant-plane authentication and session endpoints.

The handlers do no database work and open no transaction: each calls the identity services, which own
the queries and the transaction boundary (ARC-006). The raw session token is written only to an
HttpOnly cookie and is never echoed in a JSON body, logged, or placed in an error (section 10 of
`docs/architecture/04-AUTHENTICATION.md`).

Route classification: ``auth_login`` is the only route reachable without a principal, so it is named
in ``settings.TENANT_OPTIONAL_ROUTE_NAMES``. Every other route here is tenant-required by default and
fails closed when no active school can be resolved.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, cast
from uuid import UUID

from django.conf import settings  # type: ignore[import-untyped]
from django.http import HttpRequest, HttpResponse  # type: ignore[import-untyped]
from ninja import Router, Schema

from platform_core.authorization import security_context
from platform_core.branding import platform_brand
from platform_core.common.errors import ConflictError, UnauthorizedError
from platform_core.identity import mfa_services, session_services
from platform_core.identity import services as identity_services
from platform_core.identity.authentication import utcnow
from platform_core.identity.middleware import tenant_cookie_name
from platform_core.identity.rate_limits import RateLimitKey, default_rate_limiter

router = Router(tags=["auth"])

_LOGIN_KEYS = RateLimitKey("tenant")


class LoginIn(Schema):
    email: str
    password: str
    totp: str = ""
    recovery_code: str = ""
    device_label: str = ""


class ReauthIn(Schema):
    password: str = ""


class CodeIn(Schema):
    code: str


class StepUpIn(Schema):
    code: str = ""
    recovery_code: str = ""


class PasswordChangeIn(Schema):
    current_password: str
    new_password: str
    confirm_password: str


def _client_ip(request: HttpRequest) -> str:
    return str(request.META.get("REMOTE_ADDR", ""))


def require_session(request: HttpRequest) -> Any:
    session = getattr(request, "auth_session", None)
    if session is None:
        raise UnauthorizedError("Authentication required")
    return session


def require_tenant_user(request: HttpRequest) -> Any:
    user = getattr(request, "auth_user", None)
    if user is None:
        raise UnauthorizedError("Authentication required")
    return user


def bound_school_id(request: HttpRequest) -> UUID:
    """The school the request was bound to, or a uniform authentication failure.

    The id is read from the bound tenant context and never from a body, query string or header, so a
    caller cannot ask for another school's context (CRITICAL SECURITY PRINCIPLE).
    """
    school_id = getattr(request, "active_school_id", None) or getattr(
        getattr(request, "tenant", None), "school_id", None
    )
    if school_id is None:
        raise UnauthorizedError("Authentication required")
    return cast(UUID, school_id)


def _set_session_cookie(response: HttpResponse, token: str, expires_at: datetime) -> None:
    max_age = max(0, int((expires_at - utcnow()).total_seconds()))
    response.set_cookie(
        tenant_cookie_name(),
        token,
        max_age=max_age,
        httponly=True,
        secure=bool(getattr(settings, "SESSION_COOKIE_SECURE", True)),
        samesite=str(getattr(settings, "SESSION_COOKIE_SAMESITE", "Lax")),
        path="/",
    )


def _session_payload(session: Any, *, current_id: UUID | None) -> dict[str, Any]:
    last_seen = session.last_seen_at
    return {
        "id": str(session.id),
        "device_label": session.device_label,
        "created_at": session.created_at.isoformat(),
        "last_seen_at": last_seen.isoformat() if last_seen is not None else None,
        "expires_at": session.expires_at.isoformat(),
        "current": session.id == current_id,
    }


@router.post("/login", auth=None)
def auth_login(request: HttpRequest, response: HttpResponse, payload: LoginIn) -> dict[str, Any]:
    """Authenticate against the host-resolved school and set the session cookie.

    The school is read from the request host, never from the body, so a caller cannot select a school
    by rewriting a field. An unknown host, an unknown account, a wrong password and a non-member all
    return the same uniform failure.
    """
    result = session_services.login_from_host(
        host=request.get_host(),
        email=payload.email,
        password=payload.password,
        now=utcnow(),
        limiter=default_rate_limiter(),
        keys=_LOGIN_KEYS,
        totp=payload.totp,
        recovery_code=payload.recovery_code,
        device_label=payload.device_label,
        source_address=_client_ip(request),
    )
    _set_session_cookie(response, result.raw_token, result.session.expires_at)
    return {
        "user_id": str(result.user.id),
        "school_id": str(result.school.id),
        "expires_at": result.session.expires_at.isoformat(),
    }


@router.get("/me")
def auth_me(request: HttpRequest) -> dict[str, Any]:
    """The authenticated tenant shell context: plane, principal, school and effective permissions.

    This is the one read that lets the UI render permission-aware navigation without inferring
    authority from a role name. It exposes no credential or secret and only the bound school's
    membership, so it cannot become a cross-tenant directory (PRM-047, TEN-009).
    """
    session = require_session(request)
    user = require_tenant_user(request)
    return security_context.tenant_security_context(
        user=user, session=session, school_id=bound_school_id(request), now=utcnow()
    )


@router.post("/logout")
def auth_logout(request: HttpRequest, response: HttpResponse) -> dict[str, str]:
    session = require_session(request)
    session_services.logout(session, now=utcnow())
    response.delete_cookie(tenant_cookie_name(), path="/")
    return {"status": "ok"}


@router.get("/sessions")
def auth_sessions(request: HttpRequest) -> dict[str, list[dict[str, Any]]]:
    user = require_tenant_user(request)
    current = getattr(request, "auth_session", None)
    current_id = current.id if current is not None else None
    sessions = session_services.inventory_for(user)
    return {"sessions": [_session_payload(item, current_id=current_id) for item in sessions]}


@router.post("/sessions/{session_id}/revoke")
def auth_revoke_session(request: HttpRequest, session_id: UUID) -> dict[str, str]:
    user = require_tenant_user(request)
    session_services.revoke_own_session(user, session_id, now=utcnow())
    return {"status": "ok"}


@router.post("/step-up")
def auth_step_up(request: HttpRequest, payload: StepUpIn) -> dict[str, str]:
    """Satisfy a step-up challenge for the current session.

    Ordinary login is not step-up; this is the only route that moves ``step_up_at``. The owner and
    plane come from the resolved session, so a code cannot be presented for another principal or the
    other plane, and a failed proof is the same uniform step-up-required refusal.
    """
    session = require_session(request)
    stamped = mfa_services.perform_step_up(
        session=session,
        now=utcnow(),
        totp=payload.code,
        recovery_code=payload.recovery_code,
        limiter=default_rate_limiter(),
        keys=_LOGIN_KEYS,
    )
    return {"status": "ok", "step_up_at": stamped.isoformat()}


@router.post("/mfa/enroll")
def auth_mfa_enroll(
    request: HttpRequest, response: HttpResponse, payload: ReauthIn
) -> dict[str, str]:
    """Begin TOTP enrollment and return the provisioning material exactly once.

    A caller that already holds a factor must present a fresh step-up; one that does not proves intent
    with the current password. The factor is stored unconfirmed, so the secret alone grants nothing
    until a current code is verified. The secret is never returned by any other route.
    """
    user = require_tenant_user(request)
    session = require_session(request)
    material = mfa_services.initiate_totp_enrollment(
        owner=user,
        is_platform=False,
        session=session,
        now=utcnow(),
        issuer=platform_brand().display_name,
        password=payload.password,
    )
    return {"secret": material.secret, "otpauth_uri": material.otpauth_uri}


@router.post("/mfa/enroll/verify")
def auth_mfa_enroll_verify(request: HttpRequest, payload: CodeIn) -> dict[str, str]:
    """Activate a pending factor only when the caller proves possession with a current code."""
    user = require_tenant_user(request)
    mfa_services.verify_totp_enrollment(
        owner=user,
        is_platform=False,
        code=payload.code,
        now=utcnow(),
        limiter=default_rate_limiter(),
        keys=_LOGIN_KEYS,
    )
    return {"status": "ok"}


@router.post("/mfa/recovery-codes")
def auth_mfa_recovery_codes(request: HttpRequest) -> dict[str, list[str]]:
    """Issue a fresh generation of recovery codes, invalidating the previous one.

    The plaintext codes are returned in this response and never again. Issuing them requires a fresh
    step-up, so a stolen ordinary session cannot mint itself a way back in.
    """
    user = require_tenant_user(request)
    session = require_session(request)
    codes = mfa_services.regenerate_recovery_codes(
        owner=user, is_platform=False, session=session, now=utcnow()
    )
    return {"codes": codes}


@router.post("/mfa/disable")
def auth_mfa_disable(request: HttpRequest) -> dict[str, str]:
    """Remove MFA for the caller. Requires fresh step-up and revokes other sessions."""
    user = require_tenant_user(request)
    session = require_session(request)
    mfa_services.disable_mfa(owner=user, is_platform=False, session=session, now=utcnow())
    return {"status": "ok"}


@router.post("/password/change")
def auth_password_change(request: HttpRequest, payload: PasswordChangeIn) -> dict[str, str]:
    """Change the signed-in user's own password from Account and Security.

    The current password is re-proved, the new one passes the configured policy and the caller's other
    sessions are revoked. The caller's own session survives so they are not signed out by their own
    change; every other session minted from the old credential stops working.
    """
    user = require_tenant_user(request)
    session = require_session(request)
    if payload.new_password != payload.confirm_password:
        raise ConflictError("the new password and its confirmation do not match")
    identity_services.change_own_password(
        user=user,
        current_password=payload.current_password,
        new_password=payload.new_password,
        now=utcnow(),
        keep_session_id=session.id,
        school_id=bound_school_id(request),
    )
    return {"status": "ok"}
