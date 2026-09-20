from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from platform_core.authorization.models import (
    PermissionGrant,
    PlatformRoleAssignment,
    RoleAssignment,
)
from platform_core.authorization.permissions import PermissionSpec
from platform_core.common.errors import (
    ForbiddenError,
    NotFoundError,
    StepUpRequiredError,
    UnauthorizedError,
)
from platform_core.identity.models import PlatformPrincipal, SchoolMembership, User
from platform_core.tenancy.context import TenantContext, current_tenant


@dataclass(frozen=True, slots=True)
class Decision:
    allowed: bool
    reason: str
    not_found: bool = False


@dataclass(frozen=True, slots=True)
class Principal:
    user: User | None
    platform_principal: PlatformPrincipal | None
    membership: SchoolMembership | None
    tenant: TenantContext
    authenticated: bool
    mfa_satisfied: bool
    step_up_at: datetime | None
    permissions: frozenset[str]
    inactive: bool = False


def deny(*, not_found: bool = False, reason: str = "denied") -> Decision:
    return Decision(allowed=False, reason=reason, not_found=not_found)


def allow(reason: str = "allowed") -> Decision:
    return Decision(allowed=True, reason=reason)


def evaluate_layers(
    principal: Principal,
    *,
    permission: PermissionSpec,
    object_school_id: UUID | None,
    now: datetime,
    workflow_ok: bool = True,
) -> Decision:
    if not principal.authenticated:
        return deny(reason="unauthenticated")
    if principal.inactive:
        return deny(reason="inactive")
    if principal.platform_principal is not None:
        if not principal.tenant.is_platform:
            return deny(not_found=True, reason="plane_mismatch")
        if permission.codename not in principal.permissions:
            return deny(reason="forbidden")
        return allow("platform")
    if principal.tenant.is_platform or principal.tenant.school_id is None:
        return deny(not_found=True, reason="unbound_tenant")
    if permission.codename.startswith("platform."):
        # Defence in depth: the registry and the database keep platform codenames out of tenant
        # roles (PRM-048), and a tenant principal must not reach the control plane even if a
        # permission set were somehow assembled with a platform codename.
        return deny(not_found=True, reason="plane_mismatch")
    if object_school_id is not None and object_school_id != principal.tenant.school_id:
        return deny(not_found=True, reason="wrong_tenant")
    if (
        principal.membership is None
        or principal.membership.status != SchoolMembership.Status.ACTIVE
    ):
        return deny(reason="inactive")
    if principal.membership.school_id != principal.tenant.school_id:
        return deny(not_found=True, reason="wrong_tenant")
    if permission.codename not in principal.permissions:
        return deny(reason="forbidden")
    if permission.is_sensitive and not principal.mfa_satisfied:
        return deny(reason="mfa_required")
    if permission.requires_step_up:
        if principal.step_up_at is None:
            return deny(reason="step_up_required")
        if (
            permission.step_up_max_age is not None
            and now - principal.step_up_at > permission.step_up_max_age
        ):
            return deny(reason="step_up_required")
    if not workflow_ok:
        return deny(reason="workflow")
    return allow("tenant")


def enforce(decision: Decision) -> None:
    if decision.allowed:
        return
    if decision.reason == "unauthenticated":
        raise UnauthorizedError("Authentication required")
    if decision.not_found:
        raise NotFoundError("not found")
    if decision.reason == "step_up_required":
        # The permission is held; the refusal is the missing fresh confirmation. A distinct error lets
        # the client offer the step-up flow rather than misreport a permission failure.
        raise StepUpRequiredError("Confirm a current authentication code to continue")
    raise ForbiddenError("Not permitted")


def load_tenant_permissions(membership: SchoolMembership, *, now: datetime) -> frozenset[str]:
    assigned = RoleAssignment.objects.filter(membership=membership).select_related("role")
    names: set[str] = set()
    for assignment in assigned:
        for link in assignment.role.role_permissions.all():
            names.add(link.permission_id)
    grants = PermissionGrant.objects.filter(membership=membership)
    for grant in grants:
        if grant.expires_at is not None and grant.expires_at <= now:
            continue
        names.add(grant.permission_id)
    return frozenset(names)


def load_platform_permissions(principal: PlatformPrincipal) -> frozenset[str]:
    """Resolve a platform principal's effective permission codenames.

    The control plane has no grants and no scopes: authority is the union of the permissions of every
    role assigned to the principal. This mirrors ``load_tenant_permissions`` so the security-context
    endpoint and the policy engine read the same rows, and a UI cannot be shown a permission the
    backend would refuse.
    """
    assigned = PlatformRoleAssignment.objects.filter(platform_principal=principal).select_related(
        "platform_role"
    )
    names: set[str] = set()
    for assignment in assigned:
        for link in assignment.platform_role.role_permissions.all():
            names.add(link.platform_permission_id)
    return frozenset(names)


def current_bound_school() -> UUID:
    context = current_tenant()
    if context is None or context.school_id is None:
        raise NotFoundError("not found")
    return context.school_id
