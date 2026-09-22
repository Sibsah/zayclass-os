# Grant the Teacher template the staff directory (PD-057 follow-up, ADR-0024 section 5).
#
# A teacher needs to see the school's staff directory: their colleagues and the proprietor, who is a
# staff principal and must not be the one person a teacher cannot look up. The directory is the
# non-sensitive subset of an employment record (name, employee number, job title, category); the
# sensitive fields stay behind `staff.view_sensitive_profile`, which this migration does not touch.
#
# This is an additive forward migration, not an edit to `0004_seed_staff_role_templates`: 0004 has run
# in every provisioned schema, and rewriting applied history would not re-run where the fix is needed.
# `staff.view_directory` is marked delegable by `authorization/0003_permission_is_delegable`, so the
# ordinary three-condition ceiling still confers it and the template stays inside the delegable set.
#
# The statement is a literal for the same reason as the sibling seeds: a migration records what was
# done, and a later edit to `permissions.py` must not silently rewrite history. It is written
# idempotently (``WHERE NOT EXISTS``) so a re-run cannot create a duplicate link.
#
# `role` is FORCE row-level-secured and the migration role is subject to the policy, so the
# NULL-school-template insert runs with FORCE lifted, in a non-atomic migration, exactly as 0004 and
# `organization/0003_seed_owner_role_template` do.

from __future__ import annotations

from typing import Any, ClassVar

from django.db import migrations  # type: ignore[import-untyped]

_GRANT_SQL = """
    INSERT INTO role_permission (id, role_id, permission_id)
    SELECT gen_random_uuid(), 'b0b1a5e2-0000-4000-8000-000000000004', p.codename
    FROM permission AS p
    WHERE p.codename = 'staff.view_directory'
      AND NOT EXISTS (
          SELECT 1 FROM role_permission AS link
          WHERE link.role_id = 'b0b1a5e2-0000-4000-8000-000000000004'
            AND link.permission_id = p.codename
      );
"""

_REVOKE_SQL = """
    DELETE FROM role_permission
    WHERE role_id = 'b0b1a5e2-0000-4000-8000-000000000004'
      AND permission_id = 'staff.view_directory';
"""


class Migration(migrations.Migration):  # type: ignore[misc]
    # Non-atomic: the FORCE toggle around the permission-link insert must commit before the ALTER runs.
    atomic = False

    dependencies: ClassVar[list[tuple[str, str]]] = [
        ("authorization", "0004_seed_staff_role_templates"),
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
