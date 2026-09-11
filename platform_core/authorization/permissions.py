from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta


@dataclass(frozen=True, slots=True)
class PermissionSpec:
    codename: str
    domain: str
    scope_kind: str
    is_sensitive: bool = False
    requires_step_up: bool = False
    step_up_max_age: timedelta | None = None
    description: str = ""


TENANT_PERMISSIONS: tuple[PermissionSpec, ...] = (
    PermissionSpec(
        "tenancy.view_school",
        domain="tenancy",
        scope_kind="none",
        description="View the bound school",
    ),
    PermissionSpec(
        "tenancy.view_campus",
        domain="tenancy",
        scope_kind="campus",
        description="View campuses in the bound school",
    ),
    PermissionSpec(
        "tenancy.manage_campus",
        domain="tenancy",
        scope_kind="none",
        is_sensitive=True,
        requires_step_up=True,
        step_up_max_age=timedelta(minutes=5),
        description="Create or mutate campuses",
    ),
    PermissionSpec(
        "tenancy.view_probe",
        domain="tenancy",
        scope_kind="none",
        description="Read isolation probes",
    ),
    PermissionSpec(
        "tenancy.manage_probe",
        domain="tenancy",
        scope_kind="none",
        description="Create isolation probes",
    ),
)

PLATFORM_PERMISSIONS: tuple[PermissionSpec, ...] = (
    PermissionSpec(
        "platform.view_tenant_directory",
        domain="platform",
        scope_kind="none",
        description="List schools without reading tenant data",
    ),
    PermissionSpec(
        "platform.request_tenant_access_grant",
        domain="platform",
        scope_kind="none",
        is_sensitive=True,
        requires_step_up=True,
        step_up_max_age=timedelta(minutes=5),
        description="Request a time-limited support grant",
    ),
    PermissionSpec(
        "platform.approve_tenant_access_grant",
        domain="platform",
        scope_kind="none",
        is_sensitive=True,
        requires_step_up=True,
        step_up_max_age=timedelta(minutes=5),
        description="Approve a support grant requested by another principal",
    ),
)


def all_tenant_codenames() -> frozenset[str]:
    return frozenset(spec.codename for spec in TENANT_PERMISSIONS)


def all_platform_codenames() -> frozenset[str]:
    return frozenset(spec.codename for spec in PLATFORM_PERMISSIONS)
