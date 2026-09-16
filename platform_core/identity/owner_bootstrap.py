"""Purpose-limited owner-invitation bootstrap primitives (ADR-0025 section 1, section 5).

This module owns the *boundary type* of the pre-membership context the invited first owner is
authenticated into before any ``SCHOOL_MEMBERSHIP`` exists. It is deliberately small and has no
dependency on any business domain: the kernel may not import ``domains`` (ARC-001 R1), so the
bootstrap's persistence and workflow live in the owning domain, while the type that every policy
and middleware reader must never mistake for authority lives here.

``OwnerInvitationBootstrapContext`` is **not** a principal. It is not a ``TenantPrincipal``, not a
``PLATFORM_PRINCIPAL``, not a ``SCHOOL_MEMBERSHIP``, not a ``ROLE_ASSIGNMENT`` and not a normal tenant
``Session``. It carries no tenant permission and no platform permission, and the authorization engine
never resolves it. ``platform_core.authorization.security_context`` builds principals only from a real
``Session``; this type is intentionally absent from that path and from
``platform_core.tenancy.resolution``.

Two separate secrets travel through the context and are hashed in two separate domains:

* the invitation token (owned by ``domains.organization.tokens``) opens the bootstrap;
* the bootstrap session token and the email-verification challenge token are minted here.

The keyed digest is domain-separated by ``purpose`` so a raw string that happened to be valid for one
purpose can never validate for another, on top of the fact that the two secrets are stored and looked
up in distinct rows.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Final
from uuid import UUID

from django.conf import settings  # type: ignore[import-untyped]
from django.http import HttpResponse  # type: ignore[import-untyped]

# The bootstrap's single purpose. A bootstrap minted for anything else is not this bootstrap.
BOOTSTRAP_PURPOSE: Final = "complete_owner_bootstrap"
EMAIL_CHALLENGE_PURPOSE: Final = "email_control_for_owner_bootstrap"

# Neutral, non-branded fallback; the deployed cookie name comes from settings (PRODUCT NAMING RULE,
# ARC-009), and the kernel may not name the product.
DEFAULT_BOOTSTRAP_COOKIE: Final = "owner_bootstrap_session"

DEFAULT_BOOTSTRAP_TTL: Final = timedelta(minutes=30)
DEFAULT_BOOTSTRAP_IDLE: Final = timedelta(minutes=10)
DEFAULT_CHALLENGE_TTL: Final = timedelta(minutes=15)

_SECRET_BYTES: Final = 32


class BootstrapAssurance(StrEnum):
    """The ordered assurance states a bootstrap advances through; none is authority (ADR-0025)."""

    OPENED = "opened"
    EMAIL_VERIFIED = "email_verified"
    AUTHENTICATED = "authenticated"
    STEPPED_UP = "stepped_up"


@dataclass(frozen=True, slots=True)
class OwnerInvitationBootstrapContext:
    """A resolved, valid bootstrap. This is evidence of a flow in progress, not of authority.

    It exists so services can carry the bootstrap's identity, binding and assurance state without ever
    constructing a permission-bearing principal. Every field is read from the server-side row; none is
    accepted from request input.
    """

    id: UUID
    school_id: UUID
    invitation_id: UUID
    assurance: BootstrapAssurance
    authenticated_user_id: UUID | None
    mfa_satisfied: bool
    email_verified: bool
    step_up_at: datetime | None
    expires_at: datetime

    def has_fresh_step_up(self, *, max_age: timedelta, now: datetime) -> bool:
        if self.step_up_at is None:
            return False
        stamped = self.step_up_at if self.step_up_at.tzinfo else self.step_up_at.replace(tzinfo=UTC)
        current = now if now.tzinfo else now.replace(tzinfo=UTC)
        return current - stamped <= max_age


def bootstrap_cookie_name() -> str:
    value = getattr(settings, "AUTH_OWNER_BOOTSTRAP_COOKIE", DEFAULT_BOOTSTRAP_COOKIE)
    return str(value) if value else DEFAULT_BOOTSTRAP_COOKIE


def set_bootstrap_cookie(response: HttpResponse, token: str) -> None:
    """Attach the one-time bootstrap secret as an HttpOnly cookie.

    The cookie policy lives beside the cookie name so the browser exchange and the API write the same
    attributes and cannot drift. It is HttpOnly (script never reads it), ``SameSite=Lax``, scoped to
    the whole origin so it reaches the bootstrap's own endpoints, and ``Secure`` wherever the session
    cookie is. The token is the same secret the API rotates; setting it here grants no authority.
    """
    response.set_cookie(
        bootstrap_cookie_name(),
        token,
        max_age=int(DEFAULT_BOOTSTRAP_TTL.total_seconds()),
        httponly=True,
        secure=bool(getattr(settings, "SESSION_COOKIE_SECURE", True)),
        samesite="Lax",
        path="/",
    )


def clear_bootstrap_cookie(response: HttpResponse) -> None:
    response.delete_cookie(bootstrap_cookie_name(), path="/")


def generate_secret() -> str:
    """A fresh, high-entropy URL-safe secret. The plaintext exists only in the delivered message."""
    return secrets.token_urlsafe(_SECRET_BYTES)


def keyed_digest(purpose: str, secret: str) -> str:
    """Keyed, domain-separated digest. Only the digest is ever stored, compared or looked up."""
    if not secret:
        raise ValueError("secret is empty")
    key = str(settings.SECRET_KEY).encode("utf-8")
    message = purpose.encode("utf-8") + b"\x00" + secret.encode("utf-8")
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def digests_match(left: str, right: str) -> bool:
    """Constant-time comparison of two stored digests."""
    return hmac.compare_digest(left, right)
