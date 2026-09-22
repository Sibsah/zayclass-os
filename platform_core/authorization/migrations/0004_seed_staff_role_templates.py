# Seed the ordinary staff responsibility role templates (PD-057, ADR-0024 section 5).
#
# A school delegates by choosing a role, never by naming permissions one at a time (ADR-0024 context).
# These are the system-supplied templates that make the delegation picker a list of school roles a
# non-technical proprietor recognises - Teacher, Administrator, Staff manager, Secretary, Bursar,
# Librarian - rather than a catalogue of codenames. They are global templates (`school_id IS NULL`,
# `is_template = true`), read by every tenant and mutated by none (tenancy/0003_role_template_write_boundary).
#
# Two of them are governance templates:
#
#   * Administrator and Staff manager carry `authorization.assign_role` (and `view_roles`), which is not
#     delegable. Under the ordinary three-condition ceiling nobody can confer them; only the Owner's
#     governance path (ADR-0024 section 5) can. This is what keeps an Administrator from creating another
#     Administrator or an Owner, while still letting the Owner appoint one.
#
# Every other template carries only permissions marked delegable in
# `authorization/0003_permission_is_delegable`, so an Administrator or Staff manager can confer them and
# they can never carry capability beyond the delegable set.
#
# The names are presentation only: authorization resolves each template's `role_permission` rows, never
# the name (ADR-0013). The statements are literals for the same reason as the sibling seeds.
#
# `role` is FORCE row-level-secured and the migration role is subject to the policy, so the NULL-school
# template inserts run with FORCE lifted, in a non-atomic migration, exactly as
# `organization/0003_seed_owner_role_template` does.

from __future__ import annotations

from typing import Any, ClassVar

from django.db import migrations  # type: ignore[import-untyped]

_SEED_SQL = """
    INSERT INTO role (id, school_id, name, is_template) VALUES
        ('b0b1a5e2-0000-4000-8000-000000000002', NULL, 'Administrator', true),
        ('b0b1a5e2-0000-4000-8000-000000000003', NULL, 'Staff manager', true),
        ('b0b1a5e2-0000-4000-8000-000000000004', NULL, 'Teacher', true),
        ('b0b1a5e2-0000-4000-8000-000000000006', NULL, 'Secretary', true),
        ('b0b1a5e2-0000-4000-8000-000000000007', NULL, 'Bursar', true),
        ('b0b1a5e2-0000-4000-8000-000000000008', NULL, 'Librarian', true);

    INSERT INTO role_permission (id, role_id, permission_id)
    SELECT gen_random_uuid(), 'b0b1a5e2-0000-4000-8000-000000000002', codename
    FROM permission WHERE codename IN (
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
        'documents.view_person_document',
        'authorization.view_roles',
        'authorization.assign_role'
    );

    INSERT INTO role_permission (id, role_id, permission_id)
    SELECT gen_random_uuid(), 'b0b1a5e2-0000-4000-8000-000000000003', codename
    FROM permission WHERE codename IN (
        'academics.view_structure',
        'enrollment.view_student_list',
        'enrollment.view_student_profile',
        'staff.view_directory',
        'staff.manage_profile',
        'documents.view_person_document',
        'authorization.view_roles',
        'authorization.assign_role'
    );

    INSERT INTO role_permission (id, role_id, permission_id)
    SELECT gen_random_uuid(), 'b0b1a5e2-0000-4000-8000-000000000004', codename
    FROM permission WHERE codename IN (
        'academics.view_structure',
        'enrollment.view_student_list',
        'enrollment.view_student_profile',
        'documents.view_person_document'
    );

    INSERT INTO role_permission (id, role_id, permission_id)
    SELECT gen_random_uuid(), 'b0b1a5e2-0000-4000-8000-000000000006', codename
    FROM permission WHERE codename IN (
        'enrollment.view_student_list',
        'enrollment.view_student_profile',
        'enrollment.create_student',
        'enrollment.edit_student',
        'enrollment.view_guardian_profile',
        'enrollment.manage_guardian_profile',
        'documents.view_person_document',
        'staff.view_directory'
    );

    INSERT INTO role_permission (id, role_id, permission_id)
    SELECT gen_random_uuid(), 'b0b1a5e2-0000-4000-8000-000000000007', codename
    FROM permission WHERE codename IN (
        'enrollment.view_student_list',
        'enrollment.view_student_profile'
    );

    INSERT INTO role_permission (id, role_id, permission_id)
    SELECT gen_random_uuid(), 'b0b1a5e2-0000-4000-8000-000000000008', codename
    FROM permission WHERE codename IN (
        'enrollment.view_student_list',
        'enrollment.view_student_profile',
        'documents.view_person_document'
    );
"""

_UNSEED_SQL = """
    DELETE FROM role_permission WHERE role_id IN (
        'b0b1a5e2-0000-4000-8000-000000000002',
        'b0b1a5e2-0000-4000-8000-000000000003',
        'b0b1a5e2-0000-4000-8000-000000000004',
        'b0b1a5e2-0000-4000-8000-000000000006',
        'b0b1a5e2-0000-4000-8000-000000000007',
        'b0b1a5e2-0000-4000-8000-000000000008'
    );
    DELETE FROM role WHERE id IN (
        'b0b1a5e2-0000-4000-8000-000000000002',
        'b0b1a5e2-0000-4000-8000-000000000003',
        'b0b1a5e2-0000-4000-8000-000000000004',
        'b0b1a5e2-0000-4000-8000-000000000006',
        'b0b1a5e2-0000-4000-8000-000000000007',
        'b0b1a5e2-0000-4000-8000-000000000008'
    );
"""


class Migration(migrations.Migration):  # type: ignore[misc]
    # Non-atomic: the FORCE toggle around the ROLE inserts must commit before the ALTER can run.
    atomic = False

    dependencies: ClassVar[list[tuple[str, str]]] = [
        ("authorization", "0003_permission_is_delegable"),
        ("tenancy", "0003_role_template_write_boundary"),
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
