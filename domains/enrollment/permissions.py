"""Enrollment domain permission declarations (ADR-0013).

The canonical set is fixed by ``docs/security/PERMISSION-MATRIX.md`` section 5. ``[M]`` maps to
``is_sensitive`` and ``[U]`` to ``requires_step_up``; ``[R]`` is reason-mandatory and is enforced in
``services.py`` because it is a property of the payload rather than of the authority.

PROMPT 9 declares the minimum People and Enrollment foundation its academic shell needs. PROMPT 10
adds the production-grade People codenames - guardian profile contact data, the staff directory and
employment record, sensitive staff fields, people import and People documents - declared in
``PERMISSION-MATRIX.md`` section 5.1 and registered on top of the Prompt 9 rows here. No existing
codename is redefined.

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
    delegable: bool = False,
) -> PermissionSpec:
    note = "Reason-mandatory. " if reason_required else ""
    return PermissionSpec(
        codename,
        domain="enrollment",
        scope_kind=scope_kind,
        is_sensitive=sensitive,
        requires_step_up=True,
        step_up_max_age=STEP_UP_MAX_AGE,
        is_delegable=delegable,
        description=note + description,
    )


ENROLLMENT_PERMISSIONS: tuple[PermissionSpec, ...] = (
    PermissionSpec(
        "enrollment.view_student_list",
        domain="enrollment",
        scope_kind="class",
        is_delegable=True,
        description="List the students of a class the principal may see",
    ),
    PermissionSpec(
        "enrollment.view_student_profile",
        domain="enrollment",
        scope_kind="student",
        is_delegable=True,
        description=(
            "Read one student's profile; a guardian reaches only their own children and a student only "
            "their own record"
        ),
    ),
    _step_up(
        "enrollment.create_student",
        scope_kind="none",
        delegable=True,
        description="Create a student record",
    ),
    _step_up(
        "enrollment.edit_student",
        scope_kind="none",
        delegable=True,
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
    # PROMPT 10 People management. Declared here because the People records live in this domain; the
    # ``staff.*`` and ``documents.*`` codenames carry their own domain label for the same registry.
    PermissionSpec(
        "enrollment.view_guardian_profile",
        domain="enrollment",
        scope_kind="none",
        is_sensitive=True,
        requires_step_up=True,
        step_up_max_age=STEP_UP_MAX_AGE,
        is_delegable=True,
        description=(
            "Read a guardian profile including their contact data (CONFIDENTIAL, ASSUME-BREACH.md "
            "section 10)"
        ),
    ),
    _step_up(
        "enrollment.manage_guardian_profile",
        scope_kind="none",
        delegable=True,
        description="Create or change a guardian profile and contact data",
    ),
    _step_up(
        "enrollment.import_students",
        scope_kind="none",
        sensitive=True,
        description="Import student and guardian records through a validated, previewed batch",
    ),
    _step_up(
        "enrollment.export_students",
        scope_kind="none",
        sensitive=True,
        reason_required=True,
        description=(
            "Export People records; MFA, step-up and a typed reason because bulk export is how a "
            "breach leaves a building"
        ),
    ),
    PermissionSpec(
        "staff.view_directory",
        domain="staff",
        scope_kind="none",
        is_delegable=True,
        description="Read the school's staff directory of employment records",
    ),
    _step_up(
        "staff.manage_profile",
        scope_kind="none",
        delegable=True,
        description="Create or change a staff employment record",
    ),
    PermissionSpec(
        "staff.view_sensitive_profile",
        domain="staff",
        scope_kind="none",
        is_sensitive=True,
        description="Read the sensitive fields of a staff employment record",
    ),
    PermissionSpec(
        "documents.view_person_document",
        domain="documents",
        scope_kind="none",
        is_delegable=True,
        description="Read a person document's metadata and a short-lived reference",
    ),
    _step_up(
        "documents.manage_person_document",
        scope_kind="none",
        sensitive=True,
        reason_required=True,
        description="Attach or revoke a document held against a person",
    ),
)
