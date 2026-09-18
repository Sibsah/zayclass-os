"""PROMPT 10 People behaviour: guardian profiles, staff records and student import/export.

The ``django_tx`` fixture supplies the real schema and rolls every test back; ``tenant_scope`` binds the
request context and the row-level-security GUC, so every service call runs as the runtime application
role. Actors are built from the reused organization helpers, and each holds exactly the codenames the
service demands, so a pass is a permission pass rather than a test-only bypass.
"""

from __future__ import annotations

import csv
import io
from datetime import date
from uuid import uuid4

import pytest

from api.v1.endpoints import enrollment as enrollment_endpoints
from domains.enrollment import services
from domains.enrollment.models import StaffProfile, Student
from platform_core.authorization.policies import Principal
from platform_core.common.errors import ConflictError, ForbiddenError
from tests.enrollment.support import enrollment_actor, make_membership
from tests.organization.support import (
    NOW,
    STEP_UP,
    make_school,
    make_user,
    tenant_actor,
    tenant_scope,
)

MANAGE_RELATIONSHIP = "enrollment.manage_guardian_relationship"
MANAGE_GUARDIAN_PROFILE = "enrollment.manage_guardian_profile"
VIEW_GUARDIAN_PROFILE = "enrollment.view_guardian_profile"
IMPORT_STUDENTS = "enrollment.import_students"
EXPORT_STUDENTS = "enrollment.export_students"
CREATE_STUDENT = "enrollment.create_student"
VIEW_LIST = "enrollment.view_student_list"
STAFF_VIEW_DIRECTORY = "staff.view_directory"
STAFF_MANAGE_PROFILE = "staff.manage_profile"
STAFF_VIEW_SENSITIVE = "staff.view_sensitive_profile"


def _school_and_actor(*codenames: str):  # type: ignore[no-untyped-def]
    school = make_school()
    actor = enrollment_actor(school.id, tuple(codenames))
    return school, actor


def _guardian_actor(school_id, *codenames: str) -> Principal:  # type: ignore[no-untyped-def]
    """A guardian-plane principal: a membership whose ``person_type`` is ``guardian``, not staff."""
    user = make_user()
    membership = make_membership(user, school_id, person_type="guardian")
    return tenant_actor(
        user,
        school_id,
        frozenset(codenames),
        membership=membership,
        mfa=True,
        step_up=STEP_UP,
    )


def test_guardian_profile_contact_round_trips_and_updates(django_tx: None) -> None:
    school, actor = _school_and_actor(MANAGE_GUARDIAN_PROFILE, VIEW_GUARDIAN_PROFILE)
    with tenant_scope(school.id):
        guardian = services.create_guardian_profile(
            actor,
            full_name="  Ada Okafor  ",
            phone="0803",
            email="ada@example.test",
            address="12 Broad Street",
            now=NOW,
        )
        assert guardian.full_name == "Ada Okafor"
        assert guardian.phone == "0803"

        updated = services.update_guardian_profile(
            actor, guardian_id=guardian.id, phone="0804", address="", now=NOW
        )
        assert updated.phone == "0804"
        assert updated.address == ""
        assert updated.email == "ada@example.test"


def test_managing_a_guardian_profile_never_links_a_child(django_tx: None) -> None:
    """Profile authority is not relationship authority: the link codename is still required."""
    school, actor = _school_and_actor(MANAGE_GUARDIAN_PROFILE, CREATE_STUDENT)
    with tenant_scope(school.id):
        guardian = services.create_guardian_profile(actor, full_name="Ada", now=NOW)
        student = services.create_student(
            actor,
            admission_number=f"ADM-{uuid4().hex[:8]}",
            first_name="Sam",
            last_name="Okafor",
            date_of_birth=date(2014, 1, 1),
            now=NOW,
        )
        with pytest.raises(ForbiddenError):
            services.link_guardian(
                actor,
                student_id=student.id,
                guardian_id=guardian.id,
                relationship="Mother",
                reason="link",
                now=NOW,
            )


def test_a_guardian_cannot_list_guardians(django_tx: None) -> None:
    """Listing every family is a staff operation, not a guardian self-service one."""
    school = make_school()
    guardian_actor = _guardian_actor(school.id, VIEW_GUARDIAN_PROFILE)
    with tenant_scope(school.id), pytest.raises(ForbiddenError):
        services.list_guardians(guardian_actor, now=NOW)


def test_children_of_a_guardian_are_only_active_relationships(django_tx: None) -> None:
    school, staff = _school_and_actor(
        MANAGE_GUARDIAN_PROFILE, MANAGE_RELATIONSHIP, CREATE_STUDENT, VIEW_GUARDIAN_PROFILE
    )
    with tenant_scope(school.id):
        guardian = services.create_guardian_profile(staff, full_name="Ada", now=NOW)
        child_one = services.create_student(
            staff,
            admission_number=f"ADM-{uuid4().hex[:8]}",
            first_name="One",
            last_name="Okafor",
            date_of_birth=date(2014, 1, 1),
            now=NOW,
        )
        link = services.link_guardian(
            staff,
            student_id=child_one.id,
            guardian_id=guardian.id,
            relationship="Mother",
            reason="link",
            now=NOW,
        )
        assert [
            student.id
            for student in services.list_children_of_guardian(
                staff, guardian_id=guardian.id, now=NOW
            )
        ] == [child_one.id]

        services.end_guardian_relationship(staff, relationship_id=link.id, reason="ended", now=NOW)
        assert services.list_children_of_guardian(staff, guardian_id=guardian.id, now=NOW) == []


def test_staff_record_create_and_sensitive_separation(django_tx: None) -> None:
    """LOW-3: ordinary profile writes need manage_profile; the sensitive subset needs its own authority.

    ``staff.view_sensitive_profile`` gates both visibility and mutation of the bounded Prompt-10
    sensitive StaffProfile subset (``date_of_birth``, ``personal_phone``). The broad directory payload
    never carries those fields.
    """
    school, manager = _school_and_actor(STAFF_MANAGE_PROFILE, STAFF_VIEW_DIRECTORY)
    privileged = enrollment_actor(
        school.id, (STAFF_MANAGE_PROFILE, STAFF_VIEW_DIRECTORY, STAFF_VIEW_SENSITIVE)
    )
    from tests.enrollment.support import staff_account

    user, _ = staff_account(school.id)
    with tenant_scope(school.id):
        profile = services.create_staff_record(
            manager,
            user_id=user.id,
            first_name="Ada",
            last_name="Okafor",
            job_title="Head of Science",
            category="academic",
            employee_number=f"EMP-{uuid4().hex[:6]}",
            now=NOW,
        )

        # manage_profile alone edits ordinary fields.
        updated = services.update_staff_record(
            manager, staff_profile_id=profile.id, job_title="Head of Humanities", now=NOW
        )
        assert updated.job_title == "Head of Humanities"

        # ...but cannot write the sensitive subset, on create or update.
        with pytest.raises(ForbiddenError):
            services.update_staff_record(
                manager, staff_profile_id=profile.id, personal_phone="0805", now=NOW
            )
        with pytest.raises(ForbiddenError):
            services.update_staff_record(
                manager, staff_profile_id=profile.id, date_of_birth=date(1990, 4, 4), now=NOW
            )
        with pytest.raises(ForbiddenError):
            services.create_staff_record(
                manager,
                user_id=user.id,
                first_name="No",
                last_name="Sensitive",
                personal_phone="0805",
                now=NOW,
            )
        fresh = StaffProfile.objects.get(id=profile.id)
        assert (fresh.personal_phone, fresh.date_of_birth) == ("", None)

        # A caller holding both authorities can write the subset.
        changed = services.update_staff_record(
            privileged,
            staff_profile_id=profile.id,
            personal_phone="0806",
            date_of_birth=date(1990, 4, 5),
            now=NOW,
        )
        assert (changed.personal_phone, changed.date_of_birth) == ("0806", date(1990, 4, 5))

        # The broad directory payload never reveals the sensitive subset.
        page, _total = services.list_staff_directory(privileged, now=NOW)
        payload = enrollment_endpoints._staff_payload(page[0])
        assert "date_of_birth" not in payload
        assert "personal_phone" not in payload

        with pytest.raises(ForbiddenError):
            services.require_sensitive_staff_read(manager, now=NOW)


def test_import_preview_reports_errors_and_confirm_is_all_or_nothing(django_tx: None) -> None:
    school, actor = _school_and_actor(IMPORT_STUDENTS, VIEW_LIST)
    good = (
        "admission_number,first_name,last_name,date_of_birth\n"
        "A-100,Ada,Okafor,2014-01-01\n"
        "A-101,Sam,Ade,2013-05-06\n"
    )
    bad = (
        "admission_number,first_name,last_name,date_of_birth\n"
        "A-100,Ada,Okafor,not-a-date\n"
        "A-100,Sam,Ade,2013-05-06\n"
    )
    with tenant_scope(school.id):
        preview = services.preview_student_import(actor, csv_text=good, now=NOW)
        assert preview.valid == 2
        assert preview.errors == []

        broken = services.preview_student_import(actor, csv_text=bad, now=NOW)
        assert broken.valid == 0
        assert len(broken.errors) == 2

        with pytest.raises(ConflictError):
            services.confirm_student_import(actor, csv_text=bad, reason="term roll", now=NOW)

        imported = services.confirm_student_import(
            actor, csv_text=good, reason="term roll", now=NOW
        )
        assert imported == 2
        assert services.search_students(actor, now=NOW)[1] == 2


def test_import_is_idempotent_refused_on_duplicate_admission(django_tx: None) -> None:
    school, actor = _school_and_actor(IMPORT_STUDENTS)
    rows = "admission_number,first_name,last_name,date_of_birth\n" "A-200,Ada,Okafor,2014-01-01\n"
    with tenant_scope(school.id):
        services.confirm_student_import(actor, csv_text=rows, reason="first", now=NOW)
        preview = services.preview_student_import(actor, csv_text=rows, now=NOW)
        assert preview.valid == 0
        assert preview.errors, "a duplicate admission number must be reported, not merged"


def test_export_requires_a_reason_and_never_crosses_tenants(django_tx: None) -> None:
    school, actor = _school_and_actor(EXPORT_STUDENTS, CREATE_STUDENT)
    other, other_actor = _school_and_actor(CREATE_STUDENT)
    with tenant_scope(other.id):
        services.create_student(
            other_actor,
            admission_number="OTHER-1",
            first_name="Other",
            last_name="School",
            date_of_birth=date(2014, 1, 1),
            now=NOW,
        )
    with tenant_scope(school.id):
        services.create_student(
            actor,
            admission_number="MINE-1",
            first_name="Mine",
            last_name="Here",
            date_of_birth=date(2014, 1, 1),
            now=NOW,
        )
        with pytest.raises(ConflictError):
            services.export_students_csv(actor, reason="   ", now=NOW)
        csv_text = services.export_students_csv(actor, reason="board report", now=NOW)
        assert "MINE-1" in csv_text
        assert "OTHER-1" not in csv_text


def test_export_neutralises_spreadsheet_formulas(django_tx: None) -> None:
    """MEDIUM-1: every exported textual cell is inert to spreadsheet formula execution.

    ``=``, ``+``, ``@`` and ``-`` leading values are the common formula/control prefixes; each is
    neutralised in serialisation only, and the stored Student row is never mutated.
    """
    school, actor = _school_and_actor(EXPORT_STUDENTS, CREATE_STUDENT)
    dangerous = {
        "first_name": "=cmd|'/c calc'!A0",
        "middle_name": "+SUM(1,1)",
        "last_name": "@evil.example",
        "gender": "-2+3",
    }
    with tenant_scope(school.id):
        student = services.create_student(
            actor,
            admission_number=f"ADM-{uuid4().hex[:8]}",
            first_name=dangerous["first_name"],
            middle_name=dangerous["middle_name"],
            last_name=dangerous["last_name"],
            date_of_birth=date(2014, 1, 1),
            gender=dangerous["gender"],
            now=NOW,
        )
        exported = services.export_students_csv(actor, reason="board report", now=NOW)

    rows = list(csv.reader(io.StringIO(exported)))
    header = rows[0]
    assert header == [
        "admission_number",
        "first_name",
        "middle_name",
        "last_name",
        "date_of_birth",
        "gender",
        "admission_date",
        "status",
    ]
    cell = dict(zip(header, rows[1], strict=True))
    for field, value in dangerous.items():
        assert cell[field] == "'" + value, field
    # Ordinary values keep their exact text.
    assert cell["admission_number"] == student.admission_number
    assert cell["status"] == student.status

    with tenant_scope(school.id):
        stored = Student.objects.get(id=student.id)
    for field, value in dangerous.items():
        assert getattr(stored, field) == value, field


def test_people_payloads_do_not_leak_internal_user_id(django_tx: None) -> None:
    """LOW-4: list/search serialisers expose the public record id, not the identity-plane user id."""
    school, actor = _school_and_actor(
        MANAGE_GUARDIAN_PROFILE, VIEW_GUARDIAN_PROFILE, STAFF_MANAGE_PROFILE, STAFF_VIEW_DIRECTORY
    )
    from tests.enrollment.support import staff_account

    staff_user, _ = staff_account(school.id)
    with tenant_scope(school.id):
        guardian = services.create_guardian_profile(actor, full_name="Ada", now=NOW)
        profile = services.create_staff_record(
            actor,
            user_id=staff_user.id,
            first_name="Tunde",
            last_name="Obi",
            now=NOW,
        )
        guardian_page, _total = services.list_guardians(actor, now=NOW)
        staff_page, _staff_total = services.list_staff_directory(actor, now=NOW)

    assert "user_id" not in enrollment_endpoints._guardian_profile_payload(guardian)
    assert "user_id" not in enrollment_endpoints._guardian_payload(guardian)
    assert "user_id" not in enrollment_endpoints._staff_payload(profile)
    assert "user_id" not in enrollment_endpoints._guardian_profile_payload(guardian_page[0])
    assert "user_id" not in enrollment_endpoints._staff_payload(staff_page[0])


def test_student_new_fields_round_trip(django_tx: None) -> None:
    school, actor = _school_and_actor(CREATE_STUDENT, VIEW_LIST)
    with tenant_scope(school.id):
        student = services.create_student(
            actor,
            admission_number=f"ADM-{uuid4().hex[:8]}",
            first_name="Ada",
            middle_name="Ngozi",
            last_name="Okafor",
            date_of_birth=date(2014, 1, 1),
            gender="female",
            admission_date=date(2026, 9, 1),
            now=NOW,
        )
        assert student.middle_name == "Ngozi"
        assert student.gender == "female"
        assert student.admission_date == date(2026, 9, 1)
        page, total = services.search_students(actor, now=NOW, query="Ngozi")
        assert total == 1
        assert page[0].id == student.id


def test_staff_directory_is_not_readable_by_a_guardian(django_tx: None) -> None:
    school = make_school()
    guardian_actor = _guardian_actor(school.id, STAFF_VIEW_DIRECTORY)
    with tenant_scope(school.id), pytest.raises(ForbiddenError):
        services.list_staff_directory(guardian_actor, now=NOW)
