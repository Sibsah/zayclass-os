"""Cross-tenant isolation for the academics domain's row-level-secured resources.

    TEN-001  - a user of School A receives nothing for a School B object, exercised per resource: the
               department, academic session, term, school class, class arm, class progression, Subject,
               class-subject offering, teacher assignment and class teacher assignment.
    TEN-002  - creating or mutating a row carrying another school's ``school_id`` fails: the
               ``WITH CHECK`` half refuses an insert for School B while School A is bound, and the
               ``USING`` half makes an update or delete of School B's row affect nothing.

These tests exercise row-level security alone, over a real PostgreSQL connection as the runtime
application role, so the database - not only the application scoping layer - is what refuses.
"""

from __future__ import annotations

from uuid import uuid4

import psycopg
import pytest

TENANT_SETTING = "app.current_school_id"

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

_COUNT_SQL = {
    "department": "SELECT count(*) FROM department WHERE id = %s",
    "academic_session": "SELECT count(*) FROM academic_session WHERE id = %s",
    "term": "SELECT count(*) FROM term WHERE id = %s",
    "school_class": "SELECT count(*) FROM school_class WHERE id = %s",
    "class_arm": "SELECT count(*) FROM class_arm WHERE id = %s",
    "class_progression": "SELECT count(*) FROM class_progression WHERE id = %s",
    "subject": "SELECT count(*) FROM subject WHERE id = %s",
    "subject_class_assignment": "SELECT count(*) FROM subject_class_assignment WHERE id = %s",
    "teacher_assignment": "SELECT count(*) FROM teacher_assignment WHERE id = %s",
    "class_teacher_assignment": "SELECT count(*) FROM class_teacher_assignment WHERE id = %s",
}

_MUTATIONS = (
    (
        "department",
        "UPDATE department SET school_id = %s WHERE id = %s",
        "DELETE FROM department WHERE id = %s",
    ),
    (
        "academic_session",
        "UPDATE academic_session SET school_id = %s WHERE id = %s",
        "DELETE FROM academic_session WHERE id = %s",
    ),
    (
        "term",
        "UPDATE term SET school_id = %s WHERE id = %s",
        "DELETE FROM term WHERE id = %s",
    ),
    (
        "school_class",
        "UPDATE school_class SET school_id = %s WHERE id = %s",
        "DELETE FROM school_class WHERE id = %s",
    ),
    (
        "class_arm",
        "UPDATE class_arm SET school_id = %s WHERE id = %s",
        "DELETE FROM class_arm WHERE id = %s",
    ),
    (
        "class_progression",
        "UPDATE class_progression SET school_id = %s WHERE id = %s",
        "DELETE FROM class_progression WHERE id = %s",
    ),
    (
        "subject",
        "UPDATE subject SET school_id = %s WHERE id = %s",
        "DELETE FROM subject WHERE id = %s",
    ),
    (
        "subject_class_assignment",
        "UPDATE subject_class_assignment SET school_id = %s WHERE id = %s",
        "DELETE FROM subject_class_assignment WHERE id = %s",
    ),
    (
        "teacher_assignment",
        "UPDATE teacher_assignment SET school_id = %s WHERE id = %s",
        "DELETE FROM teacher_assignment WHERE id = %s",
    ),
    (
        "class_teacher_assignment",
        "UPDATE class_teacher_assignment SET school_id = %s WHERE id = %s",
        "DELETE FROM class_teacher_assignment WHERE id = %s",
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


def _seed_staff(conn: psycopg.Connection, school_id: object) -> object:
    """A staff member for teacher assignment: a user, a staff membership, then the staff record."""
    user_id, staff_id = uuid4(), uuid4()
    _set_app_tenant(conn, school_id)
    with conn.cursor() as cursor:
        cursor.execute(
            "INSERT INTO app_user (id, email, password_hash, status) "
            "VALUES (%s, %s, 'x', 'active')",
            [user_id, f"staff-{user_id}@example.test"],
        )
        cursor.execute(
            "INSERT INTO school_membership (id, user_id, school_id, person_type, status) "
            "VALUES (%s, %s, %s, 'staff', 'active')",
            [uuid4(), user_id, school_id],
        )
        cursor.execute(
            "INSERT INTO staff_profile "
            "(id, school_id, user_id, person_type, first_name, last_name, department_id, "
            "job_title, category, employee_number, personal_phone, employment_status, "
            "restriction_state) "
            "VALUES (%s, %s, %s, 'staff', 'Staff', 'Member', NULL, '', 'academic', '', '', "
            "'active', 'active')",
            [staff_id, school_id, user_id],
        )
    return staff_id


def _seed_structure(conn: psycopg.Connection, school_id: object) -> dict[str, object]:
    """Write one row into every academics RLS table while ``school_id`` is bound.

    The foreign-key dependencies are seeded first - the term needs a session, the class-subject
    offering needs a class, arm, Subject and session, and the teacher assignments need a staff member
    and an offering - so the whole academic structure of one school is present to be isolated.
    """
    staff_id = _seed_staff(conn, school_id)
    _set_app_tenant(conn, school_id)
    owned: dict[str, object] = {"staff": staff_id}
    with conn.cursor() as cursor:
        owned["department"] = uuid4()
        cursor.execute(
            "INSERT INTO department (id, school_id, name, is_archived) VALUES (%s, %s, %s, false)",
            [owned["department"], school_id, "Science"],
        )
        owned["academic_session"] = uuid4()
        cursor.execute(
            "INSERT INTO academic_session "
            "(id, school_id, name, starts_on, ends_on, is_current, is_archived) "
            "VALUES (%s, %s, %s, '2026-01-01', '2026-12-01', false, false)",
            [owned["academic_session"], school_id, "2026/2027"],
        )
        owned["term"] = uuid4()
        cursor.execute(
            "INSERT INTO term "
            "(id, school_id, session_id, name, order_index, starts_on, ends_on, is_archived) "
            "VALUES (%s, %s, %s, %s, 1, '2026-01-01', '2026-04-01', false)",
            [owned["term"], school_id, owned["academic_session"], "First Term"],
        )
        class_one, class_two = uuid4(), uuid4()
        cursor.execute(
            "INSERT INTO school_class "
            "(id, school_id, name, order_index, department_id, is_archived) "
            "VALUES (%s, %s, %s, 1, %s, false)",
            [class_one, school_id, "Class One", owned["department"]],
        )
        cursor.execute(
            "INSERT INTO school_class "
            "(id, school_id, name, order_index, department_id, is_archived) "
            "VALUES (%s, %s, %s, 2, %s, false)",
            [class_two, school_id, "Class Two", owned["department"]],
        )
        owned["school_class"] = class_one
        owned["class_second"] = class_two
        owned["class_arm"] = uuid4()
        cursor.execute(
            "INSERT INTO class_arm (id, school_id, class_id, name, is_archived) "
            "VALUES (%s, %s, %s, %s, false)",
            [owned["class_arm"], school_id, class_one, "Gold"],
        )
        owned["class_progression"] = uuid4()
        cursor.execute(
            "INSERT INTO class_progression "
            "(id, school_id, from_class_id, to_class_id, is_archived) "
            "VALUES (%s, %s, %s, %s, false)",
            [owned["class_progression"], school_id, class_one, class_two],
        )
        owned["subject"] = uuid4()
        cursor.execute(
            "INSERT INTO subject (id, school_id, name, code, is_archived) "
            "VALUES (%s, %s, %s, %s, false)",
            [owned["subject"], school_id, "Mathematics", "MTH"],
        )
        owned["subject_class_assignment"] = uuid4()
        cursor.execute(
            "INSERT INTO subject_class_assignment "
            "(id, school_id, subject_id, class_id, arm_id, session_id, is_archived) "
            "VALUES (%s, %s, %s, %s, %s, %s, false)",
            [
                owned["subject_class_assignment"],
                school_id,
                owned["subject"],
                class_one,
                owned["class_arm"],
                owned["academic_session"],
            ],
        )
        owned["teacher_assignment"] = uuid4()
        cursor.execute(
            "INSERT INTO teacher_assignment "
            "(id, school_id, staff_id, subject_class_assignment_id, term_id, revoked_at) "
            "VALUES (%s, %s, %s, %s, %s, NULL)",
            [
                owned["teacher_assignment"],
                school_id,
                staff_id,
                owned["subject_class_assignment"],
                owned["term"],
            ],
        )
        owned["class_teacher_assignment"] = uuid4()
        cursor.execute(
            "INSERT INTO class_teacher_assignment "
            "(id, school_id, staff_id, class_id, arm_id, session_id, revoked_at) "
            "VALUES (%s, %s, %s, %s, %s, %s, NULL)",
            [
                owned["class_teacher_assignment"],
                school_id,
                staff_id,
                class_one,
                owned["class_arm"],
                owned["academic_session"],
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


def test_academic_structure_rows_are_invisible_to_another_tenant(
    app_db: psycopg.Connection,
) -> None:
    """TEN-001: School A receives nothing for any School B academics row."""
    school_a = _seed_school(app_db, "acad-iso-a")
    school_b = _seed_school(app_db, "acad-iso-b")
    owned = _seed_structure(app_db, school_b)

    _set_app_tenant(app_db, school_a)
    for table in _TABLES:
        assert _count(app_db, table, owned[table]) == 0, f"{table} leaked across tenants"

    _set_app_tenant(app_db, school_b)
    for table in _TABLES:
        assert _count(app_db, table, owned[table]) == 1, f"{table} vanished from its own tenant"


def test_creating_an_academic_row_for_another_school_is_refused(
    app_db: psycopg.Connection,
) -> None:
    """TEN-002: the WITH CHECK half refuses every academics insert carrying School B's id."""
    school_a = _seed_school(app_db, "acad-write-a")
    school_b = _seed_school(app_db, "acad-write-b")
    owned = _seed_structure(app_db, school_b)
    _set_app_tenant(app_db, school_a)

    attempts = (
        (
            "department",
            "INSERT INTO department (id, school_id, name, is_archived) "
            "VALUES (%s, %s, 'Rogue', false)",
            [uuid4(), school_b],
        ),
        (
            "academic_session",
            "INSERT INTO academic_session "
            "(id, school_id, name, starts_on, ends_on, is_current, is_archived) "
            "VALUES (%s, %s, 'Rogue', '2027-01-01', '2027-12-01', false, false)",
            [uuid4(), school_b],
        ),
        (
            "term",
            "INSERT INTO term "
            "(id, school_id, session_id, name, order_index, starts_on, ends_on, is_archived) "
            "VALUES (%s, %s, %s, 'Rogue', 3, '2027-01-01', '2027-04-01', false)",
            [uuid4(), school_b, owned["academic_session"]],
        ),
        (
            "school_class",
            "INSERT INTO school_class "
            "(id, school_id, name, order_index, department_id, is_archived) "
            "VALUES (%s, %s, 'Rogue', 9, NULL, false)",
            [uuid4(), school_b],
        ),
        (
            "class_arm",
            "INSERT INTO class_arm (id, school_id, class_id, name, is_archived) "
            "VALUES (%s, %s, %s, 'Rogue', false)",
            [uuid4(), school_b, owned["school_class"]],
        ),
        (
            "class_progression",
            "INSERT INTO class_progression "
            "(id, school_id, from_class_id, to_class_id, is_archived) "
            "VALUES (%s, %s, %s, %s, false)",
            [uuid4(), school_b, owned["class_second"], owned["school_class"]],
        ),
        (
            "subject",
            "INSERT INTO subject (id, school_id, name, code, is_archived) "
            "VALUES (%s, %s, 'Rogue', 'RGE', false)",
            [uuid4(), school_b],
        ),
        (
            "subject_class_assignment",
            "INSERT INTO subject_class_assignment "
            "(id, school_id, subject_id, class_id, arm_id, session_id, is_archived) "
            "VALUES (%s, %s, %s, %s, %s, %s, false)",
            [
                uuid4(),
                school_b,
                owned["subject"],
                owned["school_class"],
                owned["class_arm"],
                owned["academic_session"],
            ],
        ),
        (
            "teacher_assignment",
            "INSERT INTO teacher_assignment "
            "(id, school_id, staff_id, subject_class_assignment_id, term_id, revoked_at) "
            "VALUES (%s, %s, %s, %s, NULL, NULL)",
            [uuid4(), school_b, owned["staff"], owned["subject_class_assignment"]],
        ),
        (
            "class_teacher_assignment",
            "INSERT INTO class_teacher_assignment "
            "(id, school_id, staff_id, class_id, arm_id, session_id, revoked_at) "
            "VALUES (%s, %s, %s, %s, NULL, %s, NULL)",
            [
                uuid4(),
                school_b,
                owned["staff"],
                owned["class_second"],
                owned["academic_session"],
            ],
        ),
    )
    for table, statement, params in attempts:
        _expect_write_refused(app_db, table, statement, params)


def test_mutating_another_schools_academic_row_affects_nothing(
    app_db: psycopg.Connection,
) -> None:
    """TEN-002: the USING half hides every School B academics row from School A's writes."""
    school_a = _seed_school(app_db, "acad-mut-a")
    school_b = _seed_school(app_db, "acad-mut-b")
    owned = _seed_structure(app_db, school_b)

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
