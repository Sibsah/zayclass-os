from __future__ import annotations

from collections.abc import Iterable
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


# The kernel-owned tenant permissions. Domain-declared tenant permissions are composed on top of
# these by `register_tenant_permissions`, which each domain calls from its `AppConfig.ready()`
# (ADR-0013: the owning domain's `permissions.py` declares its codenames; the registry remains the
# single source of truth, so it composes declarations rather than letting a domain keep a private
# catalogue). `TENANT_PERMISSIONS` is the core set at import time and the complete set once Django
# has run the app configs; `tenant_permissions()` reads the current value.
CORE_TENANT_PERMISSIONS: tuple[PermissionSpec, ...] = (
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
    # Prompt 7 subscription billing. The three billing codenames are the control-plane half of the
    # permission matrix section 14. `record_subscription_payment` and
    # `verify_subscription_payment` are separate authorities (PD-052): the operator who records a
    # claim is not, by holding that permission, the operator who may declare the money true.
    PermissionSpec(
        "platform.view_subscription_billing",
        domain="platform",
        scope_kind="none",
        is_sensitive=True,
        description="Read subscription, invoice and payment state; confers no tenant data",
    ),
    PermissionSpec(
        "platform.record_subscription_payment",
        domain="platform",
        scope_kind="none",
        is_sensitive=True,
        requires_step_up=True,
        step_up_max_age=timedelta(minutes=5),
        description="Record a received payment as a claim awaiting verification",
    ),
    PermissionSpec(
        "platform.verify_subscription_payment",
        domain="platform",
        scope_kind="none",
        is_sensitive=True,
        requires_step_up=True,
        step_up_max_age=timedelta(minutes=5),
        description="Verify a recorded payment and thereby authorise activation",
    ),
    # Reversal is a distinct authority from verification. It is reason-mandatory (10-AUDIT section 5),
    # so a principal who may verify a claim is not thereby able to undo money that has been declared
    # true. Keeping it a separate codename keeps the **[R]** marker precise: every operation under this
    # grant carries a required reason, which is not true of ``verify_subscription_payment``.
    PermissionSpec(
        "platform.reverse_subscription_payment",
        domain="platform",
        scope_kind="none",
        is_sensitive=True,
        requires_step_up=True,
        step_up_max_age=timedelta(minutes=5),
        description="Reverse a verified payment with a required typed reason",
    ),
    PermissionSpec(
        "platform.provision_tenant",
        domain="platform",
        scope_kind="none",
        is_sensitive=True,
        requires_step_up=True,
        step_up_max_age=timedelta(minutes=5),
        description="Issue or revoke a subscription activation code for provisioning",
    ),
)


_EXTRA_TENANT_PERMISSIONS: list[PermissionSpec] = []
TENANT_PERMISSIONS: tuple[PermissionSpec, ...] = CORE_TENANT_PERMISSIONS


def register_tenant_permissions(specs: Iterable[PermissionSpec]) -> None:
    """Compose a domain's declared tenant permissions into the registry.

    Idempotent for an identical spec (so `ready()` can run more than once in a process) and
    fail-closed on a conflicting redefinition or a codename that borrows the platform namespace,
    because a registry that silently accepted either would let two definitions race for one
    codename. Registration rebinds `TENANT_PERMISSIONS`; callers that import the name at module
    load must import it after Django setup, or use `tenant_permissions()`.
    """
    global TENANT_PERMISSIONS
    known = {spec.codename: spec for spec in TENANT_PERMISSIONS}
    for spec in specs:
        if spec.codename.startswith("platform."):
            raise ValueError(
                f"tenant permission {spec.codename!r} may not use the platform namespace"
            )
        prior = known.get(spec.codename)
        if prior is None:
            _EXTRA_TENANT_PERMISSIONS.append(spec)
            known[spec.codename] = spec
        elif prior != spec:
            raise ValueError(
                f"permission {spec.codename!r} is already registered with a different definition"
            )
    TENANT_PERMISSIONS = CORE_TENANT_PERMISSIONS + tuple(_EXTRA_TENANT_PERMISSIONS)


def tenant_permissions() -> tuple[PermissionSpec, ...]:
    """The complete tenant registry, including every domain declaration registered so far."""
    return TENANT_PERMISSIONS


def all_tenant_codenames() -> frozenset[str]:
    return frozenset(spec.codename for spec in TENANT_PERMISSIONS)


def all_platform_codenames() -> frozenset[str]:
    return frozenset(spec.codename for spec in PLATFORM_PERMISSIONS)
