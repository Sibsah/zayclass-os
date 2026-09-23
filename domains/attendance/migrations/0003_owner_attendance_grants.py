# Complete the Owner template's attendance authority so the delegation ceiling stays satisfiable.
#
# ADR-0024's ceiling lets an owner-governance principal confer only permissions the owner already holds,
# and the shipped Administrator and Teacher templates carry attendance codenames. `0002` granted the
# Owner the matrix's explicit `Y` cells but withheld `mark_student_attendance`, `edit_student_attendance`,
# `mark_staff_attendance` and `configure_attendance_states` as the matrix left them blank. That made the
# Administrator and Teacher roles undelegable by the school owner - a functional contradiction between
# the matrix and the ceiling that only appeared once attendance permissions existed.
#
# PD-070 (2026-09-23) resolves it: the School owner/proprietor holds the full tenant attendance set,
# because the owner is the school's top tenant-plane authority and must be able to operate and delegate
# the register. This grants four tenant codenames only; it confers no platform authority and does not
# touch the Secretary default PD-069 records. `PERMISSION-MATRIX.md` section 7.1 records the corrected
# `OWN` cells. The statements are literals, so an edit to `permissions.py` cannot rewrite history.
#
# `role` is FORCE row-level-secured and the migration role is subject to the policy, so the NULL-school
# template links are inserted with FORCE lifted, in a non-atomic migration, exactly as `0002` and its
# siblings do.

from __future__ import annotations

from typing import Any, ClassVar

from django.db import migrations  # type: ignore[import-untyped]

_OWNER = "b0b1a5e2-0000-4000-8000-000000000001"

_GRANT_SQL = """
    INSERT INTO role_permission (id, role_id, permission_id)
    SELECT gen_random_uuid(), 'b0b1a5e2-0000-4000-8000-000000000001', codename
    FROM permission WHERE codename IN (
        'attendance.mark_student_attendance',
        'attendance.edit_student_attendance',
        'attendance.mark_staff_attendance',
        'attendance.configure_attendance_states'
    );
"""

_REVOKE_SQL = """
    DELETE FROM role_permission
    WHERE role_id = 'b0b1a5e2-0000-4000-8000-000000000001'
      AND permission_id IN (
        'attendance.mark_student_attendance',
        'attendance.edit_student_attendance',
        'attendance.mark_staff_attendance',
        'attendance.configure_attendance_states'
      );
"""


class Migration(migrations.Migration):  # type: ignore[misc]
    # Non-atomic: the FORCE toggle around the ROLE links must commit before the ALTER can run.
    atomic = False

    dependencies: ClassVar[list[tuple[str, str]]] = [
        ("attendance", "0002_seed_attendance_permissions"),
    ]

    operations: ClassVar[list[Any]] = [
        migrations.RunSQL(
            sql="ALTER TABLE role NO FORCE ROW LEVEL SECURITY",
            reverse_sql="ALTER TABLE role FORCE ROW LEVEL SECURITY",
        ),
        migrations.RunSQL(sql=_GRANT_SQL, reverse_sql=_REVOKE_SQL),
        migrations.RunSQL(
            sql="ALTER TABLE role FORCE ROW LEVEL SECURITY",
            reverse_sql="ALTER TABLE role NO FORCE ROW LEVEL SECURITY",
        ),
    ]
