# Seed the academics permission rows and the owner template's default academics authority.
#
# Two things happen here, and the second is deliberately narrow.
#
# First, the registry table `permission` gets one row per codename this domain declares, matching
# `domains/academics/permissions.py`. A `ROLE_PERMISSION` foreign key resolves to it, so the codename has
# to exist as a row before any role can carry it, and the registry source and the database must agree
# (`domains/organization/migrations/0003_seed_owner_role_template.py` sets the same precedent).
#
# Second, the system owner template gets exactly the codenames `docs/security/PERMISSION-MATRIX.md`
# section 4 marks `Y` for `OWN`: `view_structure` and `view_academic_summary`. The management codenames
# are marked `O`, which the matrix defines as "not in the template; commonly enabled by schools; safe to
# enable". Seeding them onto the owner template would grant authority the authoritative matrix says is
# not a default, so they are registered but not granted, and the school enables them through role
# administration. That is recorded, not silent: PROMPT 9 has no role-administration surface yet, so a
# school cannot yet self-serve the grant, and that gap is reported to the founder.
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
        ('academics.view_structure', 'academics', 'none', false, false,
         'Read the school''s class, arm, department, subject and progression structure'),
        ('academics.manage_session_and_term', 'academics', 'none', true, true,
         'Create or change academic sessions and the terms inside them'),
        ('academics.manage_class', 'academics', 'campus', false, true,
         'Create or change classes, their arms and their progression edges'),
        ('academics.manage_subject', 'academics', 'department', false, true,
         'Create or change subjects and the classes they are offered to'),
        ('academics.manage_department', 'academics', 'none', false, true,
         'Create or change academic departments'),
        ('academics.assign_teacher', 'academics', 'department', false, true,
         'Assign or revoke a teacher''s subject and class-supervision assignments'),
        ('academics.view_academic_summary', 'academics', 'none', false, false,
         'Read an aggregate academic summary that names no individual student''s marks'),
        ('academics.view_student_academics', 'academics', 'class', false, false,
         'Read one student''s academic placement');

    INSERT INTO role_permission (id, role_id, permission_id)
    SELECT gen_random_uuid(), 'b0b1a5e2-0000-4000-8000-000000000001', codename
    FROM permission
    WHERE codename IN ('academics.view_structure', 'academics.view_academic_summary');
"""

_UNSEED_SQL = """
    DELETE FROM role_permission
    WHERE role_id = 'b0b1a5e2-0000-4000-8000-000000000001'
      AND permission_id IN ('academics.view_structure', 'academics.view_academic_summary');

    DELETE FROM permission WHERE domain = 'academics';
"""


class Migration(migrations.Migration):  # type: ignore[misc]
    dependencies: ClassVar[list[tuple[str, str]]] = [
        ("academics", "0003_row_level_security"),
        ("organization", "0003_seed_owner_role_template"),
    ]

    operations: ClassVar[list[Any]] = [
        migrations.RunSQL(sql=_SEED_SQL, reverse_sql=_UNSEED_SQL),
    ]
