# Seed the enrollment permission rows and the owner template's default enrollment authority.
#
# The registry rows match `domains/enrollment/permissions.py`. The owner template gets exactly the
# codenames `docs/security/PERMISSION-MATRIX.md` section 5 marks `Y` for `OWN`: `view_student_list`,
# `view_student_profile` and `view_alumni`. The mutating codenames are marked `O` ("not in the template")
# and, unlike the organization slice where every owner codename was `Y`, are registered but not granted.
#
# Literals rather than values assembled from Python, for the same reason as the organization seed: a
# migration records what was done, and an edit to `permissions.py` must not silently rewrite history.

from __future__ import annotations

from typing import Any, ClassVar

from django.db import migrations  # type: ignore[import-untyped]

_SEED_SQL = """
    INSERT INTO permission
        (codename, domain, scope_kind, is_sensitive, requires_step_up, description)
    VALUES
        ('enrollment.view_student_list', 'enrollment', 'class', false, false,
         'List the students of a class the principal may see'),
        ('enrollment.view_student_profile', 'enrollment', 'student', false, false,
         'Read one student''s profile'),
        ('enrollment.create_student', 'enrollment', 'none', false, true,
         'Create a student record'),
        ('enrollment.edit_student', 'enrollment', 'none', false, true,
         'Change a student record'),
        ('enrollment.manage_guardian_relationship', 'enrollment', 'none', true, true,
         'Reason-mandatory. Create, change or end a guardian-to-student relationship'),
        ('enrollment.withdraw_student', 'enrollment', 'none', true, true,
         'Reason-mandatory. Withdraw a student from the school without destroying their history'),
        ('enrollment.promote_students', 'enrollment', 'none', true, true,
         'Record a student''s progression to the next session as a new enrollment'),
        ('enrollment.view_alumni', 'enrollment', 'none', false, false,
         'Read the list of students who have left or graduated');

    INSERT INTO role_permission (id, role_id, permission_id)
    SELECT gen_random_uuid(), 'b0b1a5e2-0000-4000-8000-000000000001', codename
    FROM permission
    WHERE codename IN (
        'enrollment.view_student_list', 'enrollment.view_student_profile', 'enrollment.view_alumni'
    );
"""

_UNSEED_SQL = """
    DELETE FROM role_permission
    WHERE role_id = 'b0b1a5e2-0000-4000-8000-000000000001'
      AND permission_id IN (
          'enrollment.view_student_list', 'enrollment.view_student_profile', 'enrollment.view_alumni'
      );

    DELETE FROM permission WHERE domain = 'enrollment';
"""


class Migration(migrations.Migration):  # type: ignore[misc]
    dependencies: ClassVar[list[tuple[str, str]]] = [
        ("enrollment", "0002_row_level_security"),
        ("organization", "0003_seed_owner_role_template"),
    ]

    operations: ClassVar[list[Any]] = [
        migrations.RunSQL(sql=_SEED_SQL, reverse_sql=_UNSEED_SQL),
    ]
