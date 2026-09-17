"""Policy objects for the academics domain (ADR-0013, ``docs/architecture/05-AUTHORIZATION.md`` section 2).

Authorization lives here and in ``services.py``, never in a view. ``authorize_tenant`` delegates the
layered decision to the kernel engine (``evaluate_layers``) so the academics domain does not grow a
second, divergent notion of what "authorized" means. ``require_offering_assignment`` adds the object-level
half of the scope layer for the one case the matrix names with a real authorization consequence: a teacher
acting on a subject offering must hold an *active* assignment to that offering, and holding a teaching
role is not enough (PROMPT 9 founder constraint; PRM-020, SEC-003).

The kernel engine does not yet filter a principal's permissions by their scope objects - the resolved
permission set is flat, and ``RoleAssignment.scope_ref``/``PermissionGrant.scope_ref`` are stored but not
consulted. That is a platform-wide gap rather than an academics one; this module enforces the object-level
checks that are decidable from the data ``PROMPT 9`` owns (a guardian's relationship to a child, a
teacher's assignment to an offering) and the residual campus/department/class scope filtering is recorded
as an obligation rather than treated as discharged.

``require_offering_assignment`` is retained as a required control for the Prompt 11 assessment score-entry
integration (LOW-4). Prompt 9 delivered no score-entry or score-edit consumer, so today it is exercised
only by its tests and protects no runtime path; it must not be described as protecting one until Prompt 11
wires it in.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from platform_core.authorization.permissions import PermissionSpec, tenant_permissions
from platform_core.authorization.policies import Principal, enforce, evaluate_layers
from platform_core.common.errors import ForbiddenError, UnauthorizedError


def _tenant_spec(codename: str) -> PermissionSpec:
    for spec in tenant_permissions():
        if spec.codename == codename:
            return spec
    raise RuntimeError(f"{codename} is not in the tenant permission registry")


def authorize_tenant(
    principal: Principal, codename: str, *, object_school_id: UUID | None, now: datetime
) -> None:
    """Enforce the seven layers for a tenant-plane academics operation."""
    enforce(
        evaluate_layers(
            principal,
            permission=_tenant_spec(codename),
            object_school_id=object_school_id,
            now=now,
        )
    )


def require_offering_assignment(
    principal: Principal,
    *,
    offering_id: UUID,
    now: datetime,
    academic_session_id: UUID | None = None,
) -> None:
    """The acting staff member must hold an active assignment to a live ``offering_id``.

    A staff principal is bound to a staff member by the ``User`` the profile references; a principal who
    holds the permission but has no profile, no assignment to this offering, or an assignment that has
    been revoked is refused. A non-staff principal (a guardian, a student) never passes this check even
    if a role somehow carried the codename: teaching authority is derived from the assignment, not from a
    permission codename alone.

    Archiving is a lifecycle action, not a deletion, so a historical assignment row survives its
    offering (LOW-2). Present authority, however, must not survive it: the assignment is honoured only
    while the offering and the structure it references (session, class, subject, and the term when one is
    attached) are still live. This is the smallest coherent liveness rule consistent with ADR-0017: the
    history remains interpretable, and no bulk delete is needed to withdraw present authority.
    """
    # Imported locally so the policy module has no model import at package import time, matching the
    # local-import precedent in ``apps.ready``.
    from django.db.models import Q  # type: ignore[import-untyped]

    from domains.academics.models import TeacherAssignment

    if principal.user is None or principal.membership is None:
        raise UnauthorizedError("Authentication required")
    if principal.membership.person_type != "staff":
        raise ForbiddenError("Not permitted")
    assigned = TeacherAssignment.objects.filter(
        Q(term__isnull=True) | Q(term__is_archived=False),
        school_id=principal.tenant.school_id,
        subject_class_assignment_id=offering_id,
        revoked_at__isnull=True,
        staff__user=principal.user,
        subject_class_assignment__is_archived=False,
        subject_class_assignment__session__is_archived=False,
        subject_class_assignment__school_class__is_archived=False,
        subject_class_assignment__subject__is_archived=False,
    )
    if academic_session_id is not None:
        assigned = assigned.filter(subject_class_assignment__session_id=academic_session_id)
    if not assigned.exists():
        raise ForbiddenError("Not permitted")
