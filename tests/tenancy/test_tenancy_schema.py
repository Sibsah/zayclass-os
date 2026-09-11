"""Schema-level tenancy invariants, asserted against the migrated PostgreSQL database.

TEN-007: every tenant-owned table has an RLS policy; every table that carries `school_id` has a
non-null tenant key and a tenant-leading index; the membership-scoped tables carry a non-null
membership key and an index that leads with it.

`role` is the documented exception to the non-null rule: a NULL `school_id` is a system-supplied
tenant role template (`ADR-0016`), which every tenant may read but none may write. `role_assignment`
and `permission_grant` have no `school_id` at all; their tenant is the membership they reference.
"""

from __future__ import annotations

import psycopg
import pytest

from platform_core.tenancy.rls import TENANT_OWNED_TABLES

SCHOOL_KEYED = ("campus", "tenant_probe", "school_membership")
NULLABLE_SCHOOL_KEY = ("role",)
MEMBERSHIP_KEYED = ("role_assignment", "permission_grant")


def _scalar(cursor: psycopg.Cursor, sql: str, params: list[object]) -> object:
    cursor.execute(sql, params)
    row = cursor.fetchone()
    assert row is not None
    return row[0]


def _rls_flags(cursor: psycopg.Cursor, table: str) -> tuple[bool, bool]:
    cursor.execute(
        "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE oid = %s::regclass",
        [table],
    )
    row = cursor.fetchone()
    assert row is not None
    return bool(row[0]), bool(row[1])


def _policy_count(cursor: psycopg.Cursor, table: str) -> int:
    return int(
        _scalar(
            cursor,
            "SELECT count(*) FROM pg_policies WHERE schemaname = 'public' AND tablename = %s",
            [table],
        )
    )


def _has_leading_index(cursor: psycopg.Cursor, table: str, column: str) -> bool:
    return bool(
        _scalar(
            cursor,
            "SELECT count(*) FROM pg_index i "
            "JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = i.indkey[0] "
            "WHERE i.indrelid = %s::regclass AND i.indisvalid AND a.attname = %s",
            [table, column],
        )
    )


def _is_nullable(cursor: psycopg.Cursor, table: str, column: str) -> bool:
    cursor.execute(
        "SELECT is_nullable FROM information_schema.columns "
        "WHERE table_schema = 'public' AND table_name = %s AND column_name = %s",
        [table, column],
    )
    row = cursor.fetchone()
    assert row is not None, f"{table}.{column} does not exist"
    return row[0] == "YES"


@pytest.mark.parametrize("table", TENANT_OWNED_TABLES)
def test_every_tenant_owned_table_has_a_forced_policy(
    app_db: psycopg.Connection, table: str
) -> None:
    """TEN-007."""
    with app_db.cursor() as cursor:
        enabled, forced = _rls_flags(cursor, table)
        assert enabled is True
        assert forced is True
        assert _policy_count(cursor, table) >= 1


@pytest.mark.parametrize("table", SCHOOL_KEYED)
def test_school_keyed_tables_have_a_non_null_tenant_key(
    app_db: psycopg.Connection, table: str
) -> None:
    """TEN-007."""
    with app_db.cursor() as cursor:
        assert _is_nullable(cursor, table, "school_id") is False
        assert _has_leading_index(cursor, table, "school_id") is True


@pytest.mark.parametrize("table", NULLABLE_SCHOOL_KEY)
def test_role_template_key_is_nullable_but_indexed(app_db: psycopg.Connection, table: str) -> None:
    """TEN-007: nullable for templates, still tenant-leading."""
    with app_db.cursor() as cursor:
        assert _is_nullable(cursor, table, "school_id") is True
        assert _has_leading_index(cursor, table, "school_id") is True


@pytest.mark.parametrize("table", MEMBERSHIP_KEYED)
def test_membership_keyed_tables_lead_with_the_membership_key(
    app_db: psycopg.Connection, table: str
) -> None:
    """TEN-007."""
    with app_db.cursor() as cursor:
        assert _is_nullable(cursor, table, "membership_id") is False
        assert _has_leading_index(cursor, table, "membership_id") is True
