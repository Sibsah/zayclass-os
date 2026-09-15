"""The minimum authenticated context a client needs to render a shell safely.

A browser must not infer authority from a role name: the same word ("Owner") means different things in
different schools, and the platform may redefine a bundle without a frontend release. This service
therefore resolves the *effective* permission codenames from the same rows the policy engine reads
(``load_tenant_permissions`` / ``load_platform_permissions``), so permission-aware navigation can only
ever display what the backend would allow.

The payload is deliberately small and allows no credentials or internal rules through: no password
hash, no session token or its digest, no MFA secret, no recovery or reset material, no other tenant's
membership. A tenant response carries exactly the bound school's membership and nothing about any
other school the principal may also belong to. The backend remains authoritative; hiding a navigation
item is a usability choice and never an authorization control.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from platform_core.authorization.policies import (
    Principal,
    load_platform_permissions,
    load_tenant_permissions,
)
from platform_core.common.errors import NotFoundError, UnauthorizedError
from platform_core.identity.models import (
    PlatformPrincipal,
    PlatformSession,
    SchoolMembership,
    Session,
    User,
)
from platform_core.tenancy.context import TenantContext

TENANT_PLANE = "tenant"
PLATFORM_PLANE = "platform"


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def tenant_principal_from_session(*, session: Session, school_id: UUID, now: datetime) -> Principal:
    """Build the policy principal for an authenticated tenant session bound to one school.

    The membership is read for the bound school only and must be active, so a session that resolves to
    a school the user cannot use fails as an authentication error before any policy runs. Effective
    permissions are resolved from the same rows the policy engine reads, so the navigation and the
    backend cannot disagree. A platform principal is never constructed here: the tenant plane carries
    no platform standing (ADR-0016).
    """
    membership = (
        SchoolMembership.objects.filter(
            user=session.user, school_id=school_id, status=SchoolMembership.Status.ACTIVE
        )
        .select_related("school")
        .first()
    )
    if membership is None:
        raise UnauthorizedError("Authentication required")
    return Principal(
        user=session.user,
        platform_principal=None,
        membership=membership,
        tenant=TenantContext(school_id=school_id),
        authenticated=True,
        mfa_satisfied=bool(session.mfa_satisfied),
        step_up_at=session.step_up_at,
        permissions=load_tenant_permissions(membership, now=now),
    )


def tenant_security_context(
    *, user: User, session: Session, school_id: UUID, now: datetime
) -> dict[str, Any]:
    """Resolve the tenant-plane shell context for the session's bound school.

    Membership is read for the bound school only, so a principal who belongs to two schools never sees
    the other one's rows here. A membership that is absent or no longer active fails as an
    authentication error, matching how a revoked session is treated at the boundary.
    """
    membership = (
        SchoolMembership.objects.filter(
            user=user, school_id=school_id, status=SchoolMembership.Status.ACTIVE
        )
        .select_related("school")
        .first()
    )
    if membership is None:
        raise UnauthorizedError("Authentication required")
    school = membership.school
    if school is None:
        raise NotFoundError("not found")
    permissions = sorted(load_tenant_permissions(membership, now=now))
    return {
        "plane": TENANT_PLANE,
        "principal": {"id": str(user.id), "email": user.email},
        "school": {
            "id": str(school.id),
            "name": school.name,
            "slug": school.slug,
        },
        "membership": {
            "id": str(membership.id),
            "person_type": membership.person_type,
            "status": membership.status,
        },
        "permissions": permissions,
        "session": {
            "id": str(session.id),
            "expires_at": _iso(session.expires_at),
            "mfa_satisfied": bool(session.mfa_satisfied),
            "step_up_at": _iso(session.step_up_at),
        },
    }


def platform_security_context(
    *, principal: PlatformPrincipal, session: PlatformSession
) -> dict[str, Any]:
    """Resolve the platform-plane shell context. It carries no tenant standing by construction."""
    permissions = sorted(load_platform_permissions(principal))
    return {
        "plane": PLATFORM_PLANE,
        "principal": {"id": str(principal.id), "email": principal.email},
        "permissions": permissions,
        "session": {
            "id": str(session.id),
            "expires_at": _iso(session.expires_at),
            "mfa_satisfied": bool(session.mfa_satisfied),
            "step_up_at": _iso(session.step_up_at),
        },
    }
