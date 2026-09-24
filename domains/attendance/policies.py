"""Policy objects for the attendance domain (ADR-0013, architecture/05 section 2).

Authorization lives here and in ``services.py``, never in a view. ``authorize_tenant`` delegates the
layered decision to the kernel engine (``evaluate_layers``) so attendance does not grow a second notion
of "authorized".

The kernel engine does not yet filter a principal's permissions by scope object (the resolved set is
flat; ``RoleAssignment.scope_ref`` is stored but not consulted). That is a platform-wide gap, decided by
ADR-0028 and recorded as the next authorization slice by PD-071. For attendance the object-level checks
that *are* decidable are enforced in ``services.py``: the card and student must resolve inside the bound
school, the student must hold an active enrollment, and a revoked card resolves to nothing. The residual
class/student scope filtering is recorded as an obligation, not treated as discharged.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from platform_core.authorization.permissions import PermissionSpec, tenant_permissions
from platform_core.authorization.policies import Principal, enforce, evaluate_layers


def _tenant_spec(codename: str) -> PermissionSpec:
    for spec in tenant_permissions():
        if spec.codename == codename:
            return spec
    raise RuntimeError(f"{codename} is not in the tenant permission registry")


def authorize_tenant(
    principal: Principal, codename: str, *, object_school_id: UUID | None, now: datetime
) -> None:
    """Enforce the seven layers for a tenant-plane attendance operation."""
    enforce(
        evaluate_layers(
            principal,
            permission=_tenant_spec(codename),
            object_school_id=object_school_id,
            now=now,
        )
    )
