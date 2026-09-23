# Seed the attendance permission rows and the default attendance authority of the shipped role templates.
#
# Two things happen here, and both are deliberate.
#
# First, the registry table `permission` gets one row per codename this domain declares, matching
# `domains/attendance/permissions.py`. The six codenames `docs/security/PERMISSION-MATRIX.md` section 7
# names are seeded, plus two this slice adds (`close_attendance_register`, `view_attendance_summary`).
# PD-069 (2026-09-23) authorises the two additions and the `Secretary` default below, and
# `PERMISSION-MATRIX.md` section 7.1 records them, so the grant is a traceable accepted decision rather
# than an unreported or pending change.
#
# Second, the shipped templates receive exactly the default authority the matrix marks `Y` or `S`:
#
#   * Owner (`...0001`): `view_student_attendance`, `view_staff_attendance` (both `Y`). The two added
#     codenames are granted here as well, because the Owner Command Centre reads the aggregate summary
#     and register finalisation is the proprietor's governance act; this is the recorded extension of a
#     matrix that does not yet carry either codename. `configure_attendance_states` is `O` for the Owner,
#     so it is registered but not granted.
#   * Administrator (`...0002`): `view_student_attendance`, `mark_staff_attendance`,
#     `view_staff_attendance`, `configure_attendance_states` (all `Y`). Marking and editing student
#     attendance are `O`, so they are registered but not granted.
#   * Teacher (`...0004`): `mark_student_attendance`, `edit_student_attendance`, `view_student_attendance`
#     (all `S`).
#   * Bursar (`...0007`): `view_staff_attendance` (`Y`).
#   * Secretary (`...0006`): `mark_student_attendance`, `view_student_attendance`. The matrix has no
#     Secretary column, so PD-069 records this founder-directed default for the front-desk scanner the
#     slice describes, and `PERMISSION-MATRIX.md` section 7.1 records it. No correction, closure,
#     configuration, staff-attendance or platform authority is granted.
#
# `role` is FORCE row-level-secured and the migration role is subject to the policy, so the NULL-school
# template links are inserted with FORCE lifted, in a non-atomic migration, exactly as
# `authorization/0005_teacher_directory_grant` and `organization/0003_seed_owner_role_template` do.
#
# Default attendance *states* (Present, Late, Excused, Absent) are deliberately NOT seeded here.
# `attendance_state` is a tenant table under FORCE row-level security; a migration has no tenant context,
# and the repository's established rule is that tenant data is provisioned through the owning domain, not
# through a data migration. `services.ensure_default_states` provisions them for a school the first time
# any attendance function runs, which covers both schools that predate this feature and schools created
# later. The provisioning tuple lives in `domains/attendance/defaults.py`.
#
# The statements are literals rather than values assembled from Python, for the same reason as the sibling
# seeds: a migration records what was done, and an edit to `permissions.py` must not silently rewrite
# history.

from __future__ import annotations

from typing import Any, ClassVar

from django.db import migrations  # type: ignore[import-untyped]

_OWNER = "b0b1a5e2-0000-4000-8000-000000000001"
_ADMINISTRATOR = "b0b1a5e2-0000-4000-8000-000000000002"
_TEACHER = "b0b1a5e2-0000-4000-8000-000000000004"
_FRONT_DESK = "b0b1a5e2-0000-4000-8000-000000000006"
_BURSAR = "b0b1a5e2-0000-4000-8000-000000000007"

_SEED_SQL = """
    INSERT INTO permission
        (codename, domain, scope_kind, is_sensitive, requires_step_up, is_delegable, description)
    VALUES
        ('attendance.view_student_attendance', 'attendance', 'student', false, false, true,
         'Read one student''s daily attendance records'),
        ('attendance.mark_student_attendance', 'attendance', 'class', false, false, true,
         'Record a student''s daily attendance by card scan or manual register'),
        ('attendance.edit_student_attendance', 'attendance', 'class', false, false, false,
         'Correct a student''s daily attendance; the reason is mandatory'),
        ('attendance.close_attendance_register', 'attendance', 'class', false, true, false,
         'Finalise a day''s register, converting unmarked students to the school''s absent state'),
        ('attendance.view_attendance_summary', 'attendance', 'none', false, false, true,
         'Read aggregate daily attendance counts that name no individual student'),
        ('attendance.mark_staff_attendance', 'attendance', 'none', false, false, false,
         'Record staff attendance (registered; no module in this slice exercises it)'),
        ('attendance.view_staff_attendance', 'attendance', 'department', false, false, false,
         'Read staff attendance (registered; no module in this slice exercises it)'),
        ('attendance.configure_attendance_states', 'attendance', 'none', false, true, false,
         'Configure the school''s attendance states and which count as present');

    INSERT INTO role_permission (id, role_id, permission_id)
    SELECT gen_random_uuid(), 'b0b1a5e2-0000-4000-8000-000000000001', codename
    FROM permission WHERE codename IN (
        'attendance.view_student_attendance',
        'attendance.view_staff_attendance',
        'attendance.close_attendance_register',
        'attendance.view_attendance_summary'
    );

    INSERT INTO role_permission (id, role_id, permission_id)
    SELECT gen_random_uuid(), 'b0b1a5e2-0000-4000-8000-000000000002', codename
    FROM permission WHERE codename IN (
        'attendance.view_student_attendance',
        'attendance.mark_staff_attendance',
        'attendance.view_staff_attendance',
        'attendance.configure_attendance_states'
    );

    INSERT INTO role_permission (id, role_id, permission_id)
    SELECT gen_random_uuid(), 'b0b1a5e2-0000-4000-8000-000000000004', codename
    FROM permission WHERE codename IN (
        'attendance.mark_student_attendance',
        'attendance.edit_student_attendance',
        'attendance.view_student_attendance'
    );

    INSERT INTO role_permission (id, role_id, permission_id)
    SELECT gen_random_uuid(), 'b0b1a5e2-0000-4000-8000-000000000006', codename
    FROM permission WHERE codename IN (
        'attendance.mark_student_attendance',
        'attendance.view_student_attendance'
    );

    INSERT INTO role_permission (id, role_id, permission_id)
    SELECT gen_random_uuid(), 'b0b1a5e2-0000-4000-8000-000000000007', codename
    FROM permission WHERE codename IN (
        'attendance.view_staff_attendance'
    );
"""

_UNSEED_SQL = """
    DELETE FROM role_permission
    WHERE role_id IN (
        'b0b1a5e2-0000-4000-8000-000000000001',
        'b0b1a5e2-0000-4000-8000-000000000002',
        'b0b1a5e2-0000-4000-8000-000000000004',
        'b0b1a5e2-0000-4000-8000-000000000006',
        'b0b1a5e2-0000-4000-8000-000000000007'
    )
      AND permission_id LIKE 'attendance.%';

    DELETE FROM permission WHERE domain = 'attendance';
"""


class Migration(migrations.Migration):  # type: ignore[misc]
    # Non-atomic: the FORCE toggle around the ROLE links must commit before the ALTER can run.
    atomic = False

    dependencies: ClassVar[list[tuple[str, str]]] = [
        ("attendance", "0001_initial_attendance"),
        ("authorization", "0005_teacher_directory_grant"),
        ("organization", "0003_seed_owner_role_template"),
    ]

    operations: ClassVar[list[Any]] = [
        migrations.RunSQL(
            sql="ALTER TABLE role NO FORCE ROW LEVEL SECURITY",
            reverse_sql="ALTER TABLE role FORCE ROW LEVEL SECURITY",
        ),
        migrations.RunSQL(sql=_SEED_SQL, reverse_sql=_UNSEED_SQL),
        migrations.RunSQL(
            sql="ALTER TABLE role FORCE ROW LEVEL SECURITY",
            reverse_sql="ALTER TABLE role NO FORCE ROW LEVEL SECURITY",
        ),
    ]
