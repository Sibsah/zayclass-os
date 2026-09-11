"""Session services at the HTTP boundary: host-resolved login, logout and self-service.

Login is the one authenticated operation that runs before a session exists, so it cannot use the
bound tenant. It resolves the candidate school from the request host (never from a body or query
parameter), then binds that school's transaction-local row-level-security setting inside one
transaction so the membership check reads exactly the memberships of the school being entered.

The host-resolved candidate is a trust boundary, not a grant: binding RLS to it only scopes the
query. Authority still comes from an active ``SchoolMembership`` row that must exist in that scope,
so a caller who is not a member learns nothing and receives the same uniform failure as a wrong
password.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import cast
from uuid import UUID

from django.db import transaction  # type: ignore[import-untyped]

from platform_core.common.errors import NotFoundError, UnauthorizedError
from platform_core.identity.authentication import (
    DEFAULT_POLICY,
    AuthPolicy,
    SecretCipher,
    credential_error,
    revoke_one_session,
    session_inventory,
    tenant_login,
)
from platform_core.identity.models import Session, User
from platform_core.identity.rate_limits import RateLimiter, RateLimitKey
from platform_core.tenancy.models import School
from platform_core.tenancy.resolution import resolve_school_from_host
from platform_core.tenancy.rls import apply_rls, clear_rls


@dataclass(frozen=True, slots=True)
class LoginResult:
    session: Session
    raw_token: str
    user: User
    school: School


def login_from_host(
    *,
    host: str,
    email: str,
    password: str,
    now: datetime,
    limiter: RateLimiter,
    keys: RateLimitKey,
    policy: AuthPolicy = DEFAULT_POLICY,
    source_address: str = "",
    device_label: str = "",
    totp: str = "",
    recovery_code: str = "",
    cipher: SecretCipher | None = None,
) -> LoginResult:
    """Authenticate a tenant credential against the host-resolved school.

    Failures are uniform: an unknown host, an unknown account, a wrong password and a valid account
    with no active membership in this school all raise the same error, so login cannot be used to
    enumerate hosts, accounts or memberships.
    """
    school = resolve_school_from_host(host)
    if school is None:
        raise credential_error()
    with transaction.atomic():
        apply_rls(school.id)
        try:
            session, raw_token, user = tenant_login(
                email=email,
                password=password,
                school_id=school.id,
                now=now,
                limiter=limiter,
                keys=keys,
                policy=policy,
                source_address=source_address,
                device_label=device_label,
                totp=totp,
                recovery_code=recovery_code,
                cipher=cipher,
            )
        finally:
            clear_rls()
    return LoginResult(session=session, raw_token=raw_token, user=user, school=school)


def logout(session: Session, *, now: datetime) -> None:
    """Revoke the presented session. Revocation is a row write, so it is immediate."""
    revoke_one_session(session, now=now, reason="logout")


def own_session(user: User, session_id: UUID) -> Session:
    """Return one of the caller's own sessions, or not-found.

    Ownership is part of the predicate, not a check after the fact, so another principal's session id
    is indistinguishable from one that does not exist (PRM-005, PRM-007).
    """
    session = cast("Session | None", Session.objects.filter(pk=session_id, user=user).first())
    if session is None:
        raise NotFoundError("not found")
    return session


def revoke_own_session(user: User, session_id: UUID, *, now: datetime) -> None:
    revoke_one_session(own_session(user, session_id), now=now, reason="user_revoked")


def inventory_for(user: User) -> list[Session]:
    return session_inventory(user)


def require_user(user: User | None) -> User:
    if user is None:
        raise UnauthorizedError("Authentication required")
    return user
