"""Real-PostgreSQL tenant isolation through row-level security.

This suite opens connections to the provisioned PostgreSQL instance as the runtime application
role, so every assertion below runs against the policies the migrations created, not a mock and not
SQLite. It is the dynamic half of the tenant boundary; the static half is `ARC-011` to `ARC-018` in
`tools/ci/`.

TEN-002: creating or mutating a row carrying another school's `school_id` fails.
TEN-004: with application scoping deliberately disabled, RLS alone returns no cross-tenant rows.
TEN-005: with RLS disabled in the harness, application scoping alone blocks cross-tenant rows.
TEN-006: the application role cannot disable RLS, and `rolbypassrls` is false for it.
TEN-008: an insert with no tenant is refused by constraint or RLS, not merely by the ORM; a context
naming a school that does not exist likewise grants nothing.
TEN-012: a second request on a reused connection cannot see the previous tenant's rows.
TEN-025: RLS still applies to raw SQL executed on the application role.
TEN-031: an owner holding roles in two schools cannot read across them.
PRM-011: a tenant can read a system role template but cannot create, retag or delete one.
SEC-001: School A cannot access School B.
PRM-072: the tenant-context resolver refuses on the platform plane instead of defaulting.
"""

from __future__ import annotations

from uuid import UUID, uuid4

import psycopg
import pytest

from platform_core.common.errors import UnboundTenantError
from platform_core.tenancy.context import TenantContext, bound_tenant, require_tenant
from platform_core.tenancy.models import TenantProbe
from tests.conftest import TwoSchools, clear_tenant, set_tenant


def _labels(cursor: psycopg.Cursor, seed: TwoSchools) -> list[str]:
    cursor.execute(
        "SELECT label FROM tenant_probe WHERE label = ANY(%s) ORDER BY label",
        [[seed.label_a, seed.label_b]],
    )
    return [row[0] for row in cursor.fetchall()]


def _expect_rls_refusal(cursor: psycopg.Cursor, sql: str, params: list[object]) -> None:
    """Run a write that RLS must refuse, recovering the transaction to its savepoint."""
    cursor.execute("SAVEPOINT rls_probe")
    try:
        cursor.execute(sql, params)
    except psycopg.Error as exc:
        assert "row-level security" in str(exc), str(exc)
        cursor.execute("ROLLBACK TO SAVEPOINT rls_probe")
    else:
        cursor.execute("ROLLBACK TO SAVEPOINT rls_probe")
        pytest.fail("the write was admitted; the policy did not refuse a cross-tenant row")


def _probe_id(cursor: psycopg.Cursor, label: str) -> UUID:
    cursor.execute("SELECT id FROM tenant_probe WHERE label = %s", [label])
    row = cursor.fetchone()
    assert row is not None
    return row[0]


def test_school_a_cannot_access_school_b(
    app_db: psycopg.Connection, two_schools: TwoSchools
) -> None:
    """SEC-001."""
    with app_db.cursor() as cursor:
        set_tenant(cursor, two_schools.school_a)
        assert _labels(cursor, two_schools) == [two_schools.label_a]
        cursor.execute("SELECT label FROM tenant_probe WHERE id = %s", [two_schools.probe_b])
        assert cursor.fetchall() == []


def test_rls_alone_hides_the_other_school_without_an_application_filter(
    app_db: psycopg.Connection, two_schools: TwoSchools
) -> None:
    """TEN-004: the read below carries no tenant predicate; only the policy scopes it."""
    with app_db.cursor() as cursor:
        set_tenant(cursor, two_schools.school_a)
        assert _labels(cursor, two_schools) == [two_schools.label_a]


def test_rls_applies_to_raw_sql_and_aggregates(
    app_db: psycopg.Connection, two_schools: TwoSchools
) -> None:
    """TEN-025."""
    with app_db.cursor() as cursor:
        set_tenant(cursor, two_schools.school_a)
        cursor.execute(
            "SELECT count(*) FROM tenant_probe WHERE label = ANY(%s)",
            [[two_schools.label_a, two_schools.label_b]],
        )
        assert cursor.fetchone()[0] == 1


def test_inserting_a_probe_owned_by_another_school_is_refused(
    app_db: psycopg.Connection, two_schools: TwoSchools
) -> None:
    """TEN-002."""
    with app_db.cursor() as cursor:
        set_tenant(cursor, two_schools.school_a)
        _expect_rls_refusal(
            cursor,
            "INSERT INTO tenant_probe (id, school_id, label) VALUES (%s, %s, %s)",
            [uuid4(), two_schools.school_b, f"forged-{uuid4()}"],
        )


def test_retagging_a_school_a_row_to_school_b_is_refused(
    app_db: psycopg.Connection, two_schools: TwoSchools
) -> None:
    """TEN-002."""
    with app_db.cursor() as cursor:
        set_tenant(cursor, two_schools.school_a)
        probe = _probe_id(cursor, two_schools.label_a)
        _expect_rls_refusal(
            cursor,
            "UPDATE tenant_probe SET school_id = %s WHERE id = %s",
            [two_schools.school_b, probe],
        )


def test_deleting_another_schools_row_removes_nothing(
    app_db: psycopg.Connection, two_schools: TwoSchools
) -> None:
    """TEN-002."""
    with app_db.cursor() as cursor:
        set_tenant(cursor, two_schools.school_a)
        cursor.execute("DELETE FROM tenant_probe WHERE id = %s", [two_schools.probe_b])
        assert cursor.rowcount == 0


def test_insert_with_no_tenant_context_is_refused(
    app_db: psycopg.Connection, two_schools: TwoSchools
) -> None:
    """TEN-008."""
    with app_db.cursor() as cursor:
        clear_tenant(cursor)
        _expect_rls_refusal(
            cursor,
            "INSERT INTO tenant_probe (id, school_id, label) VALUES (%s, %s, %s)",
            [uuid4(), two_schools.school_a, f"unbound-{uuid4()}"],
        )


def test_an_unknown_tenant_context_fails_closed(
    app_db: psycopg.Connection, two_schools: TwoSchools
) -> None:
    """TEN-008: a context naming a school that does not exist grants nothing.

    An unset GUC is the missing case; a set-but-unmatched value is the invalid one. The expression
    compares `school_id` to a UUID no row carries, so a read matches nothing and a write is refused
    rather than falling back to the whole table.
    """
    with app_db.cursor() as cursor:
        set_tenant(cursor, uuid4())
        assert _labels(cursor, two_schools) == []
        _expect_rls_refusal(
            cursor,
            "INSERT INTO tenant_probe (id, school_id, label) VALUES (%s, %s, %s)",
            [uuid4(), two_schools.school_a, f"unknown-{uuid4()}"],
        )


def test_the_application_role_cannot_disable_row_level_security(
    app_db: psycopg.Connection,
) -> None:
    """TEN-006."""
    with app_db.cursor() as cursor:
        cursor.execute("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
        superuser, bypassrls = cursor.fetchone()
        assert superuser is False
        assert bypassrls is False
        cursor.execute("SAVEPOINT owner_check")
        try:
            cursor.execute("ALTER TABLE tenant_probe DISABLE ROW LEVEL SECURITY")
        except psycopg.Error as exc:
            assert "owner" in str(exc).lower(), str(exc)
            cursor.execute("ROLLBACK TO SAVEPOINT owner_check")
        else:
            cursor.execute("ROLLBACK TO SAVEPOINT owner_check")
            pytest.fail("the application role disabled row-level security")


def test_the_application_role_cannot_turn_row_security_off(app_db: psycopg.Connection) -> None:
    """TEN-006: turning enforcement off is refused rather than answered with every row."""
    with app_db.cursor() as cursor:
        cursor.execute("SAVEPOINT row_security_off")
        cursor.execute("SET LOCAL row_security = off")
        try:
            cursor.execute("SELECT count(*) FROM tenant_probe")
        except psycopg.Error as exc:
            assert "row-level security" in str(exc), str(exc)
            cursor.execute("ROLLBACK TO SAVEPOINT row_security_off")
        else:
            cursor.execute("ROLLBACK TO SAVEPOINT row_security_off")
            pytest.fail("row_security = off returned rows instead of refusing")


def test_application_scoping_alone_blocks_the_other_school(
    owner_db: psycopg.Connection, committed_two_schools: TwoSchools
) -> None:
    """TEN-005.

    RLS is disabled on the connection for the duration of this transaction, so the only thing that
    can keep School B's row hidden is the application scoping predicate the manager emits.
    """
    seed = committed_two_schools
    with owner_db.transaction(force_rollback=True), owner_db.cursor() as cursor:
        cursor.execute("ALTER TABLE tenant_probe DISABLE ROW LEVEL SECURITY")
        cursor.execute(
            "SELECT count(*) FROM tenant_probe WHERE label = ANY(%s)",
            [[seed.label_a, seed.label_b]],
        )
        assert cursor.fetchone()[0] == 2, "RLS was not actually disabled for this connection"
        with bound_tenant(TenantContext(school_id=seed.school_a)):
            sql, params = TenantProbe.objects.values_list(
                "label", flat=True
            ).query.sql_with_params()
        cursor.execute(sql, params)
        labels = {row[0] for row in cursor.fetchall()}
        assert seed.label_a in labels
        assert seed.label_b not in labels


def test_a_reused_connection_does_not_carry_a_tenant_between_requests(
    pg_connect, committed_two_schools: TwoSchools
) -> None:
    """TEN-012."""
    seed = committed_two_schools
    connection = pg_connect()
    try:
        with connection.cursor() as cursor:
            set_tenant(cursor, seed.school_a)
            assert _labels(cursor, seed) == [seed.label_a]
        connection.commit()
        with connection.cursor() as cursor:
            assert _labels(cursor, seed) == [], "the previous tenant leaked into the next request"
        connection.commit()
        with connection.cursor() as cursor:
            set_tenant(cursor, seed.school_b)
            assert _labels(cursor, seed) == [seed.label_b]
        connection.commit()
    finally:
        connection.close()


def test_an_owner_with_memberships_in_two_schools_cannot_read_across_them(
    app_db: psycopg.Connection, two_schools: TwoSchools
) -> None:
    """TEN-031."""
    seed = two_schools
    user_id, membership_a, membership_b = uuid4(), uuid4(), uuid4()
    role_a, role_b = uuid4(), uuid4()
    with app_db.cursor() as cursor:
        cursor.execute(
            "INSERT INTO app_user (id, email, password_hash, status) VALUES (%s, %s, 'x', 'active')",
            [user_id, f"{user_id}@example.test"],
        )
        set_tenant(cursor, seed.school_a)
        cursor.execute(
            "INSERT INTO school_membership (id, user_id, school_id, person_type, status) "
            "VALUES (%s, %s, %s, 'staff', 'active')",
            [membership_a, user_id, seed.school_a],
        )
        cursor.execute(
            "INSERT INTO role (id, school_id, name, is_template) VALUES (%s, %s, 'Owner', false)",
            [role_a, seed.school_a],
        )
        cursor.execute(
            "INSERT INTO role_assignment (id, membership_id, role_id) VALUES (%s, %s, %s)",
            [uuid4(), membership_a, role_a],
        )
        set_tenant(cursor, seed.school_b)
        cursor.execute(
            "INSERT INTO school_membership (id, user_id, school_id, person_type, status) "
            "VALUES (%s, %s, %s, 'staff', 'active')",
            [membership_b, user_id, seed.school_b],
        )
        cursor.execute(
            "INSERT INTO role (id, school_id, name, is_template) VALUES (%s, %s, 'Owner', false)",
            [role_b, seed.school_b],
        )
        cursor.execute(
            "INSERT INTO role_assignment (id, membership_id, role_id) VALUES (%s, %s, %s)",
            [uuid4(), membership_b, role_b],
        )

        set_tenant(cursor, seed.school_a)
        cursor.execute("SELECT count(*) FROM school_membership WHERE user_id = %s", [user_id])
        assert cursor.fetchone()[0] == 1
        cursor.execute(
            "SELECT count(*) FROM role_assignment ra "
            "JOIN school_membership m ON m.id = ra.membership_id WHERE m.user_id = %s",
            [user_id],
        )
        assert cursor.fetchone()[0] == 1
        cursor.execute("SELECT id FROM role WHERE id = ANY(%s)", [[role_a, role_b]])
        assert {row[0] for row in cursor.fetchall()} == {role_a}


def test_a_tenant_can_read_a_system_role_template(
    app_db: psycopg.Connection, global_role_template: UUID
) -> None:
    """ADR-0016: a NULL-school role template is readable by every tenant."""
    with app_db.cursor() as cursor:
        set_tenant(cursor, uuid4())
        cursor.execute("SELECT id FROM role WHERE id = %s", [global_role_template])
        assert cursor.fetchone() is not None


def test_a_tenant_cannot_delete_a_system_role_template(
    app_db: psycopg.Connection, global_role_template: UUID
) -> None:
    """PRM-011: a tenant may read a system role template but never delete it."""
    with app_db.cursor() as cursor:
        set_tenant(cursor, uuid4())
        cursor.execute("DELETE FROM role WHERE id = %s", [global_role_template])
        assert cursor.rowcount == 0
        cursor.execute("SELECT count(*) FROM role WHERE id = %s", [global_role_template])
        assert cursor.fetchone()[0] == 1


def test_a_tenant_cannot_retag_a_system_role_template(
    app_db: psycopg.Connection, two_schools: TwoSchools, global_role_template: UUID
) -> None:
    """PRM-011: a tenant cannot capture a system template by rewriting its school."""
    tenant = two_schools.school_a
    with app_db.cursor() as cursor:
        set_tenant(cursor, tenant)
        cursor.execute(
            "UPDATE role SET school_id = %s WHERE id = %s", [tenant, global_role_template]
        )
        assert cursor.rowcount == 0
        cursor.execute(
            "SELECT count(*) FROM role WHERE school_id IS NULL AND id = %s", [global_role_template]
        )
        assert cursor.fetchone()[0] == 1


def test_a_tenant_cannot_insert_a_system_role_template(app_db: psycopg.Connection) -> None:
    """PRM-011: WITH CHECK refuses a new NULL-school template from a tenant."""
    with app_db.cursor() as cursor:
        set_tenant(cursor, uuid4())
        _expect_rls_refusal(
            cursor,
            "INSERT INTO role (id, school_id, name, is_template) VALUES (%s, NULL, 'forged', true)",
            [uuid4()],
        )


def test_a_tenant_can_create_and_delete_its_own_role(
    app_db: psycopg.Connection, two_schools: TwoSchools
) -> None:
    """PRM-011: the write path for a tenant's own role is unchanged."""
    role_id = uuid4()
    with app_db.cursor() as cursor:
        set_tenant(cursor, two_schools.school_a)
        cursor.execute(
            "INSERT INTO role (id, school_id, name, is_template) VALUES (%s, %s, 'Owner', false)",
            [role_id, two_schools.school_a],
        )
        cursor.execute("DELETE FROM role WHERE id = %s", [role_id])
        assert cursor.rowcount == 1


def test_platform_resolution_yields_no_tenant_context() -> None:
    """PRM-072: the tenant-context resolver refuses on the platform plane rather than defaulting."""
    from platform_core.tenancy.resolution import resolve_tenant

    context = resolve_tenant(
        host="school-a.example.test",
        active_school_id=uuid4(),
        membership_school_ids=set(),
        is_platform=True,
    )
    assert context.school_id is None
    assert context.is_platform is True
    with bound_tenant(context), pytest.raises(UnboundTenantError):
        require_tenant()
