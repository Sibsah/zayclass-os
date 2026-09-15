# Seed the system-supplied owner role template (ADR-0013, ADR-0023 section 4).
#
# ADR-0023 establishes the first owner through the ordinary tenant path: an active `SCHOOL_MEMBERSHIP`
# and a `ROLE_ASSIGNMENT` whose authority is the registered permission codenames it carries. The owner
# bundle therefore has to exist as a system template (`school_id IS NULL`, `is_template = true`) before a
# school can be activated, and it carries exactly the organization codenames this slice implements --
# nothing restricted, nothing high-risk that has not been agreed.
#
# The name is presentation only: authorization resolves the template's `role_permission` rows, never the
# string `School owner` (ADR-0013).
#
# The statements are literals rather than values assembled from Python. A migration records what was
# done, so it is written as the record itself: no registry import, no interpolation, and no path by
# which an edit to the domain's `permissions.py` could silently change what this migration applied.
#
# Three operations, each in its own transaction (`atomic = False`). `role` is FORCE row-level-secured
# and the migration role is subject to the policy, so the NULL-school template insert must run with
# FORCE lifted. A bare INSERT leaves pending foreign-key trigger events, and PostgreSQL refuses an
# ALTER TABLE while they are pending, so the lift, the insert and the restore cannot share one
# transaction. This mirrors the `global_role_template` test fixture's step-per-commit sequence.

from __future__ import annotations

from typing import Any, ClassVar

from django.db import migrations  # type: ignore[import-untyped]

_ROLE_ID = "b0b1a5e2-0000-4000-8000-000000000001"

_SEED_SQL = """
    INSERT INTO permission
        (codename, domain, scope_kind, is_sensitive, requires_step_up, description)
    VALUES
        ('organization.view_school_profile', 'organization', 'none', false, false,
         'Read the school''s institutional identity, official contact data and branding as configured'),
        ('organization.configure_school', 'organization', 'none', true, true,
         'Create or change the school''s institutional identity and official contact data (canonical name, official email, official phone, official website, address)'),
        ('organization.manage_campus', 'organization', 'campus', true, true,
         'Create or mutate campuses'),
        ('organization.manage_branding', 'organization', 'none', true, true,
         'Create or change presentation branding (logo, motto, colours)'),
        ('organization.complete_onboarding', 'organization', 'none', true, true,
         'Complete onboarding and transition the school out of its onboarding state');

    INSERT INTO role (id, school_id, name, is_template)
    VALUES ('b0b1a5e2-0000-4000-8000-000000000001', NULL, 'School owner', true);

    INSERT INTO role_permission (id, role_id, permission_id)
    SELECT gen_random_uuid(), 'b0b1a5e2-0000-4000-8000-000000000001', codename
    FROM permission
    WHERE domain = 'organization';
"""

_UNSEED_SQL = """
    DELETE FROM role_permission WHERE role_id = 'b0b1a5e2-0000-4000-8000-000000000001';
    DELETE FROM role WHERE id = 'b0b1a5e2-0000-4000-8000-000000000001';
    DELETE FROM permission WHERE codename IN (
        'organization.view_school_profile',
        'organization.configure_school',
        'organization.manage_campus',
        'organization.manage_branding',
        'organization.complete_onboarding'
    );
"""


class Migration(migrations.Migration):  # type: ignore[misc]
    # Non-atomic: the FORCE toggle around the ROLE insert must commit before the ALTER can run.
    atomic = False

    dependencies: ClassVar[list[tuple[str, str]]] = [
        ("organization", "0002_row_level_security"),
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
