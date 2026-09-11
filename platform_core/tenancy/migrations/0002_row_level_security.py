# Row-level security for the tenant-owned tables created by the Prompt-4 schema.
#
# ADR-0003 makes RLS the second, independent isolation mechanism: application scoping is the first.
# A tenant-owned table is one whose rows are owned by a School. `school` is deliberately not policed
# here: it is the lookup table host resolution reads *before* a tenant context exists, so a policy
# that needs the session GUC would make tenant resolution impossible. `organization` is control-plane
# structure, not tenant data.
#
# Every policy:
#   * is both ENABLED and FORCED, so the table owner (the migration role) is subject to it too and a
#     future ownership change cannot silently remove the boundary;
#   * reads the tenant from the transaction-local GUC `app.current_school_id`, which
#     `platform_core.tenancy.context.rls_bind_sql` sets. With the GUC unset the expression is NULL,
#     so `USING` matches nothing and `WITH CHECK` refuses every write: the missing-context case fails
#     closed rather than defaulting to all rows.
#
# `role.school_id` is nullable by design: a NULL school marks a system-supplied *tenant* role
# template (ADR-0016), which every tenant may read but none may write. `role_assignment` and
# `permission_grant` have no `school_id` of their own; their tenant is the school of the membership
# they reference, so their policy is a membership subquery.
#
# The SQL is written out rather than generated from live code on purpose: a migration is a record of
# what was done at a point in time, and importing today's registry into it would let a later edit
# change history.

from __future__ import annotations

from typing import Any, ClassVar

from django.db import migrations  # type: ignore[import-untyped]

TENANT_EXPR = "NULLIF(current_setting('app.current_school_id', true), '')::uuid"

_SCHOOL_SCOPED = ("campus", "tenant_probe", "school_membership")
_MEMBERSHIP_SCOPED = ("role_assignment", "permission_grant")


def _enable_and_force(table: str) -> list[str]:
    return [
        f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY",
        f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY",
    ]


def _school_policy(table: str) -> list[str]:
    return [
        f"DROP POLICY IF EXISTS tenant_isolation ON {table}",
        (
            f"CREATE POLICY tenant_isolation ON {table} "
            f"USING (school_id = {TENANT_EXPR}) "
            f"WITH CHECK (school_id = {TENANT_EXPR})"
        ),
    ]


def _membership_policy(table: str) -> list[str]:
    exists = (
        "EXISTS (SELECT 1 FROM school_membership m "  # noqa: S608 - fixed table, not input
        f"WHERE m.id = {table}.membership_id AND m.school_id = {TENANT_EXPR})"
    )
    return [
        f"DROP POLICY IF EXISTS tenant_isolation ON {table}",
        (f"CREATE POLICY tenant_isolation ON {table} " f"USING ({exists}) WITH CHECK ({exists})"),
    ]


def _forwards() -> list[str]:
    statements: list[str] = []
    for table in _SCHOOL_SCOPED:
        statements += _enable_and_force(table)
        statements += _school_policy(table)
    # `role` reads template rows (school_id IS NULL) but writes only own-school rows.
    statements += _enable_and_force("role")
    statements += [
        "DROP POLICY IF EXISTS tenant_isolation ON role",
        (
            "CREATE POLICY tenant_isolation ON role "
            f"USING (school_id IS NULL OR school_id = {TENANT_EXPR}) "
            f"WITH CHECK (school_id = {TENANT_EXPR})"
        ),
    ]
    for table in _MEMBERSHIP_SCOPED:
        statements += _enable_and_force(table)
        statements += _membership_policy(table)
    return statements


def _backwards() -> list[str]:
    statements: list[str] = []
    for table in (*_SCHOOL_SCOPED, "role", *_MEMBERSHIP_SCOPED):
        statements += [
            f"DROP POLICY IF EXISTS tenant_isolation ON {table}",
            f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY",
            f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY",
        ]
    return statements


class Migration(migrations.Migration):  # type: ignore[misc]
    dependencies: ClassVar[list[tuple[str, str]]] = [
        ("tenancy", "0001_initial"),
        ("identity", "0001_initial"),
        ("authorization", "0001_initial"),
    ]

    operations: ClassVar[list[Any]] = [
        migrations.RunSQL(sql=_forwards(), reverse_sql=_backwards()),
    ]
