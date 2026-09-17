# Grant the initial School Owner the academics management codenames Prompt 9 delivered.
#
# The matrix marks these codenames `O` ("not in the template; commonly enabled by schools; safe to
# enable"), so the Prompt 9 seed (0004) registered them but did not put them on the owner template.
# Prompt 9 has no role-administration surface yet, so an accepted Owner could not create a session,
# class, department, subject or assignment at all: the academic configuration UI/API shipped unusable
# by every real principal. The founder refinement recorded in
# `docs/security/PERMISSION-MATRIX.md` section 4 and PD-058 closes that specific gap for the initial
# Owner without redefining `O` globally.
#
# This is a grant migration on top of 0004, not an edit to it: the earlier migration stays the record
# of what was applied. Only these five academics management codenames are granted; no platform,
# ownership-transfer, restricted safeguarding/health or future Assessment/Results codename is touched.

from __future__ import annotations

from typing import Any, ClassVar

from django.db import migrations  # type: ignore[import-untyped]

_SEED_SQL = """
    INSERT INTO role_permission (id, role_id, permission_id)
    SELECT gen_random_uuid(), 'b0b1a5e2-0000-4000-8000-000000000001', codename
    FROM permission
    WHERE codename IN (
        'academics.manage_session_and_term',
        'academics.manage_class',
        'academics.manage_subject',
        'academics.manage_department',
        'academics.assign_teacher'
    );
"""

_UNSEED_SQL = """
    DELETE FROM role_permission
    WHERE role_id = 'b0b1a5e2-0000-4000-8000-000000000001'
      AND permission_id IN (
          'academics.manage_session_and_term',
          'academics.manage_class',
          'academics.manage_subject',
          'academics.manage_department',
          'academics.assign_teacher'
      );
"""


class Migration(migrations.Migration):  # type: ignore[misc]
    dependencies: ClassVar[list[tuple[str, str]]] = [
        ("academics", "0007_staff_tenant_fkeys"),
        ("organization", "0003_seed_owner_role_template"),
    ]

    operations: ClassVar[list[Any]] = [
        migrations.RunSQL(sql=_SEED_SQL, reverse_sql=_UNSEED_SQL),
    ]
