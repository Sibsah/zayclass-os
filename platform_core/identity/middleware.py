"""Request authentication: resolve an opaque bearer token to a principal.

This middleware runs on both API planes and sits before the tenant middleware, which needs the
resolved active school to bind RLS. It reads a bearer token from the ``Authorization`` header or the
plane's session cookie, resolves it against the server-side session row, and attaches the principal
to the request. A token that fails to resolve is treated as absent: the protected route then fails
closed downstream, while unauthenticated routes such as login continue to work.

The two planes never share a cookie or a session table. A tenant token cannot resolve on the platform
plane and a platform token cannot resolve on the tenant plane, because the resolution reads a
different table (``Session`` versus ``PlatformSession``); the planes also use distinct cookie names.
"""

from __future__ import annotations

from typing import Final

from django.conf import settings  # type: ignore[import-untyped]
from django.http import HttpRequest, HttpResponse  # type: ignore[import-untyped]
from django.utils.deprecation import MiddlewareMixin  # type: ignore[import-untyped]

from platform_core.common.errors import KernelError
from platform_core.identity.authentication import (
    resolve_platform_session,
    resolve_tenant_session,
    utcnow,
)
from platform_core.identity.models import PlatformSession, Session

# Non-branded fallbacks. The deployed cookie names come from settings, which is the central branding
# mechanism (PRODUCT NAMING RULE); a product-name literal must not live in the kernel (ARC-009).
DEFAULT_TENANT_COOKIE: Final = "session"
DEFAULT_PLATFORM_COOKIE: Final = "platform_session"

TENANT_SESSION_ATTR: Final = "auth_session"
TENANT_USER_ATTR: Final = "auth_user"
PLATFORM_SESSION_ATTR: Final = "platform_session"
PLATFORM_PRINCIPAL_ATTR: Final = "platform_principal"
AUTH_TOKEN_REJECTED_ATTR: Final = "auth_token_rejected"


def _setting(name: str, default: str) -> str:
    value = getattr(settings, name, default)
    return str(value) if value else default


def tenant_cookie_name() -> str:
    return _setting("AUTH_SESSION_COOKIE", DEFAULT_TENANT_COOKIE)


def platform_cookie_name() -> str:
    return _setting("AUTH_PLATFORM_SESSION_COOKIE", DEFAULT_PLATFORM_COOKIE)


def bearer_token(request: HttpRequest) -> str | None:
    header = str(request.META.get("HTTP_AUTHORIZATION", "")).strip()
    if header[:7].lower() != "bearer ":
        return None
    token = header[7:].strip()
    return token or None


def presented_token(request: HttpRequest, *, cookie_name: str) -> str | None:
    return bearer_token(request) or request.COOKIES.get(cookie_name) or None


class AuthenticationMiddleware(MiddlewareMixin):  # type: ignore[misc]
    def process_request(self, request: HttpRequest) -> HttpResponse | None:
        is_platform = str(getattr(request, "path", "")).startswith("/platform-api/")
        cookie_name = platform_cookie_name() if is_platform else tenant_cookie_name()
        token = presented_token(request, cookie_name=cookie_name)
        if token is None:
            return None
        try:
            if is_platform:
                session = resolve_platform_session(token, now=utcnow())
                self._attach_platform(request, session)
            else:
                session = resolve_tenant_session(token, now=utcnow())
                self._attach_tenant(request, session)
        except KernelError:
            # An unusable token is not an authentication failure for the whole request: login and
            # password reset are tenant-optional and must still run. The marker lets a protected
            # handler distinguish "no credential" from "presented an invalid credential".
            setattr(request, AUTH_TOKEN_REJECTED_ATTR, True)
        return None

    @staticmethod
    def _attach_tenant(request: HttpRequest, session: Session) -> None:
        setattr(request, TENANT_SESSION_ATTR, session)
        setattr(request, TENANT_USER_ATTR, session.user)
        school_id = session.active_school_id
        if school_id is not None:
            request.active_school_id = school_id
            request.membership_school_ids = {school_id}

    @staticmethod
    def _attach_platform(request: HttpRequest, session: PlatformSession) -> None:
        setattr(request, PLATFORM_SESSION_ATTR, session)
        setattr(request, PLATFORM_PRINCIPAL_ATTR, session.platform_principal)
