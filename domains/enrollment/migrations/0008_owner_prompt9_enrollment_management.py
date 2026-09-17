# Grant the initial School Owner the enrollment management codenames Prompt 9 delivered.
#
# The matrix marks these codenames `O` ("not in the template"), so the Prompt 9 seed (0003) registered
# them but did not put them on the owner template. Prompt 9 has no role-administration surface yet, so
# the enrollment controls that ship with the academic configuration shell (enroll, withdraw, promote,
# student and guardian relationship edits) were unreachable by every real principal. The founder
# refinement recorded in `docs/security/PERMISSION-MATRIX.md` section 5 and PD-058 closes that gap for
# the initial Owner without redefining `O` globally.
#
# This is a grant migration on top of 0003, not an edit to it. Only these five enrollment management
# codenames are granted; no platform, ownership-transfer, restricted safeguarding/health or future
# Assessment/Results codename is touched.

from __future__ import annotations

from typing import Any, ClassVar

from django.db import migrations  # type: ignore[import-untyped]

_SEED_SQL = """
    INSERT INTO role_permission (id, role_id, permission_id)
    SELECT gen_random_uuid(), 'b0b1a5e2-0000-4000-8000-000000000001', codename
    FROM permission
    WHERE codename IN (
        'enrollment.create_student',
        'enrollment.edit_student',
        'enrollment.manage_guardian_relationship',
        'enrollment.withdraw_student',
        'enrollment.promote_students'
    );
"""

_UNSEED_SQL = """
    DELETE FROM role_permission
    WHERE role_id = 'b0b1a5e2-0000-4000-8000-000000000001'
      AND permission_id IN (
          'enrollment.create_student',
          'enrollment.edit_student',
          'enrollment.manage_guardian_relationship',
          'enrollment.withdraw_student',
          'enrollment.promote_students'
      );
"""


class Migration(migrations.Migration):  # type: ignore[misc]
    dependencies: ClassVar[list[tuple[str, str]]] = [
        ("enrollment", "0007_staff_profile_school_id_unique"),
        ("organization", "0003_seed_owner_role_template"),
    ]

    operations: ClassVar[list[Any]] = [
        migrations.RunSQL(sql=_SEED_SQL, reverse_sql=_UNSEED_SQL),
    ]
