# Row-level security for the owner-bootstrap context tables (ADR-0025 section 5).
#
# The bootstrap is tenant-bound: `owner_bootstrap_session` and `owner_email_verification` are scoped to
# exactly one school, and the same two-layer isolation ADR-0003 requires of every tenant-owned table
# applies here. ENABLE and FORCE make the table owner subject to the policy; the tenant is read from the
# transaction-local GUC `app.current_school_id`, so with the setting unset `USING` matches nothing and
# `WITH CHECK` refuses every write (fail closed).
#
# SQL is written out rather than generated from live model code: a migration is a record of what was
# done, and importing today's model would let a later edit change history.

from __future__ import annotations

from typing import Any, ClassVar

from django.db import migrations  # type: ignore[import-untyped]

TENANT_EXPR = "NULLIF(current_setting('app.current_school_id', true), '')::uuid"

_TABLES = ("owner_bootstrap_session", "owner_email_verification")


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
        ("organization", "0006_owner_bootstrap_context"),
    ]

    operations: ClassVar[list[Any]] = [
        migrations.RunSQL(sql=_forwards(), reverse_sql=_backwards()),
    ]
