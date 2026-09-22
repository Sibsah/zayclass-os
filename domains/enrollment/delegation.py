"""The ADR-0024 delegation ceiling and staff responsibility assignment.

ADR-0024 section 1 closes the escalation path where assigning a *role bundle* is more permissive than
granting its permissions one at a time. Ordinary delegation is permitted only when **all** of these
hold, evaluated for **every** permission in the role:

1. the target permissions are a subset of the grantor's effective permissions;
2. the target permissions are a subset of the grantor's explicitly *delegable* permissions;
3. the target scope is within the grantor's authorized/delegable scope.

Condition 2 is separate from condition 1 because possession does not imply the authority to delegate.
The delegable set is the registry's ``PermissionSpec.is_delegable`` attribute, not a role name; a
system template or a school-made role is subject to exactly the same test. Capabilities that are never
ordinary delegation (Owner governance, ``platform.*`` authority, restricted safeguarding and health,
and the higher-risk finance capabilities ADR-0024 section 2 names) are absent from the delegable set,
so no bundle that contains one can be conferred this way.

**Owner governance.** ADR-0024 section 5 authorizes an Owner to assign the ordinary Administrator role
directly, while sections 2 and 3 forbid anyone reaching Owner or ``platform.*`` through ordinary role
assignment. Governance identity is *not* a role-name check (sections 4 and 6): it is the acting
membership carrying a ``RoleAssignment`` of the fixed Owner template. When that holds, the grantor is
evaluated against conditions 1 and 3 only - because an Administrator bundle legitimately contains the
non-delegable ``authorization.assign_role`` codename - but the Owner template and any platform
capability remain refused. An Administrator, holding ``assign_role`` without Owner identity, is held to
the full three-condition ceiling and therefore cannot recreate itself or an Owner.

Scope (condition 3): the runtime resolves an assignment's permission set without consulting
``RoleAssignment.scope_ref``, so every assignment it loads is school-wide in effect. The ceiling is
therefore made conservative rather than vacuous: a permission whose declared scope is not ``none`` is
delegable only when the grantor holds it from an *unscoped* assignment, because only then does the
grantor's authority actually cover the school-wide assignment being created. A grantor who holds the
permission only within a limited scope cannot delegate it further, so this slice never widens a scope.
An Owner's template assignment is unscoped, which is why the Owner can confer a class- or
student-scoped responsibility like Teacher. Full scoped evaluation remains a recorded residual.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import cast
from uuid import UUID

from django.db import IntegrityError, transaction  # type: ignore[import-untyped]

from domains.enrollment import events
from domains.enrollment.events import SecurityEventSink
from domains.enrollment.policies import authorize_tenant
from platform_core.authorization.models import Role, RoleAssignment
from platform_core.authorization.permissions import PermissionSpec, tenant_permissions
from platform_core.authorization.policies import Principal
from platform_core.common.errors import ConflictError, ForbiddenError, NotFoundError
from platform_core.identity.models import SchoolMembership
from platform_core.tenancy.context import require_tenant

ASSIGN_ROLE = "authorization.assign_role"
VIEW_ROLES = "authorization.view_roles"

# The seeded Owner role template (ADR-0023 section 4). It is refused explicitly as well as by the
# ceiling, because "never expose Owner through ordinary delegation" is a stated invariant (ADR-0024
# sections 2 and 3) that should not depend on the template's current permission bundle alone. A test
# fails if this drifts from `domains/organization/roles.py`.
OWNER_ROLE_TEMPLATE_ID = UUID("b0b1a5e2-0000-4000-8000-000000000001")


@dataclass(frozen=True, slots=True)
class DelegationDecision:
    """The ceiling's verdict for one role, with a machine-readable reason."""

    allowed: bool
    reason: str


def _spec(codename: str) -> PermissionSpec | None:
    for spec in tenant_permissions():
        if spec.codename == codename:
            return spec
    return None


def _delegable_codenames() -> frozenset[str]:
    return frozenset(spec.codename for spec in tenant_permissions() if spec.is_delegable)


def role_permission_codenames(role: Role) -> frozenset[str]:
    """The codenames a role carries. A role name is never consulted."""
    return frozenset(link.permission_id for link in role.role_permissions.all())


def is_owner_governance(principal: Principal) -> bool:
    """Whether the acting membership carries the Owner template assignment (ADR-0024 sections 4-6).

    This is identity by the stable template id, never by a role name, a flag or ``is_superuser``.
    """
    membership = principal.membership
    if membership is None:
        return False
    return bool(
        RoleAssignment.objects.filter(
            membership=membership, role_id=OWNER_ROLE_TEMPLATE_ID
        ).exists()
    )


def _unscoped_codenames(principal: Principal) -> frozenset[str]:
    """Codenames the grantor holds from an assignment with no scope restriction.

    Condition 3 compares the target scope against the grantor's scope. Assignments created by this
    slice are always school-wide (``scope_ref`` is null), so a permission the grantor holds only within
    a limited scope cannot be widened here, while a school-wide (``scope_ref`` null) holder can confer
    it. The membership is read directly rather than through the flat effective set, which does not carry
    scope.
    """
    membership = principal.membership
    if membership is None:
        return frozenset()
    names: set[str] = set()
    assigned = RoleAssignment.objects.filter(
        membership=membership, scope_ref__isnull=True
    ).select_related("role")
    for assignment in assigned:
        for link in assignment.role.role_permissions.all():
            names.add(link.permission_id)
    return frozenset(names)


def evaluate_delegation(
    *,
    role: Role,
    grantor_permissions: frozenset[str],
    owner_governance: bool = False,
    grantor_unscoped: frozenset[str] = frozenset(),
) -> DelegationDecision:
    """Evaluate the ADR-0024 ceiling over every permission in the role.

    ``owner_governance`` selects the section 5 governance path (conditions 1 and 3, Owner template still
    refused); otherwise all three conditions apply. ``grantor_unscoped`` carries the codenames the
    grantor holds without a scope restriction, for condition 3.
    """
    if role.id == OWNER_ROLE_TEMPLATE_ID:
        return DelegationDecision(False, "owner_role_not_delegable")
    codenames = role_permission_codenames(role)
    if not codenames:
        return DelegationDecision(False, "empty_role_not_delegable")
    if not codenames <= grantor_permissions:
        return DelegationDecision(False, "exceeds_grantor_permissions")
    if not owner_governance and not codenames <= _delegable_codenames():
        return DelegationDecision(False, "not_delegable")
    for codename in codenames:
        spec = _spec(codename)
        if spec is None:
            return DelegationDecision(False, "unknown_permission")
        if spec.scope_kind != "none" and codename not in grantor_unscoped:
            return DelegationDecision(False, "scope_not_delegable")
    return DelegationDecision(True, "within_ceiling")


def list_delegable_roles(principal: Principal, *, now: datetime) -> list[Role]:
    """The roles a grantor may actually delegate, for the responsibility picker.

    Requires ``authorization.view_roles``. Only roles inside the grantor's ceiling (including the Owner
    template, which is refused) are returned, so a picker can never offer a bundle the service would
    refuse. Ordered by name for a stable picker.
    """
    authorize_tenant(principal, VIEW_ROLES, object_school_id=require_tenant().school_id, now=now)
    owner_governance = is_owner_governance(principal)
    unscoped = _unscoped_codenames(principal)
    roles = list(Role.objects.filter(is_template=True))
    roles += list(Role.objects.filter(school_id=require_tenant().school_id, is_template=False))
    allowed = [
        role
        for role in roles
        if evaluate_delegation(
            role=role,
            grantor_permissions=principal.permissions,
            owner_governance=owner_governance,
            grantor_unscoped=unscoped,
        ).allowed
    ]
    return sorted(allowed, key=lambda role: (role.name, str(role.id)))


def _role(role_id: UUID) -> Role:
    role = cast("Role | None", Role.objects.filter(id=role_id).first())
    if role is None:
        raise NotFoundError("not found")
    return role


def _membership_of(membership_id: UUID) -> SchoolMembership:
    membership = cast(
        "SchoolMembership | None",
        SchoolMembership.objects.filter(
            id=membership_id, school_id=require_tenant().school_id
        ).first(),
    )
    if membership is None:
        raise NotFoundError("not found")
    return membership


def require_delegable_roles(principal: Principal, *, role_ids: list[UUID]) -> list[Role]:
    """Validate a set of responsibilities against the ceiling and return the roles.

    Shared by direct assignment and by invitation issuance, so a bundle that cannot be conferred now is
    not stored for later. Any refusal is the same non-disclosing forbidden outcome the caller expects.
    """
    owner_governance = is_owner_governance(principal)
    unscoped = _unscoped_codenames(principal)
    roles: list[Role] = []
    seen: set[UUID] = set()
    for role_id in role_ids:
        if role_id in seen:
            continue
        seen.add(role_id)
        role = _role(role_id)
        decision = evaluate_delegation(
            role=role,
            grantor_permissions=principal.permissions,
            owner_governance=owner_governance,
            grantor_unscoped=unscoped,
        )
        if not decision.allowed:
            raise ForbiddenError("Not permitted")
        roles.append(role)
    return roles


def require_storable_roles(roles: list[Role]) -> None:
    """Refuse a stored responsibility whose role has changed between issuance and acceptance.

    The issuer's ceiling cannot be re-evaluated at acceptance, because the accepting actor is the
    recipient and the issuer's authority at that moment is not available. What can be re-checked are
    the grantor-independent invariants: the role is not the Owner template, is non-empty, and every
    codename it now carries is in the registry's delegable set. A role whose permission set was edited
    after the invitation was issued therefore cannot smuggle governance, platform, safeguarding, health
    or finance authority through an old invitation.
    """
    delegable = _delegable_codenames()
    for role in roles:
        if role.id == OWNER_ROLE_TEMPLATE_ID:
            raise ForbiddenError("Not permitted")
        codenames = role_permission_codenames(role)
        if not codenames or not codenames <= delegable:
            raise ForbiddenError("Not permitted")
        for codename in codenames:
            if _spec(codename) is None:
                raise ForbiddenError("Not permitted")


def assign_responsibility(
    principal: Principal,
    *,
    membership_id: UUID,
    role_id: UUID,
    reason: str,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> RoleAssignment:
    """Assign one role bundle to a member, enforcing the ceiling before any row is written.

    The grantor must hold ``authorization.assign_role`` (sensitive, step-up); the ceiling is evaluated
    against the grantor's *effective* permission set. The refusal is server-side and happens before the
    assignment exists, so a crafted request cannot create authority the grantor lacks.
    """
    authorize_tenant(principal, ASSIGN_ROLE, object_school_id=require_tenant().school_id, now=now)
    reason = reason.strip()
    if not reason:
        raise ConflictError("a typed reason is required to delegate a responsibility")
    membership = _membership_of(membership_id)
    role = _role(role_id)
    try:
        roles = require_delegable_roles(principal, role_ids=[role.id])
    except ForbiddenError:
        events.emit(
            events_sink,
            events.STAFF_DELEGATION_REFUSED,
            occurred_at=now,
            school_id=require_tenant().school_id,
            actor_kind="tenant",
            actor_id=principal.user.id if principal.user is not None else None,
            entity_id=membership.id,
            reason="refused",
        )
        raise
    role = roles[0]
    try:
        with transaction.atomic():
            assignment, _created = RoleAssignment.objects.get_or_create(
                membership=membership, role=role
            )
    except IntegrityError as exc:  # pragma: no cover - defensive
        raise ConflictError("the responsibility could not be assigned") from exc
    events.emit(
        events_sink,
        events.STAFF_ROLE_ASSIGNED,
        occurred_at=now,
        school_id=require_tenant().school_id,
        actor_kind="tenant",
        actor_id=principal.user.id if principal.user is not None else None,
        entity_id=assignment.id,
        reason=reason,
    )
    return cast("RoleAssignment", assignment)
