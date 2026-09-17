# Row-level security for the academics domain's tenant-owned tables.
#
# ADR-0003 makes row-level security the independent second isolation layer. Every academics table carries
# `school_id` (ERD.md section 15), including `term` and `class_arm`, whose tenant key is denormalized
# rather than reached through their parent, so a policy on `school_id` is a complete boundary for each.
# This mirrors `domains/organization/migrations/0002_row_level_security.py` and
# `platform_core/tenancy/migrations/0002_row_level_security.py` exactly:
#
#   * ENABLE and FORCE, so the table owner is subject to the policy too and a later ownership change
#     cannot silently remove the boundary;
#   * the tenant is read from the transaction-local GUC `app.current_school_id`; with the GUC unset the
#     expression is NULL, so `USING` matches nothing and `WITH CHECK` refuses every write, and the
#     missing-context case fails closed.
#
# The SQL is written out rather than generated from live model code on purpose: a migration is a record
# of what was done, and importing today's model into it would let a later edit change history.

from __future__ import annotations

from typing import Any, ClassVar

from django.db import migrations  # type: ignore[import-untyped]

TENANT_EXPR = "NULLIF(current_setting('app.current_school_id', true), '')::uuid"

_TABLES = (
    "department",
    "academic_session",
    "term",
    "school_class",
    "class_arm",
    "class_progression",
    "subject",
    "subject_class_assignment",
    "teacher_assignment",
    "class_teacher_assignment",
)


def _forwards() -> list[str]:
    statements: list[str] = []
    for table in _TABLES:
        statements += [
            f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY",
            f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY",
            f"DROP POLICY IF EXISTS tenant_isolation ON {table}",
            (
                f"CREATE POLICY tenant_isolation ON {table} "
                f"USING (school_id = {TENANT_EXPR}) "
                f"WITH CHECK (school_id = {TENANT_EXPR})"
            ),
        ]
    return statements


def _backwards() -> list[str]:
    statements: list[str] = []
    for table in _TABLES:
        statements += [
            f"DROP POLICY IF EXISTS tenant_isolation ON {table}",
            f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY",
            f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY",
        ]
    return statements


class Migration(migrations.Migration):  # type: ignore[misc]
    dependencies: ClassVar[list[tuple[str, str]]] = [
        ("academics", "0002_initial"),
    ]

    operations: ClassVar[list[Any]] = [
        migrations.RunSQL(sql=_forwards(), reverse_sql=_backwards()),
    ]
