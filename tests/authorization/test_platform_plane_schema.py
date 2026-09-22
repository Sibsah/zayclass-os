"""The platform/tenant plane separation, asserted against the migrated database.

PRM-070: no column on `app_user` carries platform status, and no foreign key relates `app_user`
and `platform_principal` in either direction.
PRM-071: the permission namespaces are disjoint by database constraint, and inserting a violation
is refused by the database rather than by application code.
PRM-072: `platform_session` carries no tenant column.
PRM-073: platform authority is not expressible as a tenant role: `platform_role` and `role` are
separate tables, and `platform_role_assignment` cannot reach `school_membership`.
"""

from __future__ import annotations

from uuid import uuid4

import psycopg
import pytest


def _columns(cursor: psycopg.Cursor, table: str) -> set[str]:
    cursor.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = 'public' AND table_name = %s",
        [table],
    )
    return {row[0] for row in cursor.fetchall()}


def _foreign_keys(cursor: psycopg.Cursor) -> list[tuple[str, str]]:
    cursor.execute(
        "SELECT c.conrelid::regclass::text, c.confrelid::regclass::text "
        "FROM pg_constraint c WHERE c.contype = 'f'"
    )
    return [(row[0], row[1]) for row in cursor.fetchall()]


def _expect_check_refusal(cursor: psycopg.Cursor, sql: str, params: list[object]) -> None:
    cursor.execute("SAVEPOINT check_probe")
    try:
        cursor.execute(sql, params)
    except psycopg.errors.CheckViolation:
        cursor.execute("ROLLBACK TO SAVEPOINT check_probe")
    else:
        cursor.execute("ROLLBACK TO SAVEPOINT check_probe")
        pytest.fail("the database admitted a row the check constraint is meant to refuse")


def test_app_user_carries_no_platform_status_column(app_db: psycopg.Connection) -> None:
    """PRM-070."""
    with app_db.cursor() as cursor:
        columns = _columns(cursor, "app_user")
        assert "is_platform_principal" not in columns
        assert not any("platform" in column for column in columns)


def test_no_foreign_key_relates_app_user_and_platform_principal(
    app_db: psycopg.Connection,
) -> None:
    """PRM-070."""
    platform = "platform_principal"
    tenant = "app_user"
    with app_db.cursor() as cursor:
        for child, parent in _foreign_keys(cursor):
            endpoints = {child.split(".")[-1], parent.split(".")[-1]}
            assert endpoints != {platform, tenant}, f"{child} -> {parent} links the identity planes"


def test_permission_codenames_cannot_enter_the_platform_namespace(
    app_db: psycopg.Connection,
) -> None:
    """PRM-071."""
    with app_db.cursor() as cursor:
        _expect_check_refusal(
            cursor,
            "INSERT INTO permission "
            "(codename, domain, scope_kind, is_sensitive, requires_step_up, description, is_delegable) "
            "VALUES (%s, 'x', 'none', false, false, '', false)",
            [f"platform.forged-{uuid4()}"],
        )
        cursor.execute(
            "INSERT INTO permission "
            "(codename, domain, scope_kind, is_sensitive, requires_step_up, description, is_delegable) "
            "VALUES (%s, 'x', 'none', false, false, '', false)",
            [f"tenant.ok-{uuid4()}"],
        )


def test_platform_permission_codenames_must_stay_in_the_platform_namespace(
    app_db: psycopg.Connection,
) -> None:
    """PRM-071."""
    with app_db.cursor() as cursor:
        _expect_check_refusal(
            cursor,
            "INSERT INTO platform_permission (codename, domain, is_sensitive) VALUES (%s, 'x', false)",
            [f"tenant.forged-{uuid4()}"],
        )
        cursor.execute(
            "INSERT INTO platform_permission (codename, domain, is_sensitive) VALUES (%s, 'x', false)",
            [f"platform.ok-{uuid4()}"],
        )


def test_platform_session_has_no_tenant_column(app_db: psycopg.Connection) -> None:
    """PRM-072."""
    with app_db.cursor() as cursor:
        columns = _columns(cursor, "platform_session")
        assert not any("school" in column or "tenant" in column for column in columns)


def test_platform_role_assignment_cannot_reach_school_membership(
    app_db: psycopg.Connection,
) -> None:
    """PRM-073."""
    with app_db.cursor() as cursor:
        columns = _columns(cursor, "platform_role_assignment")
        assert "platform_principal_id" in columns
        assert "platform_role_id" in columns
        assert "membership_id" not in columns
        assert "school_id" not in columns
        links = [
            parent.split(".")[-1]
            for child, parent in _foreign_keys(cursor)
            if child.split(".")[-1] == "platform_role_assignment"
        ]
        assert links, "platform_role_assignment has no foreign keys"
        assert set(links) <= {"platform_principal", "platform_role"}


def test_role_carries_no_platform_authority_marker(app_db: psycopg.Connection) -> None:
    """PRM-073."""
    with app_db.cursor() as cursor:
        assert "platform" not in _columns(cursor, "role")
        cursor.execute("SELECT to_regclass('public.role'), to_regclass('public.platform_role')")
        role_table, platform_role_table = cursor.fetchone()
        assert role_table is not None
        assert platform_role_table is not None
