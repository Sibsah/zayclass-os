from __future__ import annotations

from uuid import UUID

from django.db import connection  # type: ignore[import-untyped]

from platform_core.tenancy.context import RLS_SESSION_SETTING, rls_bind_sql, rls_clear_sql

TENANT_OWNED_TABLES = (
    "campus",
    "tenant_probe",
    "school_membership",
    "role",
    "role_assignment",
    "permission_grant",
)


def apply_rls(school_id: UUID) -> None:
    with connection.cursor() as cursor:
        cursor.execute(rls_bind_sql(school_id))


def clear_rls() -> None:
    with connection.cursor() as cursor:
        cursor.execute(rls_clear_sql())


def current_rls_school() -> str | None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_setting(%s, true)", [RLS_SESSION_SETTING])
        row = cursor.fetchone()
    if not row:
        return None
    value = row[0]
    return None if value in (None, "") else str(value)


def tenant_isolation_sql(table: str) -> str:
    return (
        f"CREATE POLICY tenant_isolation ON {table} "
        f"USING ({'school_id'} = NULLIF(current_setting('{RLS_SESSION_SETTING}', true), '')::uuid) "
        f"WITH CHECK ({'school_id'} = NULLIF(current_setting('{RLS_SESSION_SETTING}', true), '')::uuid)"
    )
