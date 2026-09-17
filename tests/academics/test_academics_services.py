"""Unit and integration behaviour for the ``academics`` foundation domain (STG-003 stage 3).

These are the domain's own suites. They run against real PostgreSQL as the runtime application role,
inside the ``django_tx`` transaction that is always rolled back, and every call goes through the real
policy layer: an actor is an active staff membership plus a school-owned role carrying exactly the
codenames the service demands.

The database invariants the services translate are the ones ``docs/testing/INTEGRITY_TEST_REGISTER.md``
names - INT-108 (the declared unique constraints exist and hold), INT-109 (the committed ERD matches the
schema; these tests exercise the constraints rather than re-introspect it), and INT-111 (a foreign key is
a reference, not a write permission). ``tests/integrity`` owns the schema introspection; the register
obligations are cited here where the test genuinely exercises the invariant.
"""

from __future__ import annotations

from datetime import date
from uuid import uuid4

import pytest
from django.db import IntegrityError, transaction  # type: ignore[import-untyped]

from domains.academics import services
from domains.academics.models import (
    AcademicSession,
    ClassTeacherAssignment,
    SubjectClassAssignment,
    TeacherAssignment,
    Term,
)
from domains.enrollment.models import Enrollment, Student
from platform_core.common.errors import ConflictError, NotFoundError
from tests.academics.support import (
    ASSIGN_TEACHER,
    MANAGE_CLASS,
    MANAGE_DEPARTMENT,
    MANAGE_SESSION_AND_TERM,
    MANAGE_SUBJECT,
    VIEW,
    academics_actor,
)
from tests.enrollment.support import seed_staff_profile
from tests.organization.support import NOW, make_school, tenant_scope

SESSION_ONE = date(2026, 9, 1)
SESSION_ONE_END = date(2027, 7, 31)
SESSION_TWO = date(2027, 9, 1)
SESSION_TWO_END = date(2028, 7, 31)
ENROLLED_ON = date(2026, 9, 1)


def test_department_lifecycle_and_name_reuse(django_tx: None) -> None:
    """Department create/read/update/retire and the partial name-uniqueness (INT-108)."""
    school = make_school(f"dep-{uuid4().hex[:8]}")
    actor = academics_actor(school.id, (MANAGE_DEPARTMENT, VIEW))

    with tenant_scope(school.id):
        science = services.create_department(actor, name="  Science  ", now=NOW)
        assert science.name == "Science"
        with pytest.raises(ConflictError):
            services.create_department(actor, name="Science", now=NOW)

        renamed = services.update_department(
            actor, department_id=science.id, name="Sciences", now=NOW
        )
        assert renamed.name == "Sciences"

        services.archive_department(actor, department_id=science.id, now=NOW)
        assert services.overview(actor, now=NOW).departments == []

        replacement = services.create_department(actor, name="Sciences", now=NOW)
        assert replacement.id != science.id
        live = services.overview(actor, now=NOW).departments
        assert [department.id for department in live] == [replacement.id]


def test_session_lifecycle_and_single_current_invariant(django_tx: None) -> None:
    """One live current session per school, enforced by the database partial unique index (INT-108).

    Two sequential "make current" operations must leave exactly one current row; the direct insert of a
    second current row is refused by PostgreSQL, which is what makes the invariant hold under
    concurrency rather than only along the service's happy path.
    """
    school = make_school(f"ses-{uuid4().hex[:8]}")
    actor = academics_actor(school.id, (MANAGE_SESSION_AND_TERM, VIEW))

    with tenant_scope(school.id):
        first = services.create_session(
            actor,
            name="2026/2027",
            starts_on=SESSION_ONE,
            ends_on=SESSION_ONE_END,
            now=NOW,
        )
        second = services.create_session(
            actor,
            name="2027/2028",
            starts_on=SESSION_TWO,
            ends_on=SESSION_TWO_END,
            now=NOW,
        )
        services.set_current_session(actor, session_id=first.id, now=NOW)
        assert [s.id for s in AcademicSession.objects.filter(is_current=True)] == [first.id]

        services.set_current_session(actor, session_id=second.id, now=NOW)
        assert [s.id for s in AcademicSession.objects.filter(is_current=True)] == [second.id]

        with pytest.raises(ConflictError):
            services.create_session(
                actor,
                name="2026/2027",
                starts_on=date(2029, 9, 1),
                ends_on=date(2030, 7, 31),
                now=NOW,
            )
        with pytest.raises(ConflictError):
            services.create_session(
                actor,
                name="Backwards",
                starts_on=date(2030, 1, 1),
                ends_on=date(2029, 1, 1),
                now=NOW,
            )

        renamed = services.update_session(
            actor, session_id=first.id, name="2026/2027 (revised)", now=NOW
        )
        assert renamed.name == "2026/2027 (revised)"

        with pytest.raises(ConflictError):
            services.archive_session(actor, session_id=second.id, now=NOW)
        services.archive_session(actor, session_id=first.id, now=NOW)
        with pytest.raises(ConflictError):
            services.set_current_session(actor, session_id=first.id, now=NOW)

        with pytest.raises(IntegrityError), transaction.atomic():
            AcademicSession.objects.create(
                school_id=school.id,
                name="Rogue current",
                starts_on=date(2029, 9, 1),
                ends_on=date(2030, 7, 31),
                is_current=True,
            )


def test_term_no_overlap_refused_by_the_database(django_tx: None) -> None:
    """Overlapping terms inside a session are refused, and archiving frees the range (INT-108).

    Non-overlap is a GiST exclusion constraint, not an application query, so the direct model insert
    also fails: the database is the guarantee, not the service's pre-check.
    """
    school = make_school(f"term-{uuid4().hex[:8]}")
    actor = academics_actor(school.id, (MANAGE_SESSION_AND_TERM, VIEW))

    with tenant_scope(school.id):
        session = services.create_session(
            actor,
            name="2026/2027",
            starts_on=SESSION_ONE,
            ends_on=SESSION_ONE_END,
            now=NOW,
        )
        first = services.create_term(
            actor,
            session_id=session.id,
            name="First",
            order_index=1,
            starts_on=date(2026, 9, 1),
            ends_on=date(2026, 12, 15),
            now=NOW,
        )
        with pytest.raises(ConflictError):
            services.create_term(
                actor,
                session_id=session.id,
                name="Overlapping",
                order_index=2,
                starts_on=date(2026, 10, 1),
                ends_on=date(2026, 12, 31),
                now=NOW,
            )

        second = services.create_term(
            actor,
            session_id=session.id,
            name="Second",
            order_index=2,
            starts_on=date(2027, 1, 5),
            ends_on=date(2027, 4, 1),
            now=NOW,
        )
        with pytest.raises(ConflictError):
            services.create_term(
                actor,
                session_id=session.id,
                name="Duplicate order",
                order_index=2,
                starts_on=date(2027, 4, 2),
                ends_on=date(2027, 6, 1),
                now=NOW,
            )

        revised = services.update_term(actor, term_id=first.id, name="First (revised)", now=NOW)
        assert revised.name == "First (revised)"
        assert [term.id for term in services.list_terms(actor, session_id=session.id, now=NOW)] == [
            first.id,
            second.id,
        ]

        services.archive_term(actor, term_id=first.id, now=NOW)
        replacement = services.create_term(
            actor,
            session_id=session.id,
            name="First replacement",
            order_index=1,
            starts_on=date(2026, 9, 10),
            ends_on=date(2026, 12, 10),
            now=NOW,
        )
        assert replacement.id != first.id

        with pytest.raises(IntegrityError), transaction.atomic():
            Term.objects.create(
                school_id=school.id,
                session=session,
                name="Rogue overlap",
                order_index=3,
                starts_on=date(2027, 3, 1),
                ends_on=date(2027, 3, 31),
            )


def test_class_arm_and_progression_lifecycle(django_tx: None) -> None:
    """Class, arm and progression create/update/retire, plus progression resolution semantics."""
    school = make_school(f"cls-{uuid4().hex[:8]}")
    actor = academics_actor(school.id, (MANAGE_CLASS, VIEW))

    with tenant_scope(school.id):
        lower = services.create_class(
            actor, name="Lower", order_index=1, department_id=None, now=NOW
        )
        upper = services.create_class(
            actor, name="Upper", order_index=2, department_id=None, now=NOW
        )
        with pytest.raises(ConflictError):
            services.create_class(actor, name="Lower", order_index=3, department_id=None, now=NOW)

        arm = services.create_arm(actor, class_id=lower.id, name="A", now=NOW)
        other_arm = services.create_arm(actor, class_id=upper.id, name="A", now=NOW)
        assert arm.id != other_arm.id
        with pytest.raises(ConflictError):
            services.create_arm(actor, class_id=lower.id, name="A", now=NOW)

        renamed_arm = services.update_arm(actor, arm_id=arm.id, name="Gold", now=NOW)
        assert renamed_arm.name == "Gold"
        services.archive_arm(actor, arm_id=arm.id, now=NOW)
        replacement_arm = services.create_arm(actor, class_id=lower.id, name="Gold", now=NOW)
        assert replacement_arm.id != arm.id

        edge = services.create_progression(
            actor, from_class_id=lower.id, to_class_id=upper.id, now=NOW
        )
        assert services.resolve_progression_target(from_class_id=lower.id) == upper.id
        assert services.resolve_progression_target(from_class_id=upper.id) is None

        with pytest.raises(ConflictError):
            services.create_progression(
                actor, from_class_id=lower.id, to_class_id=upper.id, now=NOW
            )
        with pytest.raises(ConflictError):
            services.create_progression(
                actor, from_class_id=upper.id, to_class_id=upper.id, now=NOW
            )

        graduating = services.create_progression(
            actor, from_class_id=upper.id, to_class_id=None, now=NOW
        )
        assert services.resolve_progression_target(from_class_id=upper.id) is None

        services.update_progression(
            actor, progression_id=edge.id, to_class_id=None, clear_target=True, now=NOW
        )
        assert services.resolve_progression_target(from_class_id=lower.id) is None
        services.archive_progression(actor, progression_id=edge.id, now=NOW)
        services.archive_progression(actor, progression_id=graduating.id, now=NOW)

        renamed_class = services.update_class(actor, class_id=lower.id, name="Lower II", now=NOW)
        assert renamed_class.name == "Lower II"
        services.archive_class(actor, class_id=lower.id, now=NOW)
        replacement_class = services.create_class(
            actor, name="Lower II", order_index=3, department_id=None, now=NOW
        )
        assert replacement_class.id != lower.id
        live_ids = {school_class.id for school_class in services.overview(actor, now=NOW).classes}
        assert live_ids == {upper.id, replacement_class.id}


def test_subject_and_offering_uniqueness(django_tx: None) -> None:
    """Subjects are unique by name and code; an offering is unique per subject/class/arm/session.

    The NULL-arm whole-class offering is covered by ``nulls_distinct=False``, so the database treats two
    whole-class offerings as a duplicate rather than as two distinct NULL arms.
    """
    school = make_school(f"sub-{uuid4().hex[:8]}")
    structure = academics_actor(school.id, (MANAGE_SESSION_AND_TERM, MANAGE_CLASS))
    subject_actor = academics_actor(school.id, (MANAGE_SUBJECT, VIEW))

    with tenant_scope(school.id):
        session = services.create_session(
            structure,
            name="2026/2027",
            starts_on=SESSION_ONE,
            ends_on=SESSION_ONE_END,
            now=NOW,
        )
        school_class = services.create_class(
            structure, name="Class 1", order_index=1, department_id=None, now=NOW
        )
        other_class = services.create_class(
            structure, name="Class 2", order_index=2, department_id=None, now=NOW
        )
        arm = services.create_arm(structure, class_id=school_class.id, name="A", now=NOW)
        foreign_arm = services.create_arm(structure, class_id=other_class.id, name="A", now=NOW)

        maths = services.create_subject(subject_actor, name="Mathematics", code="MTH", now=NOW)
        with pytest.raises(ConflictError):
            services.create_subject(subject_actor, name="Mathematics", code="MAT2", now=NOW)
        with pytest.raises(ConflictError):
            services.create_subject(subject_actor, name="Further Mathematics", code="MTH", now=NOW)
        updated = services.update_subject(subject_actor, subject_id=maths.id, code="MAT", now=NOW)
        assert updated.code == "MAT"

        whole_class = services.create_offering(
            subject_actor,
            subject_id=maths.id,
            class_id=school_class.id,
            arm_id=None,
            session_id=session.id,
            now=NOW,
        )
        with pytest.raises(ConflictError):
            services.create_offering(
                subject_actor,
                subject_id=maths.id,
                class_id=school_class.id,
                arm_id=None,
                session_id=session.id,
                now=NOW,
            )
        with_arm = services.create_offering(
            subject_actor,
            subject_id=maths.id,
            class_id=school_class.id,
            arm_id=arm.id,
            session_id=session.id,
            now=NOW,
        )
        with pytest.raises(ConflictError):
            services.create_offering(
                subject_actor,
                subject_id=maths.id,
                class_id=school_class.id,
                arm_id=arm.id,
                session_id=session.id,
                now=NOW,
            )
        with pytest.raises(ConflictError):
            services.create_offering(
                subject_actor,
                subject_id=maths.id,
                class_id=school_class.id,
                arm_id=foreign_arm.id,
                session_id=session.id,
                now=NOW,
            )

        with pytest.raises(IntegrityError), transaction.atomic():
            SubjectClassAssignment.objects.create(
                school_id=school.id,
                subject=maths,
                school_class=school_class,
                arm=None,
                session=session,
            )

        services.archive_offering(subject_actor, offering_id=whole_class.id, now=NOW)
        replacement = services.create_offering(
            subject_actor,
            subject_id=maths.id,
            class_id=school_class.id,
            arm_id=None,
            session_id=session.id,
            now=NOW,
        )
        assert replacement.id != whole_class.id
        live = services.list_offerings(subject_actor, session_id=session.id, now=NOW)
        assert {offering.id for offering in live} == {with_arm.id, replacement.id}

        services.archive_subject(subject_actor, subject_id=maths.id, now=NOW)
        with pytest.raises(NotFoundError):
            services.create_offering(
                subject_actor,
                subject_id=maths.id,
                class_id=school_class.id,
                arm_id=arm.id,
                session_id=session.id,
                now=NOW,
            )
        with pytest.raises(NotFoundError):
            services.create_offering(
                subject_actor,
                subject_id=maths.id,
                class_id=school_class.id,
                arm_id=None,
                session_id=uuid4(),
                now=NOW,
            )


def test_teacher_assignment_is_same_school_and_revocable(django_tx: None) -> None:
    """INT-111: the staff composite foreign key keeps an assignment's staff in the same school.

    A revoked assignment stops counting as active, so the same staff/offering/term triple can be
    assigned again while the original row and its attribution survive.
    """
    school_a = make_school(f"ta-a-{uuid4().hex[:8]}")
    structure_a = academics_actor(
        school_a.id, (MANAGE_SESSION_AND_TERM, MANAGE_CLASS, MANAGE_SUBJECT)
    )
    assign_a = academics_actor(school_a.id, (ASSIGN_TEACHER, VIEW))
    staff_a = seed_staff_profile(school_a.id, actor=assign_a)

    with tenant_scope(school_a.id):
        session = services.create_session(
            structure_a,
            name="2026/2027",
            starts_on=SESSION_ONE,
            ends_on=SESSION_ONE_END,
            now=NOW,
        )
        school_class = services.create_class(
            structure_a, name="Class 1", order_index=1, department_id=None, now=NOW
        )
        subject = services.create_subject(structure_a, name="Mathematics", code="MTH", now=NOW)
        offering = services.create_offering(
            structure_a,
            subject_id=subject.id,
            class_id=school_class.id,
            arm_id=None,
            session_id=session.id,
            now=NOW,
        )

        first = services.assign_teacher(
            assign_a, staff_id=staff_a.id, offering_id=offering.id, term_id=None, now=NOW
        )
        with pytest.raises(ConflictError):
            services.assign_teacher(
                assign_a, staff_id=staff_a.id, offering_id=offering.id, term_id=None, now=NOW
            )
        revoked = services.revoke_teacher_assignment(
            assign_a, assignment_id=first.id, reason="left the department", now=NOW
        )
        assert revoked.revoked_at == NOW

        second = services.assign_teacher(
            assign_a, staff_id=staff_a.id, offering_id=offering.id, term_id=None, now=NOW
        )
        assert second.id != first.id
        assert [
            assignment.id
            for assignment in services.list_teacher_assignments(
                assign_a, session_id=session.id, now=NOW
            )
        ] == [second.id]

        other_session = services.create_session(
            structure_a,
            name="2027/2028",
            starts_on=SESSION_TWO,
            ends_on=SESSION_TWO_END,
            now=NOW,
        )
        foreign_term = services.create_term(
            structure_a,
            session_id=other_session.id,
            name="First",
            order_index=1,
            starts_on=date(2027, 9, 1),
            ends_on=date(2027, 12, 15),
            now=NOW,
        )
        with pytest.raises(ConflictError):
            services.assign_teacher(
                assign_a,
                staff_id=staff_a.id,
                offering_id=offering.id,
                term_id=foreign_term.id,
                now=NOW,
            )

        assert TeacherAssignment.objects.filter(id=first.id).exists()
        assert TeacherAssignment.objects.filter(id=first.id, revoked_at__isnull=False).count() == 1

    school_b = make_school(f"ta-b-{uuid4().hex[:8]}")
    structure_b = academics_actor(
        school_b.id, (MANAGE_SESSION_AND_TERM, MANAGE_CLASS, MANAGE_SUBJECT)
    )
    assign_b = academics_actor(school_b.id, (ASSIGN_TEACHER,))

    with tenant_scope(school_b.id):
        session_b = services.create_session(
            structure_b,
            name="2026/2027",
            starts_on=SESSION_ONE,
            ends_on=SESSION_ONE_END,
            now=NOW,
        )
        class_b = services.create_class(
            structure_b, name="Class 1", order_index=1, department_id=None, now=NOW
        )
        subject_b = services.create_subject(structure_b, name="Mathematics", code="MTH", now=NOW)
        offering_b = services.create_offering(
            structure_b,
            subject_id=subject_b.id,
            class_id=class_b.id,
            arm_id=None,
            session_id=session_b.id,
            now=NOW,
        )
        with pytest.raises(ConflictError):
            services.assign_teacher(
                assign_b, staff_id=staff_a.id, offering_id=offering_b.id, term_id=None, now=NOW
            )


def test_class_teacher_assignment_lifecycle(django_tx: None) -> None:
    """Class supervision is separate from teaching, and is ended by revocation rather than deletion."""
    school = make_school(f"cta-{uuid4().hex[:8]}")
    structure = academics_actor(school.id, (MANAGE_SESSION_AND_TERM, MANAGE_CLASS))
    assign = academics_actor(school.id, (ASSIGN_TEACHER, VIEW))
    staff = seed_staff_profile(school.id, actor=assign)

    with tenant_scope(school.id):
        session = services.create_session(
            structure,
            name="2026/2027",
            starts_on=SESSION_ONE,
            ends_on=SESSION_ONE_END,
            now=NOW,
        )
        school_class = services.create_class(
            structure, name="Class 1", order_index=1, department_id=None, now=NOW
        )
        other_class = services.create_class(
            structure, name="Class 2", order_index=2, department_id=None, now=NOW
        )
        arm = services.create_arm(structure, class_id=school_class.id, name="A", now=NOW)
        foreign_arm = services.create_arm(structure, class_id=other_class.id, name="A", now=NOW)

        first = services.assign_class_teacher(
            assign,
            staff_id=staff.id,
            class_id=school_class.id,
            arm_id=arm.id,
            session_id=session.id,
            now=NOW,
        )
        with pytest.raises(ConflictError):
            services.assign_class_teacher(
                assign,
                staff_id=staff.id,
                class_id=school_class.id,
                arm_id=arm.id,
                session_id=session.id,
                now=NOW,
            )
        with pytest.raises(ConflictError):
            services.assign_class_teacher(
                assign,
                staff_id=staff.id,
                class_id=school_class.id,
                arm_id=foreign_arm.id,
                session_id=session.id,
                now=NOW,
            )

        revoked = services.revoke_class_teacher_assignment(
            assign, assignment_id=first.id, reason="reassigned", now=NOW
        )
        assert revoked.revoked_at == NOW
        assert ClassTeacherAssignment.objects.filter(id=first.id).exists()

        second = services.assign_class_teacher(
            assign,
            staff_id=staff.id,
            class_id=school_class.id,
            arm_id=arm.id,
            session_id=session.id,
            now=NOW,
        )
        assert second.id != first.id


def test_structure_updates_do_not_rewrite_history(django_tx: None) -> None:
    """INT-111 / ACADEMIC DATA MODEL: changing a class or session never moves a historical placement.

    A placement and an assignment name the rows they were created with. Renaming or archiving the
    configuration they reference leaves the historical foreign keys byte-identical.
    """
    school = make_school(f"hist-{uuid4().hex[:8]}")
    structure = academics_actor(school.id, (MANAGE_SESSION_AND_TERM, MANAGE_CLASS, MANAGE_SUBJECT))
    assign = academics_actor(school.id, (ASSIGN_TEACHER,))
    staff = seed_staff_profile(school.id, actor=assign)

    with tenant_scope(school.id):
        session = services.create_session(
            structure,
            name="2026/2027",
            starts_on=SESSION_ONE,
            ends_on=SESSION_ONE_END,
            now=NOW,
        )
        school_class = services.create_class(
            structure, name="JSS 1", order_index=1, department_id=None, now=NOW
        )
        arm = services.create_arm(structure, class_id=school_class.id, name="A", now=NOW)
        subject = services.create_subject(structure, name="Mathematics", code="MTH", now=NOW)
        offering = services.create_offering(
            structure,
            subject_id=subject.id,
            class_id=school_class.id,
            arm_id=arm.id,
            session_id=session.id,
            now=NOW,
        )
        assignment = services.assign_teacher(
            assign, staff_id=staff.id, offering_id=offering.id, term_id=None, now=NOW
        )

        student = Student.objects.create(
            school_id=school.id,
            admission_number=f"ADM-{uuid4().hex[:8]}",
            first_name="Ada",
            last_name="Okafor",
            date_of_birth=date(2013, 5, 1),
        )
        enrollment = Enrollment.objects.create(
            school_id=school.id,
            student=student,
            session=session,
            school_class=school_class,
            arm=arm,
            status=Enrollment.Status.ACTIVE,
            enrolled_on=ENROLLED_ON,
        )

        services.update_class(structure, class_id=school_class.id, name="JSS 1 (renamed)", now=NOW)
        services.update_subject(structure, subject_id=subject.id, name="Maths", now=NOW)
        services.update_session(
            structure, session_id=session.id, name="2026/2027 (renamed)", now=NOW
        )
        services.archive_class(structure, class_id=school_class.id, now=NOW)

        enrollment.refresh_from_db()
        assert enrollment.student_id == student.id
        assert enrollment.session_id == session.id
        assert enrollment.school_class_id == school_class.id
        assert enrollment.arm_id == arm.id
        assert enrollment.status == Enrollment.Status.ACTIVE

        persisted = TeacherAssignment.objects.get(id=assignment.id)
        assert persisted.subject_class_assignment_id == offering.id
        assert persisted.staff_id == staff.id
        assert persisted.revoked_at is None
