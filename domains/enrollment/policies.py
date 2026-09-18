"""Policy objects for the enrollment domain (ADR-0013, ``docs/architecture/05-AUTHORIZATION.md`` section 2).

Authorization lives here and in ``services.py``, never in a view. ``authorize_tenant`` delegates the
layered decision to the kernel engine (``evaluate_layers``) so the domain does not grow a second,
divergent notion of what "authorized" means.

``require_student_access`` adds the object-level half of the ``student`` scope, which is the permission
behind the mandatory test "Parent A cannot access another parent's child" (PRM-019, SEC-002):

* a staff principal holding the codename passes; the kernel does not yet filter by class/campus scope,
  and that residual is a recorded platform obligation rather than something this module pretends to do;
* a guardian passes only when an *active* ``GuardianRelationship`` links them to that specific student
  and the guardian's own ``restriction_state`` is active - the relationship is the sole basis of a
  parent's access, so an unlinked guardian, a guardian of a different child, or a guardian whose link
  has been ended is refused with the non-disclosing not-found so the route cannot be used to enumerate
  children;
* a student reaches only their own record, and because ``ERD.md`` section 3 declares no link from
  ``STUDENT`` to a ``User``, no student self-access path exists yet: the check fails closed and the
  missing link is recorded for the module that owns student accounts rather than guessed at here.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from platform_core.authorization.permissions import PermissionSpec, tenant_permissions
from platform_core.authorization.policies import Principal, enforce, evaluate_layers
from platform_core.common.errors import ForbiddenError, NotFoundError
from platform_core.tenancy.context import require_tenant

VIEW_STUDENT_PROFILE = "enrollment.view_student_profile"
VIEW_GUARDIAN_PROFILE = "enrollment.view_guardian_profile"
VIEW_DIRECTORY = "staff.view_directory"
VIEW_PERSON_DOCUMENT = "documents.view_person_document"


def _tenant_spec(codename: str) -> PermissionSpec:
    for spec in tenant_permissions():
        if spec.codename == codename:
            return spec
    raise RuntimeError(f"{codename} is not in the tenant permission registry")


def authorize_tenant(
    principal: Principal, codename: str, *, object_school_id: UUID | None, now: datetime
) -> None:
    """Enforce the seven layers for a tenant-plane enrollment operation."""
    enforce(
        evaluate_layers(
            principal,
            permission=_tenant_spec(codename),
            object_school_id=object_school_id,
            now=now,
        )
    )


def require_student_access(principal: Principal, *, student_id: UUID, now: datetime) -> None:
    """The object-level half of ``enrollment.view_student_profile`` (PRM-019, SEC-002)."""
    # Local imports keep model and identity-plane imports out of the policy module's import time,
    # matching the local-import precedent in ``apps.ready`` and ``domains.academics.policies``.
    from domains.enrollment.models import GuardianRelationship, RestrictionState

    school_id = require_tenant().school_id
    authorize_tenant(principal, VIEW_STUDENT_PROFILE, object_school_id=school_id, now=now)

    membership = principal.membership
    person_type = membership.person_type if membership is not None else None
    if person_type == "staff":
        return
    if person_type == "guardian" and principal.user is not None:
        linked = GuardianRelationship.objects.filter(
            school_id=school_id,
            student_id=student_id,
            is_active=True,
            guardian__user_id=principal.user.id,
            guardian__restriction_state=RestrictionState.ACTIVE,
        ).exists()
        if linked:
            return
    raise NotFoundError("not found")


def require_staff_plane(principal: Principal) -> None:
    """A tenant staff principal, used by services that act on the staff record itself.

    The layered decision is already made by the caller; this only asserts the acting principal is a
    staff member of the school, so an operation on an employment record cannot be driven by a guardian
    or student membership that somehow carried the codename.
    """
    if principal.membership is None or principal.membership.person_type != "staff":
        raise ForbiddenError("Not permitted")


def require_guardian_access(principal: Principal, *, guardian_id: UUID, now: datetime) -> None:
    """The object-level half of ``enrollment.view_guardian_profile``.

    A staff principal holding the codename passes. A guardian reaches only their *own* guardian
    record: the record is matched by ``user_id`` against the acting principal, so Guardian A can never
    read Guardian B's contact data, and a guardian with no matching record fails closed as not-found
    rather than confirming whether the id exists.
    """
    from domains.enrollment.models import Guardian

    school_id = require_tenant().school_id
    authorize_tenant(principal, VIEW_GUARDIAN_PROFILE, object_school_id=school_id, now=now)

    membership = principal.membership
    person_type = membership.person_type if membership is not None else None
    if person_type == "staff":
        return
    if person_type == "guardian" and principal.user is not None:
        own = Guardian.objects.filter(
            id=guardian_id, school_id=school_id, user_id=principal.user.id
        ).exists()
        if own:
            return
    raise NotFoundError("not found")


def require_person_subject_access(
    principal: Principal, *, subject_kind: str, subject_id: UUID, now: datetime
) -> None:
    """Resolve a document's owning person and apply that person's object-level rule.

    A person document inherits its access decision from the person it hangs off: a student document
    follows ``require_student_access``, a guardian document follows ``require_guardian_access``, and a
    staff document requires a staff principal holding ``staff.view_directory``. This is what keeps a
    document from becoming a side door around the People rules - a guardian cannot read a document
    attached to another family's child, and a guardian cannot read any staff document.
    """
    from domains.enrollment.models import Guardian, StaffProfile, Student

    school_id = require_tenant().school_id
    if subject_kind == "student":
        require_student_access(principal, student_id=subject_id, now=now)
    elif subject_kind == "guardian":
        require_guardian_access(principal, guardian_id=subject_id, now=now)
    elif subject_kind == "staff":
        authorize_tenant(principal, VIEW_DIRECTORY, object_school_id=school_id, now=now)
        require_staff_plane(principal)
    else:
        raise NotFoundError("not found")

    model = {"student": Student, "guardian": Guardian, "staff": StaffProfile}[subject_kind]
    if not model.objects.filter(id=subject_id, school_id=school_id).exists():
        raise NotFoundError("not found")
