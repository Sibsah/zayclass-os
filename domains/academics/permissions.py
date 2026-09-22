"""Academics domain permission declarations (ADR-0013).

The canonical set is fixed by ``docs/security/PERMISSION-MATRIX.md`` section 4, which this module mirrors
exactly. Sensitivity mapping is from the matrix markers: ``[M]`` (MFA to hold) is ``is_sensitive`` and
``[U]`` (step-up to exercise) is ``requires_step_up``. ``[R]`` (reason-mandatory) has no registry field
because it is a property of the operation's payload, not of the authority; it is enforced in
``services.py`` where the reason is written down.

The two timetable codenames in the matrix are deliberately **not** declared here. ADR-0012 defers
realtime transport and ``docs/roadmap/V1-V2-FUTURE.md`` places timetable in V2, so declaring the codename
now would register an authority no module exercises. The omission is recorded rather than improvised.

``view_student_academics`` is declared with the ``class`` scope the matrix gives it. The kernel engine does
not yet filter by scope object; the domain enforces the object-level half of that layer in ``policies.py``
(the guardian-of-record and own-record checks) and the residual scope filtering is recorded as a Prompt 10
onward obligation rather than silently ignored.
"""

from __future__ import annotations

from datetime import timedelta

from platform_core.authorization.permissions import PermissionSpec

STEP_UP_MAX_AGE = timedelta(minutes=5)


def _step_up(
    codename: str, *, scope_kind: str, description: str, sensitive: bool = False
) -> PermissionSpec:
    return PermissionSpec(
        codename,
        domain="academics",
        scope_kind=scope_kind,
        is_sensitive=sensitive,
        requires_step_up=True,
        step_up_max_age=STEP_UP_MAX_AGE,
        description=description,
    )


ACADEMICS_PERMISSIONS: tuple[PermissionSpec, ...] = (
    PermissionSpec(
        "academics.view_structure",
        domain="academics",
        scope_kind="none",
        is_delegable=True,
        description="Read the school's class, arm, department, subject and progression structure",
    ),
    _step_up(
        "academics.manage_session_and_term",
        scope_kind="none",
        sensitive=True,
        description="Create or change academic sessions and the terms inside them",
    ),
    _step_up(
        "academics.manage_class",
        scope_kind="campus",
        description="Create or change classes, their arms and their progression edges",
    ),
    _step_up(
        "academics.manage_subject",
        scope_kind="department",
        description="Create or change subjects and the classes they are offered to",
    ),
    _step_up(
        "academics.manage_department",
        scope_kind="none",
        description="Create or change academic departments",
    ),
    _step_up(
        "academics.assign_teacher",
        scope_kind="department",
        description="Assign or revoke a teacher's subject and class-supervision assignments",
    ),
    PermissionSpec(
        "academics.view_academic_summary",
        domain="academics",
        scope_kind="none",
        description="Read an aggregate academic summary that names no individual student's marks",
    ),
    PermissionSpec(
        "academics.view_student_academics",
        domain="academics",
        scope_kind="class",
        description=(
            "Read one student's academic placement; a guardian reaches only their own children and a "
            "student only their own record"
        ),
    ),
)
