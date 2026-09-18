# PROMPT 10 People schema, row-level security, permissions and the owner grant.
#
# Schema: the Student, Guardian, GuardianRelationship and StaffProfile fields PROMPT 10's student,
# guardian and staff management needs, plus the ``person_document`` registry. No existing field is
# rewritten and no destructive placement shortcut is added; current placement stays derived from the
# session-aware ``enrollment`` rows.
#
# Row-level security: ``person_document`` is tenant-owned like the rest of the domain, so it gets the
# same forced policy on ``school_id`` (ADR-0003). The policy is written out rather than generated from
# live model code, so a later edit to ``models.py`` cannot change history.
#
# Permissions: the new Prompt 10 codenames are registered here and the seeded Owner template is
# granted them additively, the same shape as 0008 and for the same reason - Prompt 10 ships no
# role-administration surface, so without the grant the People controls would be unreachable by every
# real principal. The declaration and the owner grant are recorded in
# ``docs/security/PERMISSION-MATRIX.md`` section 5.1. No platform, ownership-transfer, restricted
# health/safeguarding or future Assessment/Results codename is touched.
#
# Literals rather than values assembled from live Python: a migration records what was done.

from __future__ import annotations

import uuid
from typing import Any, ClassVar

import django.db.models.deletion
from django.conf import settings  # type: ignore[import-untyped]
from django.db import migrations, models  # type: ignore[import-untyped]
from psycopg import sql as psycopg_sql

TENANT_EXPR = "NULLIF(current_setting('app.current_school_id', true), '')::uuid"

_RLS_TABLE = "person_document"

_SEED_PERMISSIONS_SQL = """
    INSERT INTO permission
        (codename, domain, scope_kind, is_sensitive, requires_step_up, description)
    VALUES
        ('enrollment.view_guardian_profile', 'enrollment', 'none', true, true,
         'Read a guardian profile including their contact data'),
        ('enrollment.manage_guardian_profile', 'enrollment', 'none', false, true,
         'Create or change a guardian profile and contact data'),
        ('enrollment.import_students', 'enrollment', 'none', true, true,
         'Import student and guardian records through a validated, previewed batch'),
        ('enrollment.export_students', 'enrollment', 'none', true, true,
         'Export People records after step-up and a typed reason'),
        ('staff.view_directory', 'staff', 'none', false, false,
         'Read the school''s staff directory of employment records'),
        ('staff.manage_profile', 'staff', 'none', false, true,
         'Create or change a staff employment record'),
        ('staff.view_sensitive_profile', 'staff', 'none', true, false,
         'Read the sensitive fields of a staff employment record'),
        ('documents.view_person_document', 'documents', 'none', false, false,
         'Read a person document''s metadata and a short-lived reference'),
        ('documents.manage_person_document', 'documents', 'none', true, true,
         'Attach or revoke a document held against a person');
"""

_UNSEED_PERMISSIONS_SQL = """
    DELETE FROM role_permission
    WHERE role_id = 'b0b1a5e2-0000-4000-8000-000000000001'
      AND permission_id IN (
          'enrollment.view_guardian_profile',
          'enrollment.manage_guardian_profile',
          'enrollment.import_students',
        'enrollment.export_students',
          'staff.view_directory',
          'staff.manage_profile',
          'staff.view_sensitive_profile',
          'documents.view_person_document',
          'documents.manage_person_document'
      );

    DELETE FROM permission WHERE codename IN (
        'enrollment.view_guardian_profile',
        'enrollment.manage_guardian_profile',
        'enrollment.import_students',
        'enrollment.export_students',
        'staff.view_directory',
        'staff.manage_profile',
        'staff.view_sensitive_profile',
        'documents.view_person_document',
        'documents.manage_person_document'
    );
"""

_GRANT_OWNER_SQL = """
    INSERT INTO role_permission (id, role_id, permission_id)
    SELECT gen_random_uuid(), 'b0b1a5e2-0000-4000-8000-000000000001', codename
    FROM permission
    WHERE codename IN (
        'enrollment.view_guardian_profile',
        'enrollment.manage_guardian_profile',
        'enrollment.import_students',
        'enrollment.export_students',
        'staff.view_directory',
        'staff.manage_profile',
        'staff.view_sensitive_profile',
        'documents.view_person_document',
        'documents.manage_person_document'
    );
"""

_REVOKE_OWNER_SQL = """
    DELETE FROM role_permission
    WHERE role_id = 'b0b1a5e2-0000-4000-8000-000000000001'
      AND permission_id IN (
          'enrollment.view_guardian_profile',
          'enrollment.manage_guardian_profile',
          'enrollment.import_students',
        'enrollment.export_students',
          'staff.view_directory',
          'staff.manage_profile',
          'staff.view_sensitive_profile',
          'documents.view_person_document',
          'documents.manage_person_document'
      );
"""


def _grant_app_role(apps: Any, schema_editor: Any) -> None:
    role = str(settings.DATABASE_ROLES["app"])
    with schema_editor.connection.cursor() as cursor:
        cursor.execute(
            psycopg_sql.SQL("GRANT SELECT, INSERT, UPDATE, DELETE ON ")
            + psycopg_sql.Identifier(_RLS_TABLE)
            + psycopg_sql.SQL(" TO ")
            + psycopg_sql.Identifier(role)
        )


def _revoke_app_role(apps: Any, schema_editor: Any) -> None:
    role = str(settings.DATABASE_ROLES["app"])
    with schema_editor.connection.cursor() as cursor:
        cursor.execute(
            psycopg_sql.SQL("REVOKE SELECT, INSERT, UPDATE, DELETE ON ")
            + psycopg_sql.Identifier(_RLS_TABLE)
            + psycopg_sql.SQL(" FROM ")
            + psycopg_sql.Identifier(role)
        )


def _rls_forwards() -> list[str]:
    return [
        f"ALTER TABLE {_RLS_TABLE} ENABLE ROW LEVEL SECURITY",
        f"ALTER TABLE {_RLS_TABLE} FORCE ROW LEVEL SECURITY",
        f"DROP POLICY IF EXISTS tenant_isolation ON {_RLS_TABLE}",
        (
            f"CREATE POLICY tenant_isolation ON {_RLS_TABLE} "
            f"USING (school_id = {TENANT_EXPR}) "
            f"WITH CHECK (school_id = {TENANT_EXPR})"
        ),
    ]


def _rls_backwards() -> list[str]:
    return [
        f"DROP POLICY IF EXISTS tenant_isolation ON {_RLS_TABLE}",
        f"ALTER TABLE {_RLS_TABLE} NO FORCE ROW LEVEL SECURITY",
        f"ALTER TABLE {_RLS_TABLE} DISABLE ROW LEVEL SECURITY",
    ]


class Migration(migrations.Migration):  # type: ignore[misc]
    dependencies: ClassVar[list[tuple[str, str]]] = [
        ("academics", "0007_staff_tenant_fkeys"),
        ("enrollment", "0008_owner_prompt9_enrollment_management"),
        ("identity", "0003_totp_replay_counter"),
        ("organization", "0003_seed_owner_role_template"),
        ("tenancy", "0004_school_institutional_profile"),
    ]

    operations: ClassVar[list[Any]] = [
        migrations.CreateModel(
            name="PersonDocument",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("title", models.CharField(max_length=255)),
                ("category", models.CharField(blank=True, default="", max_length=64)),
                ("object_key", models.CharField(max_length=512)),
                ("content_type", models.CharField(max_length=255)),
                ("size_bytes", models.PositiveBigIntegerField()),
                (
                    "classification",
                    models.CharField(
                        choices=[("SC-2", "Confidential")], default="SC-2", max_length=16
                    ),
                ),
                ("uploaded_by", models.UUIDField(blank=True, null=True)),
                ("uploaded_at", models.DateTimeField()),
                ("revoked_at", models.DateTimeField(blank=True, null=True)),
                ("revoked_reason", models.TextField(blank=True, default="")),
            ],
            options={"db_table": "person_document"},
        ),
        migrations.AddField(
            model_name="guardian",
            name="address",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.AddField(
            model_name="guardian",
            name="email",
            field=models.EmailField(blank=True, default="", max_length=254),
        ),
        migrations.AddField(
            model_name="guardian",
            name="phone",
            field=models.CharField(blank=True, default="", max_length=32),
        ),
        migrations.AddField(
            model_name="guardianrelationship",
            name="is_emergency_contact",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="staffprofile",
            name="category",
            field=models.CharField(
                choices=[("academic", "Academic"), ("non_academic", "Non Academic")],
                default="academic",
                max_length=32,
            ),
        ),
        migrations.AddField(
            model_name="staffprofile",
            name="employee_number",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="staffprofile",
            name="date_of_birth",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="staffprofile",
            name="personal_phone",
            field=models.CharField(blank=True, default="", max_length=32),
        ),
        migrations.AddField(
            model_name="staffprofile",
            name="job_title",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="student",
            name="admission_date",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="student",
            name="gender",
            field=models.CharField(blank=True, default="", max_length=32),
        ),
        migrations.AddField(
            model_name="student",
            name="middle_name",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddConstraint(
            model_name="guardian",
            constraint=models.UniqueConstraint(
                condition=models.Q(("user__isnull", False)),
                fields=("school", "user"),
                name="guardian_school_user_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="staffprofile",
            constraint=models.UniqueConstraint(
                condition=models.Q(("employee_number", ""), _negated=True),
                fields=("school", "employee_number"),
                name="staff_profile_school_employee_number_uniq",
            ),
        ),
        migrations.AddField(
            model_name="persondocument",
            name="guardian",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="documents",
                to="enrollment.guardian",
            ),
        ),
        migrations.AddField(
            model_name="persondocument",
            name="school",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT, to="tenancy.school"
            ),
        ),
        migrations.AddField(
            model_name="persondocument",
            name="staff_profile",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="documents",
                to="enrollment.staffprofile",
            ),
        ),
        migrations.AddField(
            model_name="persondocument",
            name="student",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="documents",
                to="enrollment.student",
            ),
        ),
        migrations.AddIndex(
            model_name="persondocument",
            index=models.Index(fields=["school", "id"], name="person_document_school_id_idx"),
        ),
        migrations.AddIndex(
            model_name="persondocument",
            index=models.Index(fields=["school", "student"], name="person_document_student_idx"),
        ),
        migrations.AddIndex(
            model_name="persondocument",
            index=models.Index(fields=["school", "guardian"], name="person_document_guardian_idx"),
        ),
        migrations.AddIndex(
            model_name="persondocument",
            index=models.Index(
                fields=["school", "staff_profile"], name="person_document_staff_idx"
            ),
        ),
        migrations.AddConstraint(
            model_name="persondocument",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(
                        ("guardian__isnull", True),
                        ("staff_profile__isnull", True),
                        ("student__isnull", False),
                    ),
                    models.Q(
                        ("guardian__isnull", False),
                        ("staff_profile__isnull", True),
                        ("student__isnull", True),
                    ),
                    models.Q(
                        ("guardian__isnull", True),
                        ("staff_profile__isnull", False),
                        ("student__isnull", True),
                    ),
                    _connector="OR",
                ),
                name="person_document_one_subject",
            ),
        ),
        migrations.RunPython(_grant_app_role, reverse_code=_revoke_app_role),
        migrations.RunSQL(sql=_rls_forwards(), reverse_sql=_rls_backwards()),
        migrations.RunSQL(sql=_SEED_PERMISSIONS_SQL, reverse_sql=_UNSEED_PERMISSIONS_SQL),
        migrations.RunSQL(sql=_GRANT_OWNER_SQL, reverse_sql=_REVOKE_OWNER_SQL),
    ]
