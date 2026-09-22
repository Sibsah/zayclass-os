# ADR-0024 role delegation ceiling: the delegable-set column and the role-administration codenames.
#
# ADR-0024 section 1 condition 2 separates *possession* from the authority to *delegate*. The registry
# carries that distinction as `PermissionSpec.is_delegable` (`platform_core/authorization/permissions.py`);
# this migration adds the matching column and marks the codenames the registry declares delegable, so a
# database reader sees the same set the service enforces. The default is False, so a codename is not
# delegable until it is named here - the column is not a blanket switch.
#
# It also seeds the two role-administration codenames an ordinary school owner needs to delegate at all:
# `authorization.view_roles` (the read of role bundles) and `authorization.assign_role` (the delegation
# authority, sensitive and step-up). Neither is delegable: role administration is governance authority,
# not a routine operational capability (ADR-0024 section 2). Both are granted to the owner template so
# the proprietor can run responsible delegation.
#
# The delegable set is the intersection of "held by the grantor" and "marked here"; a role or template
# name never bypasses it. Owner governance, `platform.*` authority, restricted safeguarding/health and
# the higher-risk finance capabilities are deliberately absent, so no bundle containing one is delegable.
#
# Literals rather than values assembled from Python, for the same reason as the sibling seeds: a migration
# records what was done, and an edit to `permissions.py` must not silently rewrite history.

from __future__ import annotations

from typing import Any, ClassVar

from django.db import migrations, models  # type: ignore[import-untyped]

_SEED_SQL = """
    INSERT INTO permission
        (codename, domain, scope_kind, is_sensitive, requires_step_up, description, is_delegable)
    VALUES
        ('authorization.view_roles', 'authorization', 'none', false, false,
         'Read the school''s role bundles and the permissions they carry', false),
        ('authorization.assign_role', 'authorization', 'none', true, true,
         'Assign a role bundle to a member, subject to the ADR-0024 delegation ceiling. '
         'Reason-mandatory.', false);

    INSERT INTO role_permission (id, role_id, permission_id)
    SELECT gen_random_uuid(), 'b0b1a5e2-0000-4000-8000-000000000001', codename
    FROM permission
    WHERE codename IN ('authorization.view_roles', 'authorization.assign_role');

    UPDATE permission SET is_delegable = true WHERE codename IN (
        'academics.view_structure',
        'organization.view_school_profile',
        'enrollment.view_student_list',
        'enrollment.view_student_profile',
        'enrollment.create_student',
        'enrollment.edit_student',
        'enrollment.view_guardian_profile',
        'enrollment.manage_guardian_profile',
        'staff.view_directory',
        'staff.manage_profile',
        'documents.view_person_document'
    );
"""

_UNSEED_SQL = """
    UPDATE permission SET is_delegable = false WHERE codename IN (
        'academics.view_structure',
        'organization.view_school_profile',
        'enrollment.view_student_list',
        'enrollment.view_student_profile',
        'enrollment.create_student',
        'enrollment.edit_student',
        'enrollment.view_guardian_profile',
        'enrollment.manage_guardian_profile',
        'staff.view_directory',
        'staff.manage_profile',
        'documents.view_person_document'
    );

    DELETE FROM role_permission
    WHERE role_id = 'b0b1a5e2-0000-4000-8000-000000000001'
      AND permission_id IN ('authorization.view_roles', 'authorization.assign_role');

    DELETE FROM permission
    WHERE codename IN ('authorization.view_roles', 'authorization.assign_role');
"""


class Migration(migrations.Migration):  # type: ignore[misc]
    dependencies: ClassVar[list[tuple[str, str]]] = [
        ("authorization", "0002_seed_platform_owner"),
        # The delegable codenames are seeded by their owning domains; depend on those seeds so the
        # UPDATE runs against existing rows rather than silently affecting none.
        ("enrollment", "0009_prompt10_people"),
        ("academics", "0004_seed_academics_permissions"),
        ("organization", "0003_seed_owner_role_template"),
    ]

    operations: ClassVar[list[Any]] = [
        migrations.AddField(
            model_name="permission",
            name="is_delegable",
            field=models.BooleanField(default=False),
        ),
        migrations.RunSQL(sql=_SEED_SQL, reverse_sql=_UNSEED_SQL),
    ]
