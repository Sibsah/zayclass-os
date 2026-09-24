"""Attendance domain permission declarations (ADR-0013).

The canonical set is fixed by ``docs/security/PERMISSION-MATRIX.md`` section 7. That section names six
codenames; this module declares them, and adds two the matrix does not yet carry but the founder-directed
slice requires:

* ``attendance.close_attendance_register`` - finalising a day's register converts unmarked students to
  ``Absent`` and is a sensitive, irreversible-in-the-ordinary-course operation, so it is a distinct
  ``[U]`` (step-up) authority rather than overloaded onto marking.
* ``attendance.view_attendance_summary`` - reading the aggregate counts, kept separate from reading a
  named student's record so a school can grant one without the other.

Both additions, and the matrix omission they imply, are recorded by PD-069 (2026-09-23) and
``PERMISSION-MATRIX.md`` section 7.1, not left silent.

Sensitivity mapping follows the matrix markers: ``[M]`` (MFA to hold) is ``is_sensitive``, ``[U]``
(step-up to exercise) is ``requires_step_up``. ``[R]`` (reason-mandatory) is a property of the operation,
not the authority, so it is enforced in ``services.py`` where the reason is written down. Staff-attendance
codenames are registered for registry completeness but no endpoint exercises them in this slice; that is
stated, not implied as delivered.

Delegability (ADR-0024 section 1 condition 2) is not a comment on how sensitive a codename is. Every
codename carried by a shipped non-Owner template is ``is_delegable``, because ``require_storable_roles``
refuses an invitation to any stored role carrying even one non-delegable codename: a shipped Teacher,
Administrator or Bursar template that withheld delegability could never be conferred. So
``edit_student_attendance``, ``mark_staff_attendance``, ``view_staff_attendance`` and
``configure_attendance_states`` are delegable, matching the established rule that the shipped templates
carry only delegable authority. ``close_attendance_register`` stays non-delegable because only the Owner
template carries it and the Owner template is itself never conferred; the ``[U]`` step-up requirement
still gates exercise regardless of delegability.

The kernel engine does not yet filter permissions by scope object (the resolved set is flat), so the
``class``/``student`` scope filtering is a recorded residual enforced only where decidable; the attendance
policy enforces the object-level tenant and liveness checks it can. ADR-0028 decides how scope is meant to
confine a grant, and PD-071 records its implementation as the next authorization slice and a pre-pilot
gate; until that lands, holding ``attendance.mark_student_attendance`` is school-wide and no document here
may describe scope enforcement as delivered.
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
    delegable: bool = False,
) -> PermissionSpec:
    return PermissionSpec(
        codename,
        domain="attendance",
        scope_kind=scope_kind,
        is_sensitive=sensitive,
        requires_step_up=True,
        step_up_max_age=STEP_UP_MAX_AGE,
        is_delegable=delegable,
        description=description,
    )


ATTENDANCE_PERMISSIONS: tuple[PermissionSpec, ...] = (
    PermissionSpec(
        "attendance.view_student_attendance",
        domain="attendance",
        scope_kind="student",
        is_delegable=True,
        description="Read one student's daily attendance records",
    ),
    PermissionSpec(
        "attendance.mark_student_attendance",
        domain="attendance",
        scope_kind="class",
        is_delegable=True,
        description="Record a student's daily attendance by card scan or manual register",
    ),
    PermissionSpec(
        "attendance.edit_student_attendance",
        domain="attendance",
        scope_kind="class",
        is_delegable=True,
        description="Correct a student's daily attendance; the reason is mandatory",
    ),
    _step_up(
        "attendance.close_attendance_register",
        scope_kind="class",
        description=(
            "Finalise a day's register, converting unmarked students to the school's absent state"
        ),
    ),
    PermissionSpec(
        "attendance.view_attendance_summary",
        domain="attendance",
        scope_kind="none",
        is_delegable=True,
        description="Read aggregate daily attendance counts that name no individual student",
    ),
    PermissionSpec(
        "attendance.mark_staff_attendance",
        domain="attendance",
        scope_kind="none",
        is_delegable=True,
        description="Record staff attendance (registered; no module in this slice exercises it)",
    ),
    PermissionSpec(
        "attendance.view_staff_attendance",
        domain="attendance",
        scope_kind="department",
        is_delegable=True,
        description="Read staff attendance (registered; no module in this slice exercises it)",
    ),
    _step_up(
        "attendance.configure_attendance_states",
        scope_kind="none",
        delegable=True,
        description="Configure the school's attendance states and which count as present",
    ),
)
