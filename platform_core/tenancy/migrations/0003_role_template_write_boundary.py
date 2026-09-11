# Tighten the `role` row-level-security policy: a tenant may READ a system-supplied tenant role
# template (`school_id IS NULL`, ADR-0016) but may not mutate one.
#
# The Prompt-4 policy expressed both halves as one `FOR ALL` policy:
#
#     USING (school_id IS NULL OR school_id = <tenant>)
#     WITH CHECK (school_id = <tenant>)
#
# `USING` decides which rows a command may target, and it applies to `UPDATE`, `DELETE` and `SELECT`
# alike. The NULL branch therefore let a tenant-bound session target a system template for update or
# deletion; `WITH CHECK` constrains only the new row, so a template could be deleted, or rewritten to
# carry the tenant's own school, from inside one tenant. The `WITH CHECK` half did correctly refuse
# INSERT of a new template, which is why the Prompt-4 isolation tests passed: none of them exercised
# an update or delete against an existing template.
#
# There is no runtime writer for `role` in this tree - the only mutations are in tests and migrations -
# so the hole was latent rather than reachable. ADR-0003 makes RLS the independent second isolation
# layer, and a latent hole in a security control is still a hole, so the policy is split by command:
#
#   * `role_template_read` is SELECT-only, keeping the NULL branch available to reads;
#   * `role_write` is FOR ALL, and its USING requires `school_id = <tenant>`, so INSERT, UPDATE and
#     DELETE can touch only a row the tenant owns; WITH CHECK refuses a NULL or foreign school on
#     write.
#
# PostgreSQL ORs permissive policies for the same command, so SELECT sees both and templates remain
# readable. The reverse restores the single Prompt-4 policy.

from __future__ import annotations

from typing import Any, ClassVar

from django.db import migrations  # type: ignore[import-untyped]

TENANT_EXPR = "NULLIF(current_setting('app.current_school_id', true), '')::uuid"


def _forwards() -> list[str]:
    return [
        "DROP POLICY IF EXISTS tenant_isolation ON role",
        "DROP POLICY IF EXISTS role_template_read ON role",
        "DROP POLICY IF EXISTS role_write ON role",
        (
            "CREATE POLICY role_template_read ON role FOR SELECT "
            f"USING (school_id IS NULL OR school_id = {TENANT_EXPR})"
        ),
        (
            "CREATE POLICY role_write ON role FOR ALL "
            f"USING (school_id = {TENANT_EXPR}) "
            f"WITH CHECK (school_id = {TENANT_EXPR})"
        ),
    ]


def _backwards() -> list[str]:
    return [
        "DROP POLICY IF EXISTS role_template_read ON role",
        "DROP POLICY IF EXISTS role_write ON role",
        "DROP POLICY IF EXISTS tenant_isolation ON role",
        (
            "CREATE POLICY tenant_isolation ON role "
            f"USING (school_id IS NULL OR school_id = {TENANT_EXPR}) "
            f"WITH CHECK (school_id = {TENANT_EXPR})"
        ),
    ]


class Migration(migrations.Migration):  # type: ignore[misc]
    dependencies: ClassVar[list[tuple[str, str]]] = [
        ("tenancy", "0002_row_level_security"),
    ]

    operations: ClassVar[list[Any]] = [
        migrations.RunSQL(sql=_forwards(), reverse_sql=_backwards()),
    ]
