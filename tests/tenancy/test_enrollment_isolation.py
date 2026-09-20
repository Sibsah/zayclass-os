"""Cross-tenant isolation for the enrollment domain's row-level-secured resources.

    TEN-001  - a user of School A receives nothing for a School B object, exercised per resource: the
               Student, guardian, guardian relationship, staff employment record, enrollment,
               promotion record, person document, student portrait and student card.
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
    "student",
    "guardian",
    "guardian_relationship",
    "staff_profile",
    "enrollment",
    "promotion_record",
    "person_document",
    "student_photo",
    "student_card",
)

_COUNT_SQL = {
    "student": "SELECT count(*) FROM student WHERE id = %s",
    "guardian": "SELECT count(*) FROM guardian WHERE id = %s",
    "guardian_relationship": "SELECT count(*) FROM guardian_relationship WHERE id = %s",
    "staff_profile": "SELECT count(*) FROM staff_profile WHERE id = %s",
    "enrollment": "SELECT count(*) FROM enrollment WHERE id = %s",
    "promotion_record": "SELECT count(*) FROM promotion_record WHERE id = %s",
    "person_document": "SELECT count(*) FROM person_document WHERE id = %s",
    "student_photo": "SELECT count(*) FROM student_photo WHERE id = %s",
    "student_card": "SELECT count(*) FROM student_card WHERE id = %s",
}

_MUTATIONS = (
    (
        "student",
        "UPDATE student SET school_id = %s WHERE id = %s",
        "DELETE FROM student WHERE id = %s",
    ),
    (
        "guardian",
        "UPDATE guardian SET school_id = %s WHERE id = %s",
        "DELETE FROM guardian WHERE id = %s",
    ),
    (
        "guardian_relationship",
        "UPDATE guardian_relationship SET school_id = %s WHERE id = %s",
        "DELETE FROM guardian_relationship WHERE id = %s",
    ),
    (
        "staff_profile",
        "UPDATE staff_profile SET school_id = %s WHERE id = %s",
        "DELETE FROM staff_profile WHERE id = %s",
    ),
    (
        "enrollment",
        "UPDATE enrollment SET school_id = %s WHERE id = %s",
        "DELETE FROM enrollment WHERE id = %s",
    ),
    (
        "promotion_record",
        "UPDATE promotion_record SET school_id = %s WHERE id = %s",
        "DELETE FROM promotion_record WHERE id = %s",
    ),
    (
        "person_document",
        "UPDATE person_document SET school_id = %s WHERE id = %s",
        "DELETE FROM person_document WHERE id = %s",
    ),
    (
        "student_photo",
        "UPDATE student_photo SET school_id = %s WHERE id = %s",
        "DELETE FROM student_photo WHERE id = %s",
    ),
    (
        "student_card",
        "UPDATE student_card SET school_id = %s WHERE id = %s",
        "DELETE FROM student_card WHERE id = %s",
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


def _seed_staff_membership(conn: psycopg.Connection, school_id: object) -> object:
    """A tenant user holding a staff membership, the prerequisite of a staff employment record."""
    user_id = uuid4()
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
    return user_id


def _seed_structure(conn: psycopg.Connection, school_id: object) -> dict[str, object]:
    """Write one row into every enrollment RLS table while ``school_id`` is bound.

    The foreign-key dependencies are seeded first - a student for the guardian relationship, the
    academic session, class and arm an enrollment needs, and a staff membership for the staff
    employment record - so the whole enrollment structure of one school is present to be isolated.
    """
    _set_app_tenant(conn, school_id)
    staff_user = _seed_staff_membership(conn, school_id)
    spare_user = _seed_staff_membership(conn, school_id)
    owned: dict[str, object] = {"_spare_staff_user": spare_user}
    with conn.cursor() as cursor:
        session_id = uuid4()
        cursor.execute(
            "INSERT INTO academic_session "
            "(id, school_id, name, starts_on, ends_on, is_current, is_archived) "
            "VALUES (%s, %s, %s, '2026-01-01', '2026-12-01', false, false)",
            [session_id, school_id, "2026/2027"],
        )
        class_one, class_two = uuid4(), uuid4()
        cursor.execute(
            "INSERT INTO school_class "
            "(id, school_id, name, order_index, department_id, is_archived) "
            "VALUES (%s, %s, %s, 1, NULL, false)",
            [class_one, school_id, "Class One"],
        )
        cursor.execute(
            "INSERT INTO school_class "
            "(id, school_id, name, order_index, department_id, is_archived) "
            "VALUES (%s, %s, %s, 2, NULL, false)",
            [class_two, school_id, "Class Two"],
        )
        arm_one = uuid4()
        cursor.execute(
            "INSERT INTO class_arm (id, school_id, class_id, name, is_archived) "
            "VALUES (%s, %s, %s, %s, false)",
            [arm_one, school_id, class_one, "Gold"],
        )
        owned["_session"] = session_id
        owned["_class"] = class_one
        owned["_arm"] = arm_one

        owned["student"] = uuid4()
        cursor.execute(
            "INSERT INTO student "
            "(id, school_id, admission_number, first_name, last_name, date_of_birth, "
            "middle_name, gender, status, restriction_state) "
            "VALUES (%s, %s, %s, %s, %s, '2015-01-01', '', '', 'active', 'active')",
            [owned["student"], school_id, "A-001", "First", "Pupil"],
        )
        student_two = uuid4()
        cursor.execute(
            "INSERT INTO student "
            "(id, school_id, admission_number, first_name, last_name, date_of_birth, "
            "middle_name, gender, status, restriction_state) "
            "VALUES (%s, %s, %s, %s, %s, '2014-01-01', '', '', 'active', 'active')",
            [student_two, school_id, "A-002", "Second", "Pupil"],
        )
        owned["_student_second"] = student_two

        owned["guardian"] = uuid4()
        cursor.execute(
            "INSERT INTO guardian "
            "(id, school_id, user_id, full_name, phone, email, address, restriction_state) "
            "VALUES (%s, %s, NULL, %s, '', '', '', 'active')",
            [owned["guardian"], school_id, "Parent One"],
        )
        owned["guardian_relationship"] = uuid4()
        cursor.execute(
            "INSERT INTO guardian_relationship "
            "(id, school_id, student_id, guardian_id, relationship, is_primary_contact, "
            "is_emergency_contact, may_receive_communication, may_authorize_pickup, "
            "is_active) "
            "VALUES (%s, %s, %s, %s, %s, true, true, true, true, true)",
            [
                owned["guardian_relationship"],
                school_id,
                owned["student"],
                owned["guardian"],
                "Mother",
            ],
        )
        owned["staff_profile"] = uuid4()
        cursor.execute(
            "INSERT INTO staff_profile "
            "(id, school_id, user_id, person_type, first_name, last_name, department_id, "
            "job_title, category, employee_number, personal_phone, employment_status, "
            "restriction_state) "
            "VALUES (%s, %s, %s, 'staff', %s, %s, NULL, '', 'academic', '', '', "
            "'active', 'active')",
            [owned["staff_profile"], school_id, staff_user, "Staff", "Member"],
        )
        owned["person_document"] = uuid4()
        cursor.execute(
            "INSERT INTO person_document "
            "(id, school_id, student_id, guardian_id, staff_profile_id, title, category, "
            "object_key, content_type, size_bytes, classification, uploaded_by, uploaded_at, "
            "revoked_at, revoked_reason) "
            "VALUES (%s, %s, %s, NULL, NULL, 'Birth certificate', 'identity', %s, "
            "'application/pdf', 128, 'SC-2', NULL, now(), NULL, '')",
            [owned["person_document"], school_id, owned["student"], f"doc-{uuid4().hex}"],
        )
        owned["enrollment"] = uuid4()
        cursor.execute(
            "INSERT INTO enrollment "
            "(id, school_id, student_id, session_id, class_id, arm_id, campus_id, status, "
            "enrolled_on) "
            "VALUES (%s, %s, %s, %s, %s, %s, NULL, 'active', '2026-09-01')",
            [owned["enrollment"], school_id, owned["student"], session_id, class_one, arm_one],
        )
        enrollment_two = uuid4()
        cursor.execute(
            "INSERT INTO enrollment "
            "(id, school_id, student_id, session_id, class_id, arm_id, campus_id, status, "
            "enrolled_on) "
            "VALUES (%s, %s, %s, %s, %s, NULL, NULL, 'active', '2026-09-01')",
            [enrollment_two, school_id, student_two, session_id, class_two],
        )
        owned["_enrollment_second"] = enrollment_two
        owned["promotion_record"] = uuid4()
        cursor.execute(
            "INSERT INTO promotion_record "
            "(id, school_id, student_id, from_enrollment_id, to_enrollment_id, outcome, "
            "decided_by, decided_at, note) "
            "VALUES (%s, %s, %s, %s, %s, 'promoted', NULL, now(), '')",
            [
                owned["promotion_record"],
                school_id,
                owned["student"],
                owned["enrollment"],
                enrollment_two,
            ],
        )
        owned["student_photo"] = uuid4()
        cursor.execute(
            "INSERT INTO student_photo "
            "(id, school_id, student_id, object_key, content_type, size_bytes, width, height, "
            "classification, uploaded_by, uploaded_at, superseded_at, superseded_by) "
            "VALUES (%s, %s, %s, %s, 'image/png', 128, 16, 16, 'SC-2', NULL, now(), NULL, NULL)",
            [
                owned["student_photo"],
                school_id,
                owned["student"],
                f"{school_id}/student-photo/{uuid4().hex}/portrait.png",
            ],
        )
        owned["student_card"] = uuid4()
        cursor.execute(
            "INSERT INTO student_card "
            "(id, school_id, student_id, public_id, status, issued_by, issued_at, revoked_at, "
            "revoked_by, revoked_reason) "
            "VALUES (%s, %s, %s, %s, 'active', NULL, now(), NULL, NULL, '')",
            [owned["student_card"], school_id, owned["student"], uuid4()],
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


def test_enrollment_rows_are_invisible_to_another_tenant(app_db: psycopg.Connection) -> None:
    """TEN-001: School A receives nothing for any School B student, guardian or enrollment row."""
    school_a = _seed_school(app_db, "enr-iso-a")
    school_b = _seed_school(app_db, "enr-iso-b")
    owned = _seed_structure(app_db, school_b)

    _set_app_tenant(app_db, school_a)
    for table in _TABLES:
        assert _count(app_db, table, owned[table]) == 0, f"{table} leaked across tenants"

    _set_app_tenant(app_db, school_b)
    for table in _TABLES:
        assert _count(app_db, table, owned[table]) == 1, f"{table} vanished from its own tenant"


def test_creating_an_enrollment_row_for_another_school_is_refused(
    app_db: psycopg.Connection,
) -> None:
    """TEN-002: the WITH CHECK half refuses every enrollment insert carrying School B's id."""
    school_a = _seed_school(app_db, "enr-write-a")
    school_b = _seed_school(app_db, "enr-write-b")
    owned = _seed_structure(app_db, school_b)
    _set_app_tenant(app_db, school_a)

    attempts = (
        (
            "student",
            "INSERT INTO student "
            "(id, school_id, admission_number, first_name, last_name, date_of_birth, "
            "middle_name, gender, status, restriction_state) "
            "VALUES (%s, %s, 'R-001', 'Rogue', 'Student', '2015-01-01', '', '', 'active', 'active')",
            [uuid4(), school_b],
        ),
        (
            "guardian",
            "INSERT INTO guardian "
            "(id, school_id, user_id, full_name, phone, email, address, restriction_state) "
            "VALUES (%s, %s, NULL, 'Rogue Guardian', '', '', '', 'active')",
            [uuid4(), school_b],
        ),
        (
            "guardian_relationship",
            "INSERT INTO guardian_relationship "
            "(id, school_id, student_id, guardian_id, relationship, is_primary_contact, "
            "is_emergency_contact, may_receive_communication, may_authorize_pickup, "
            "is_active) "
            "VALUES (%s, %s, %s, %s, 'Father', false, false, false, false, true)",
            [uuid4(), school_b, owned["student"], owned["guardian"]],
        ),
        (
            "staff_profile",
            "INSERT INTO staff_profile "
            "(id, school_id, user_id, person_type, first_name, last_name, department_id, "
            "job_title, category, employee_number, personal_phone, employment_status, "
            "restriction_state) "
            "VALUES (%s, %s, %s, 'staff', 'Rogue', 'Teacher', NULL, '', 'academic', "
            "'', '', 'active', 'active')",
            [uuid4(), school_b, owned["_spare_staff_user"]],
        ),
        (
            "enrollment",
            "INSERT INTO enrollment "
            "(id, school_id, student_id, session_id, class_id, arm_id, campus_id, status, "
            "enrolled_on) "
            "VALUES (%s, %s, %s, %s, %s, %s, NULL, 'withdrawn', '2026-09-01')",
            [
                uuid4(),
                school_b,
                owned["_student_second"],
                owned["_session"],
                owned["_class"],
                owned["_arm"],
            ],
        ),
        (
            "promotion_record",
            "INSERT INTO promotion_record "
            "(id, school_id, student_id, from_enrollment_id, to_enrollment_id, outcome, "
            "decided_by, decided_at, note) "
            "VALUES (%s, %s, %s, %s, NULL, 'graduated', NULL, now(), '')",
            [
                uuid4(),
                school_b,
                owned["_student_second"],
                owned["_enrollment_second"],
            ],
        ),
        (
            "person_document",
            "INSERT INTO person_document "
            "(id, school_id, student_id, guardian_id, staff_profile_id, title, category, "
            "object_key, content_type, size_bytes, classification, uploaded_by, uploaded_at, "
            "revoked_at, revoked_reason) "
            "VALUES (%s, %s, %s, NULL, NULL, 'Rogue', '', %s, 'application/pdf', 1, 'SC-2', "
            "NULL, now(), NULL, '')",
            [uuid4(), school_b, owned["_student_second"], f"rogue-{uuid4().hex}"],
        ),
        (
            "student_photo",
            "INSERT INTO student_photo "
            "(id, school_id, student_id, object_key, content_type, size_bytes, width, height, "
            "classification, uploaded_by, uploaded_at, superseded_at, superseded_by) "
            "VALUES (%s, %s, %s, %s, 'image/png', 1, 1, 1, 'SC-2', NULL, now(), NULL, NULL)",
            [uuid4(), school_b, owned["_student_second"], f"rogue-{uuid4().hex}"],
        ),
        (
            "student_card",
            "INSERT INTO student_card "
            "(id, school_id, student_id, public_id, status, issued_by, issued_at, revoked_at, "
            "revoked_by, revoked_reason) "
            "VALUES (%s, %s, %s, %s, 'active', NULL, now(), NULL, NULL, '')",
            [uuid4(), school_b, owned["_student_second"], uuid4()],
        ),
    )
    for table, statement, params in attempts:
        _expect_write_refused(app_db, table, statement, params)


def test_mutating_another_schools_enrollment_row_affects_nothing(
    app_db: psycopg.Connection,
) -> None:
    """TEN-002: the USING half hides every School B enrollment row from School A's writes."""
    school_a = _seed_school(app_db, "enr-mut-a")
    school_b = _seed_school(app_db, "enr-mut-b")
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
