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


def all_tenant_codenames() -> frozenset[str]:
    return frozenset(spec.codename for spec in TENANT_PERMISSIONS)


def all_platform_codenames() -> frozenset[str]:
    return frozenset(spec.codename for spec in PLATFORM_PERMISSIONS)
