"""Platform-plane authentication endpoints.

The control plane is a separate namespace on a separate principal type. A platform session carries no
tenant standing, and a tenant session cannot resolve here because the resolution reads
``PlatformSession``. Platform principals are provisioned by an existing platform administrator; there
is no self-service registration route.

As in the tenant plane, the handlers do no database work (ARC-006) and the raw session token is set
only as an HttpOnly cookie, never returned in a body or logged.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from django.conf import settings  # type: ignore[import-untyped]
from django.http import HttpRequest, HttpResponse  # type: ignore[import-untyped]
from ninja import Router, Schema

from platform_core.authorization import security_context
from platform_core.common.errors import UnauthorizedError
from platform_core.identity.authentication import (
    platform_login,
    revoke_one_session,
    utcnow,
)
from platform_core.identity.middleware import (
    PLATFORM_PRINCIPAL_ATTR,
    platform_cookie_name,
)
from platform_core.identity.rate_limits import RateLimitKey, default_rate_limiter

router = Router(tags=["platform-auth"])

_LOGIN_KEYS = RateLimitKey("platform")


class PlatformLoginIn(Schema):
    email: str
    password: str
    device_label: str = ""


def _client_ip(request: HttpRequest) -> str:
    return str(request.META.get("REMOTE_ADDR", ""))


def require_platform_session(request: HttpRequest) -> Any:
    session = getattr(request, "platform_session", None)
    if session is None:
        raise UnauthorizedError("Authentication required")
    return session


def _set_session_cookie(response: HttpResponse, token: str, expires_at: datetime) -> None:
    max_age = max(0, int((expires_at - utcnow()).total_seconds()))
    response.set_cookie(
        platform_cookie_name(),
        token,
        max_age=max_age,
        httponly=True,
        secure=bool(getattr(settings, "SESSION_COOKIE_SECURE", True)),
        samesite=str(getattr(settings, "SESSION_COOKIE_SAMESITE", "Lax")),
        path="/",
    )


@router.post("/login", auth=None)
def platform_auth_login(
    request: HttpRequest, response: HttpResponse, payload: PlatformLoginIn
) -> dict[str, Any]:
    session, token, principal = platform_login(
        email=payload.email,
        password=payload.password,
        now=utcnow(),
        limiter=default_rate_limiter(),
        keys=_LOGIN_KEYS,
        device_label=payload.device_label,
        source_address=_client_ip(request),
    )
    _set_session_cookie(response, token, session.expires_at)
    return {
        "principal_id": str(principal.id),
        "expires_at": session.expires_at.isoformat(),
    }


@router.get("/me")
def platform_auth_me(request: HttpRequest) -> dict[str, Any]:
    """The authenticated platform shell context.

    The platform plane has no tenant standing, so this payload carries no school and no tenant
    membership by construction. A tenant session cannot resolve here because the resolution reads
    ``PlatformSession`` (PRM-003, PRM-004).
    """
    session = require_platform_session(request)
    principal = getattr(request, PLATFORM_PRINCIPAL_ATTR, None)
    if principal is None:
        raise UnauthorizedError("Authentication required")
    return security_context.platform_security_context(principal=principal, session=session)


@router.post("/logout")
def platform_auth_logout(request: HttpRequest, response: HttpResponse) -> dict[str, str]:
    session = require_platform_session(request)
    revoke_one_session(session, now=utcnow(), reason="logout")
    response.delete_cookie(platform_cookie_name(), path="/")
    return {"status": "ok"}
