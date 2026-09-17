"""Enrollment domain permission declarations (ADR-0013).

The canonical set is fixed by ``docs/security/PERMISSION-MATRIX.md`` section 5. ``[M]`` maps to
``is_sensitive`` and ``[U]`` to ``requires_step_up``; ``[R]`` is reason-mandatory and is enforced in
``services.py`` because it is a property of the payload rather than of the authority.

This module declares only the codenames PROMPT 9's minimum People foundation needs. The broader Student,
Guardian and Staff product (admissions, health, documents, import/export, parent portal) belongs to
PROMPT 10 and its codenames are not invented here.

The ``student`` scope on ``view_student_profile`` is the authority behind PRM-019 and SEC-002: a guardian
reaches a child only through an active ``GuardianRelationship``, and a student only their own record.
That object-level check lives in ``policies.py``; the kernel engine's scope-object filtering is not yet
wired for any domain, and that residual is recorded rather than treated as done.
"""

from __future__ import annotations

from datetime import timedelta

from platform_core.authorization.permissions import PermissionSpec

STEP_UP_MAX_AGE = timedelta(minutes=5)


def _step_up(
    codename: str,
    *,
    scope_kind: str,
    description: str,
    sensitive: bool = False,
    reason_required: bool = False,
) -> PermissionSpec:
    note = "Reason-mandatory. " if reason_required else ""
    return PermissionSpec(
        codename,
        domain="enrollment",
        scope_kind=scope_kind,
        is_sensitive=sensitive,
        requires_step_up=True,
        step_up_max_age=STEP_UP_MAX_AGE,
        description=note + description,
    )


ENROLLMENT_PERMISSIONS: tuple[PermissionSpec, ...] = (
    PermissionSpec(
        "enrollment.view_student_list",
        domain="enrollment",
        scope_kind="class",
        description="List the students of a class the principal may see",
    ),
    PermissionSpec(
        "enrollment.view_student_profile",
        domain="enrollment",
        scope_kind="student",
        description=(
            "Read one student's profile; a guardian reaches only their own children and a student only "
            "their own record"
        ),
    ),
    _step_up(
        "enrollment.create_student",
        scope_kind="none",
        description="Create a student record",
    ),
    _step_up(
        "enrollment.edit_student",
        scope_kind="none",
        description="Change a student record",
    ),
    _step_up(
        "enrollment.manage_guardian_relationship",
        scope_kind="none",
        sensitive=True,
        reason_required=True,
        description=(
            "Create, change or end a guardian-to-student relationship, which is the sole basis of a "
            "parent's access to a child"
        ),
    ),
    _step_up(
        "enrollment.withdraw_student",
        scope_kind="none",
        sensitive=True,
        reason_required=True,
        description="Withdraw a student from the school without destroying their history",
    ),
    _step_up(
        "enrollment.promote_students",
        scope_kind="none",
        sensitive=True,
        description="Record a student's progression to the next session as a new enrollment",
    ),
    PermissionSpec(
        "enrollment.view_alumni",
        domain="enrollment",
        scope_kind="none",
        description="Read the list of students who have left or graduated",
    ),
)
