from __future__ import annotations

from datetime import datetime
from uuid import UUID

from platform_core.authorization.permissions import PermissionSpec, tenant_permissions
from platform_core.authorization.policies import Principal, enforce, evaluate_layers
from platform_core.tenancy.models import TenantProbe
from platform_core.tenancy.services import create_probe, get_probe


def _spec(codename: str) -> PermissionSpec:
    return next(item for item in tenant_permissions() if item.codename == codename)


def view_probe(principal: Principal, probe_id: UUID, *, now: datetime) -> TenantProbe:
    probe = get_probe(probe_id)
    decision = evaluate_layers(
        principal,
        permission=_spec("tenancy.view_probe"),
        object_school_id=probe.school_id,
        now=now,
    )
    enforce(decision)
    return probe


def manage_probe(
    principal: Principal, *, label: str, now: datetime, spoofed_school_id: UUID | None = None
) -> TenantProbe:
    decision = evaluate_layers(
        principal,
        permission=_spec("tenancy.manage_probe"),
        object_school_id=principal.tenant.school_id,
        now=now,
    )
    enforce(decision)
    return create_probe(label=label, school_id=spoofed_school_id)
