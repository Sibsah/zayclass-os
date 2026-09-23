# Align the seeded `permission.is_delegable` flags with the registry after the attendance slice's first
# pass set four of them false.
#
# ADR-0024 section 1 condition 2 says only a codename marked delegable may be conferred, and
# `domains/enrollment/delegation.py::require_storable_roles` enforces the stricter form at invitation
# acceptance: a stored role is conferable only if *every* codename it carries is in the registry's
# delegable set. The shipped Administrator, Teacher and Bursar templates carry
# `attendance.edit_student_attendance`, `attendance.mark_staff_attendance`,
# `attendance.view_staff_attendance` and `attendance.configure_attendance_states`. With `0002` seeding
# those four as delegable = false, accepting an invitation to any of those templates raised
# `ForbiddenError` - the templates were un-conferable. Every other shipped non-Owner template already
# carries only delegable codenames, so this restores that established rule rather than inventing one.
#
# `attendance.close_attendance_register` stays non-delegable: only the Owner template carries it, and the
# Owner template is itself never conferable. The `[U]` step-up requirement on
# `configure_attendance_states` still gates exercise; delegability governs conferral only. The flags are
# literals, so an edit to `permissions.py` cannot rewrite history.

from __future__ import annotations

from typing import Any, ClassVar

from django.db import migrations  # type: ignore[import-untyped]

_DELEGABLE_SQL = """
    UPDATE permission SET is_delegable = true
    WHERE codename IN (
        'attendance.edit_student_attendance',
        'attendance.mark_staff_attendance',
        'attendance.view_staff_attendance',
        'attendance.configure_attendance_states'
    );
"""

_RESTORE_SQL = """
    UPDATE permission SET is_delegable = false
    WHERE codename IN (
        'attendance.edit_student_attendance',
        'attendance.mark_staff_attendance',
        'attendance.view_staff_attendance',
        'attendance.configure_attendance_states'
    );
"""


class Migration(migrations.Migration):  # type: ignore[misc]
    dependencies: ClassVar[list[tuple[str, str]]] = [
        ("attendance", "0003_owner_attendance_grants"),
    ]

    operations: ClassVar[list[Any]] = [
        migrations.RunSQL(sql=_DELEGABLE_SQL, reverse_sql=_RESTORE_SQL),
    ]
