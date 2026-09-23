"""Cross-tenant isolation for the attendance domain's row-level-secured resources.

    TEN-001  - a user of School A receives nothing for a School B object, exercised per resource: the
               attendance state, attendance register, attendance record and attendance correction.
    TEN-002  - creating or mutating a row carrying another school's ``school_id`` fails: the
               ``WITH CHECK`` half refuses an insert for School B while School A is bound, and the
               ``USING`` half makes an update or delete of School B's row affect nothing.

These tests exercise row-level security alone, over a real PostgreSQL connection as the runtime
application role, so the database - not only the application scoping layer - is what refuses. The
founder-directed slice's cardinal property is that a scan in one school can never reach another school's
student, and this suite is the database half of that proof.
"""

from __future__ import annotations

from uuid import uuid4

import psycopg
import pytest

TENANT_SETTING = "app.current_school_id"

_TABLES = (
    "attendance_state",
    "attendance_register",
    "attendance_record",
    "attendance_correction",
)

_COUNT_SQL = {
    "attendance_state": "SELECT count(*) FROM attendance_state WHERE id = %s",
    "attendance_register": "SELECT count(*) FROM attendance_register WHERE id = %s",
    "attendance_record": "SELECT count(*) FROM attendance_record WHERE id = %s",
    "attendance_correction": "SELECT count(*) FROM attendance_correction WHERE id = %s",
}

_MUTATIONS = (
    (
        "attendance_state",
        "UPDATE attendance_state SET school_id = %s WHERE id = %s",
        "DELETE FROM attendance_state WHERE id = %s",
    ),
    (
        "attendance_register",
        "UPDATE attendance_register SET school_id = %s WHERE id = %s",
        "DELETE FROM attendance_register WHERE id = %s",
    ),
    (
        "attendance_record",
        "UPDATE attendance_record SET school_id = %s WHERE id = %s",
        "DELETE FROM attendance_record WHERE id = %s",
    ),
    (
        "attendance_correction",
        "UPDATE attendance_correction SET school_id = %s WHERE id = %s",
        "DELETE FROM attendance_correction WHERE id = %s",
    ),
)


def _set_app_tenant(conn: psycopg.Connection, school_id: object) -> None:
    with conn.cursor() as cursor:
        cursor.execute("SELECT set_config(%s, %s, true)", [TENANT_SETTING, str(school_id)])


def _seed_school(conn: psycopg.Connection, slug: str) -> object:
    school_id = uuid4()
    with conn.cursor() as cursor:
        cursor.execute(
            "INSERT INTO school "
            "(id, name, slug, status, timezone, default_currency, custom_domain, official_email, "
            "official_phone, official_website, mission_statement, address_line_1, address_line_2, "
            "address_locality, address_region, address_postal_code, address_country_code) "
            "VALUES (%s, %s, %s, 'active', 'Africa/Lagos', 'NGN', '', "
            "'', '', '', '', '', '', '', '', '', '')",
            [school_id, f"School {slug}", f"{slug}-{school_id}"],
        )
    return school_id


def _seed_attendance(conn: psycopg.Connection, school_id: object) -> dict[str, object]:
    """Write one row into every attendance RLS table while ``school_id`` is bound.

    The placement dependencies are seeded first - a student, session, class and active enrollment -
    then the state, register, record and correction that reference them, so the whole daily-attendance
    structure of one school is present to be isolated.
    """
    _set_app_tenant(conn, school_id)
    owned: dict[str, object] = {}
    with conn.cursor() as cursor:
        owned["student"] = uuid4()
        cursor.execute(
            "INSERT INTO student "
            "(id, school_id, admission_number, first_name, middle_name, last_name, date_of_birth, "
            "gender, admission_date, status, restriction_state) "
            "VALUES (%s, %s, %s, 'Ada', '', 'Okafor', '2013-05-01', '', NULL, 'active', 'active')",
            [owned["student"], school_id, f"ADM-{uuid4().hex[:8]}"],
        )
        owned["academic_session"] = uuid4()
        cursor.execute(
            "INSERT INTO academic_session "
            "(id, school_id, name, starts_on, ends_on, is_current, is_archived) "
            "VALUES (%s, %s, '2026/2027', '2026-09-01', '2027-07-31', true, false)",
            [owned["academic_session"], school_id],
        )
        owned["school_class"] = uuid4()
        cursor.execute(
            "INSERT INTO school_class "
            "(id, school_id, name, order_index, department_id, is_archived) "
            "VALUES (%s, %s, 'Class One', 1, NULL, false)",
            [owned["school_class"], school_id],
        )
        owned["enrollment"] = uuid4()
        cursor.execute(
            "INSERT INTO enrollment "
            "(id, school_id, student_id, session_id, class_id, arm_id, campus_id, status, "
            "enrolled_on) "
            "VALUES (%s, %s, %s, %s, %s, NULL, NULL, 'active', '2026-09-01')",
            [
                owned["enrollment"],
                school_id,
                owned["student"],
                owned["academic_session"],
                owned["school_class"],
            ],
        )
        owned["attendance_state"] = uuid4()
        owned["attendance_absent"] = uuid4()
        cursor.execute(
            "INSERT INTO attendance_state "
            "(id, school_id, code, label, order_index, counts_as_present, is_absent, is_archived) "
            "VALUES (%s, %s, 'present', 'Present', 0, true, false, false)",
            [owned["attendance_state"], school_id],
        )
        cursor.execute(
            "INSERT INTO attendance_state "
            "(id, school_id, code, label, order_index, counts_as_present, is_absent, is_archived) "
            "VALUES (%s, %s, 'absent', 'Absent', 1, false, true, false)",
            [owned["attendance_absent"], school_id],
        )
        owned["attendance_register"] = uuid4()
        cursor.execute(
            "INSERT INTO attendance_register "
            "(id, school_id, academic_date, status, created_at, closed_at, closed_by, closed_reason) "
            "VALUES (%s, %s, '2026-09-15', 'open', now(), NULL, NULL, '')",
            [owned["attendance_register"], school_id],
        )
        owned["attendance_record"] = uuid4()
        cursor.execute(
            "INSERT INTO attendance_record "
            "(id, school_id, register_id, student_id, enrollment_id, state_id, source, marked_at, "
            "marked_by, note, last_corrected_at, last_corrected_by) "
            "VALUES (%s, %s, %s, %s, %s, %s, 'qr', now(), NULL, '', NULL, NULL)",
            [
                owned["attendance_record"],
                school_id,
                owned["attendance_register"],
                owned["student"],
                owned["enrollment"],
                owned["attendance_state"],
            ],
        )
        owned["attendance_correction"] = uuid4()
        cursor.execute(
            "INSERT INTO attendance_correction "
            "(id, school_id, record_id, previous_state_id, new_state_id, reason, corrected_at, "
            "actor_id) "
            "VALUES (%s, %s, %s, %s, %s, 'Guardian corrected the reason', now(), NULL)",
            [
                owned["attendance_correction"],
                school_id,
                owned["attendance_record"],
                owned["attendance_state"],
                owned["attendance_absent"],
            ],
        )
    return owned


def _count(conn: psycopg.Connection, table: str, row_id: object) -> int:
    with conn.cursor() as cursor:
        cursor.execute(_COUNT_SQL[table], [row_id])
        row = cursor.fetchone()
    assert row is not None
    return int(row[0])


def _expect_write_refused(
    conn: psycopg.Connection, table: str, statement: str, params: list[object]
) -> None:
    """Run a cross-tenant insert RLS must refuse, recovering the transaction to its savepoint."""
    with conn.cursor() as cursor:
        cursor.execute("SAVEPOINT refused")
        try:
            cursor.execute(statement, params)
        except psycopg.errors.InsufficientPrivilege:
            cursor.execute("ROLLBACK TO SAVEPOINT refused")
        except psycopg.Error as exc:
            cursor.execute("ROLLBACK TO SAVEPOINT refused")
            pytest.fail(f"{table} raised {type(exc).__name__} instead of a policy refusal: {exc}")
        else:
            cursor.execute("ROLLBACK TO SAVEPOINT refused")
            pytest.fail(f"{table} admitted an insert carrying another school's id")


def test_attendance_rows_are_invisible_to_another_tenant(app_db: psycopg.Connection) -> None:
    """TEN-001: School A receives nothing for any School B attendance row."""
    school_a = _seed_school(app_db, "att-iso-a")
    school_b = _seed_school(app_db, "att-iso-b")
    owned = _seed_attendance(app_db, school_b)

    _set_app_tenant(app_db, school_a)
    for table in _TABLES:
        assert _count(app_db, table, owned[table]) == 0, f"{table} leaked across tenants"

    _set_app_tenant(app_db, school_b)
    for table in _TABLES:
        assert _count(app_db, table, owned[table]) == 1, f"{table} vanished from its own tenant"


def test_creating_an_attendance_row_for_another_school_is_refused(
    app_db: psycopg.Connection,
) -> None:
    """TEN-002: the WITH CHECK half refuses every attendance insert carrying School B's id."""
    school_a = _seed_school(app_db, "att-write-a")
    school_b = _seed_school(app_db, "att-write-b")
    owned = _seed_attendance(app_db, school_b)
    _set_app_tenant(app_db, school_a)

    attempts = (
        (
            "attendance_state",
            "INSERT INTO attendance_state "
            "(id, school_id, code, label, order_index, counts_as_present, is_absent, is_archived) "
            "VALUES (%s, %s, 'rogue', 'Rogue', 9, false, false, false)",
            [uuid4(), school_b],
        ),
        (
            "attendance_register",
            "INSERT INTO attendance_register "
            "(id, school_id, academic_date, status, created_at, closed_at, closed_by, closed_reason) "
            "VALUES (%s, %s, '2026-09-16', 'open', now(), NULL, NULL, '')",
            [uuid4(), school_b],
        ),
        (
            "attendance_record",
            "INSERT INTO attendance_record "
            "(id, school_id, register_id, student_id, enrollment_id, state_id, source, marked_at, "
            "marked_by, note, last_corrected_at, last_corrected_by) "
            "VALUES (%s, %s, %s, %s, %s, %s, 'manual', now(), NULL, '', NULL, NULL)",
            [
                uuid4(),
                school_b,
                owned["attendance_register"],
                owned["student"],
                owned["enrollment"],
                owned["attendance_state"],
            ],
        ),
        (
            "attendance_correction",
            "INSERT INTO attendance_correction "
            "(id, school_id, record_id, previous_state_id, new_state_id, reason, corrected_at, "
            "actor_id) "
            "VALUES (%s, %s, %s, %s, %s, 'Rogue', now(), NULL)",
            [
                uuid4(),
                school_b,
                owned["attendance_record"],
                owned["attendance_state"],
                owned["attendance_absent"],
            ],
        ),
    )
    for table, statement, params in attempts:
        _expect_write_refused(app_db, table, statement, params)


def test_mutating_another_schools_attendance_row_affects_nothing(
    app_db: psycopg.Connection,
) -> None:
    """TEN-002: the USING half hides every School B attendance row from School A's writes."""
    school_a = _seed_school(app_db, "att-mut-a")
    school_b = _seed_school(app_db, "att-mut-b")
    owned = _seed_attendance(app_db, school_b)

    _set_app_tenant(app_db, school_a)
    with app_db.cursor() as cursor:
        for table, retag, delete in _MUTATIONS:
            cursor.execute(retag, [school_a, owned[table]])
            assert cursor.rowcount == 0, f"{table} was retagged across tenants"
            cursor.execute(delete, [owned[table]])
            assert cursor.rowcount == 0, f"{table} was deleted across tenants"

    _set_app_tenant(app_db, school_b)
    for table in _TABLES:
        assert _count(app_db, table, owned[table]) == 1, f"{table} did not survive the intrusion"
