"""Policy objects for the organization domain (ADR-0013).

Authorization lives here and in ``services.py``, never in a view: a route that called the service
without first passing through one of these helpers is the shape the architecture forbids. Every helper
delegates the layered decision to the kernel engine (``evaluate_layers``) so the organization domain
does not grow a second, divergent notion of what "authorized" means.

Two planes, two helpers, and they are never interchangeable. ``authorize_tenant`` refuses a platform
principal (plane mismatch); ``authorize_platform_provisioning`` refuses a tenant principal and then
adds the **[M]** and **[U]** markers the platform branch of the engine defers, exactly as
``control_plane/subscriptions/services.py`` does. That is what keeps a platform principal from
acquiring organization authority and a tenant principal from reaching the control plane.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from domains.organization.permissions import STEP_UP_MAX_AGE
from platform_core.authorization.permissions import (
    PLATFORM_PERMISSIONS,
    PermissionSpec,
    tenant_permissions,
)
from platform_core.authorization.policies import Principal, enforce, evaluate_layers
from platform_core.common.errors import (
    ForbiddenError,
    NotFoundError,
    StepUpRequiredError,
    UnauthorizedError,
)

PROVISION_TENANT = "platform.provision_tenant"


def _tenant_spec(codename: str) -> PermissionSpec:
    for spec in tenant_permissions():
        if spec.codename == codename:
            return spec
    raise RuntimeError(f"{codename} is not in the tenant permission registry")


def _platform_spec(codename: str) -> PermissionSpec:
    for spec in PLATFORM_PERMISSIONS:
        if spec.codename == codename:
            return spec
    raise RuntimeError(f"{codename} is not in the platform permission registry")


def authorize_tenant(
    principal: Principal, codename: str, *, object_school_id: UUID | None, now: datetime
) -> None:
    """Enforce the seven layers for a tenant-plane organization operation."""
    enforce(
        evaluate_layers(
            principal,
            permission=_tenant_spec(codename),
            object_school_id=object_school_id,
            now=now,
        )
    )


def authorize_platform_provisioning(principal: Principal, *, now: datetime) -> None:
    """Enforce control-plane provisioning authority, including MFA and fresh step-up (ADR-0023 section 2)."""
    spec = _platform_spec(PROVISION_TENANT)
    enforce(evaluate_layers(principal, permission=spec, object_school_id=None, now=now))
    if spec.is_sensitive and not principal.mfa_satisfied:
        raise ForbiddenError("mfa_required")
    if spec.requires_step_up:
        if principal.step_up_at is None:
            raise StepUpRequiredError("step_up_required")
        if spec.step_up_max_age is not None and now - principal.step_up_at > spec.step_up_max_age:
            raise StepUpRequiredError("step_up_required")


def require_tenant_authentication(principal: Principal) -> None:
    """An authenticated tenant-plane principal, and nothing more (event 2, verification).

    Verification proves the recipient controls the identifier; it confers no authority, so it does not
    demand MFA or step-up. A platform principal is refused with the non-disclosing not-found, because
    the invitation plane is the tenant plane.
    """
    if not principal.authenticated:
        raise UnauthorizedError("Authentication required")
    if principal.platform_principal is not None or principal.user is None:
        raise NotFoundError("not found")


def require_fresh_owner_authentication(principal: Principal, *, now: datetime) -> None:
    """Acceptance authority: authenticated recipient with MFA and a recent step-up (ADR-0023 section 3).

    The organization codenames the owner bundle carries are all **[M][U]**, so the act that makes owner
    authority usable carries the same freshness requirement the authority itself will.
    """
    require_tenant_authentication(principal)
    if not principal.mfa_satisfied:
        raise ForbiddenError("mfa_required")
    if principal.step_up_at is None or now - principal.step_up_at > STEP_UP_MAX_AGE:
        raise StepUpRequiredError("step_up_required")
