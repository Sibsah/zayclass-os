"""Focused evidence for the founder registration flow: Student identity plus academic placement.

The Owner registers a student in one screen. Underneath, identity and placement stay distinct: the
handlers compose canonical ``create_student`` with canonical ``enroll_student`` (an ``Enrollment`` per
session), exactly as the browser does. This module proves the composition the screen relies on, without
inventing a second enrollment path and without a ``Student.current_class``:

* a student can be registered and placed in the current session in one flow;
* the school's own class names are used verbatim;
* the arm is optional;
* a student may exist before placement, and a placement's target may be fixed and retried against the
  same student without creating a second one;
* a foreign school's session, class or arm cannot be named as a placement;
* history is session-aware: a later placement adds a row rather than overwriting an earlier one;
* enrollment keeps its canonical authorization, so a caller who may read students may not place one.
"""

from __future__ import annotations

from datetime import date
from uuid import UUID, uuid4

import pytest

from domains.academics import services as academics_services
from domains.enrollment import services
from domains.enrollment.models import Enrollment, Student
from platform_core.authorization.policies import Principal
from platform_core.common.errors import ForbiddenError, NotFoundError
from tests.academics.support import MANAGE_CLASS, MANAGE_SESSION_AND_TERM, academics_actor
from tests.enrollment.support import enrollment_actor
from tests.organization.support import NOW, make_school, tenant_scope

CREATE_STUDENT = "enrollment.create_student"
VIEW_STUDENT_PROFILE = "enrollment.view_student_profile"
REGISTRAR = (CREATE_STUDENT, VIEW_STUDENT_PROFILE)
READER = (VIEW_STUDENT_PROFILE,)

FIRST_SESSION = "2026/2027"
SECOND_SESSION = "2027/2028"
CLASS_NAME = "Butterfly Group"  # A school's own name: never a Nigerian phase or class literal.


def _structure(school_id: UUID) -> Principal:
    return academics_actor(school_id, (MANAGE_SESSION_AND_TERM, MANAGE_CLASS))


def _session(
    actor: Principal, name: str, *, starts_on: date, ends_on: date, current: bool = False
) -> object:
    return academics_services.create_session(
        actor,
        name=name,
        starts_on=starts_on,
        ends_on=ends_on,
        is_current=current,
        now=NOW,
    )


def _class_and_arm(actor: Principal, name: str = CLASS_NAME) -> tuple[object, object]:
    school_class = academics_services.create_class(
        actor, name=name, order_index=1, department_id=None, now=NOW
    )
    arm = academics_services.create_arm(actor, class_id=school_class.id, name="North", now=NOW)
    return school_class, arm


def _register(actor: Principal, *, admission: str = "") -> Student:
    """The identity half of the flow: create the student, no placement."""
    return services.create_student(
        actor,
        admission_number=admission or f"ADM-{uuid4().hex[:8]}",
        first_name="Ada",
        last_name="Okafor",
        date_of_birth=date(2014, 1, 1),
        now=NOW,
    )


def _enroll(
    actor: Principal,
    student: Student,
    *,
    session_id: UUID,
    class_id: UUID,
    arm_id: UUID | None = None,
    enrolled_on: date = date(2026, 9, 1),
) -> Enrollment:
    """The placement half of the flow: the canonical enrollment call the browser makes."""
    return services.enroll_student(
        actor,
        student_id=student.id,
        session_id=session_id,
        class_id=class_id,
        arm_id=arm_id,
        enrolled_on=enrolled_on,
        now=NOW,
    )


def test_register_creates_student_then_places_in_the_current_session(django_tx: None) -> None:
    school = make_school()
    registrar = enrollment_actor(school.id, REGISTRAR)
    structure = _structure(school.id)
    with tenant_scope(school.id):
        session = _session(
            structure,
            FIRST_SESSION,
            starts_on=date(2026, 9, 1),
            ends_on=date(2027, 7, 31),
            current=True,
        )
        school_class, _arm = _class_and_arm(structure)

        student = _register(registrar)
        placement = _enroll(registrar, student, session_id=session.id, class_id=school_class.id)

        assert placement.student_id == student.id
        assert placement.session_id == session.id
        assert placement.school_class_id == school_class.id
        assert placement.arm_id is None
        assert placement.status == Enrollment.Status.ACTIVE
        assert Enrollment.objects.filter(student_id=student.id).count() == 1


def test_the_schools_own_class_name_is_used_verbatim(django_tx: None) -> None:
    school = make_school()
    registrar = enrollment_actor(school.id, REGISTRAR)
    structure = _structure(school.id)
    with tenant_scope(school.id):
        session = _session(
            structure,
            FIRST_SESSION,
            starts_on=date(2026, 9, 1),
            ends_on=date(2027, 7, 31),
            current=True,
        )
        school_class, _arm = _class_and_arm(structure, name="Butterfly Group")
        student = _register(registrar)
        placement = _enroll(registrar, student, session_id=session.id, class_id=school_class.id)
        assert placement.school_class.name == "Butterfly Group"


def test_optional_arm_is_recorded_when_supplied_and_omitted_when_not(django_tx: None) -> None:
    school = make_school()
    registrar = enrollment_actor(school.id, REGISTRAR)
    structure = _structure(school.id)
    with tenant_scope(school.id):
        session = _session(
            structure,
            FIRST_SESSION,
            starts_on=date(2026, 9, 1),
            ends_on=date(2027, 7, 31),
            current=True,
        )
        school_class, arm = _class_and_arm(structure)

        placed_without_arm = _register(registrar)
        without = _enroll(
            registrar, placed_without_arm, session_id=session.id, class_id=school_class.id
        )
        assert without.arm_id is None

        placed_with_arm = _register(registrar)
        with_arm = _enroll(
            registrar,
            placed_with_arm,
            session_id=session.id,
            class_id=school_class.id,
            arm_id=arm.id,
        )
        assert with_arm.arm_id == arm.id


def test_a_student_may_exist_before_placement(django_tx: None) -> None:
    school = make_school()
    registrar = enrollment_actor(school.id, REGISTRAR)
    with tenant_scope(school.id):
        student = _register(registrar)
        assert student.status == Student.Status.ACTIVE
        assert Enrollment.objects.filter(student_id=student.id).count() == 0


def test_placement_lives_on_enrollment_and_never_on_the_student(django_tx: None) -> None:
    school = make_school()
    registrar = enrollment_actor(school.id, REGISTRAR)
    structure = _structure(school.id)
    with tenant_scope(school.id):
        session = _session(
            structure,
            FIRST_SESSION,
            starts_on=date(2026, 9, 1),
            ends_on=date(2027, 7, 31),
            current=True,
        )
        school_class, _arm = _class_and_arm(structure)
        student = _register(registrar)
        _enroll(registrar, student, session_id=session.id, class_id=school_class.id)
        # There is no stored current class on the student; placement is only the enrollment history.
        field_names = {field.name for field in Student._meta.get_fields()}
        assert "current_class" not in field_names
        assert not hasattr(student, "current_class")


def test_placement_does_not_overwrite_history_across_sessions(django_tx: None) -> None:
    school = make_school()
    registrar = enrollment_actor(school.id, REGISTRAR)
    structure = _structure(school.id)
    with tenant_scope(school.id):
        first = _session(
            structure,
            FIRST_SESSION,
            starts_on=date(2026, 9, 1),
            ends_on=date(2027, 7, 31),
            current=True,
        )
        first_class, _arm = _class_and_arm(structure, name="Primary 1")
        student = _register(registrar)
        early = _enroll(registrar, student, session_id=first.id, class_id=first_class.id)

        second = _session(
            structure, SECOND_SESSION, starts_on=date(2027, 9, 1), ends_on=date(2028, 7, 31)
        )
        second_class = academics_services.create_class(
            structure, name="Primary 2", order_index=2, department_id=None, now=NOW
        )
        later = _enroll(
            registrar,
            student,
            session_id=second.id,
            class_id=second_class.id,
            enrolled_on=date(2027, 9, 1),
        )

        assert early.id != later.id
        early.refresh_from_db()
        assert early.status == Enrollment.Status.ACTIVE
        assert early.school_class.name == "Primary 1"
        assert later.school_class.name == "Primary 2"
        assert Enrollment.objects.filter(student_id=student.id).count() == 2


def test_a_foreign_schools_placement_targets_are_refused(django_tx: None) -> None:
    school_a = make_school()
    school_b = make_school()
    registrar_a = enrollment_actor(school_a.id, REGISTRAR)
    structure_a = _structure(school_a.id)
    structure_b = _structure(school_b.id)

    with tenant_scope(school_b.id):
        foreign_session = _session(
            structure_b,
            "B-Session",
            starts_on=date(2026, 9, 1),
            ends_on=date(2027, 7, 31),
            current=True,
        )
        foreign_class, foreign_arm = _class_and_arm(structure_b, name="B-Class")

    with tenant_scope(school_a.id):
        valid_session = _session(
            structure_a,
            FIRST_SESSION,
            starts_on=date(2026, 9, 1),
            ends_on=date(2027, 7, 31),
            current=True,
        )
        valid_class, _arm = _class_and_arm(structure_a)
        student = _register(registrar_a)

        with pytest.raises(NotFoundError):
            _enroll(
                registrar_a,
                student,
                session_id=foreign_session.id,
                class_id=valid_class.id,
            )
        with pytest.raises(NotFoundError):
            _enroll(
                registrar_a,
                student,
                session_id=valid_session.id,
                class_id=foreign_class.id,
            )
        with pytest.raises(NotFoundError):
            _enroll(
                registrar_a,
                student,
                session_id=valid_session.id,
                class_id=valid_class.id,
                arm_id=foreign_arm.id,
            )
        assert Enrollment.objects.filter(student_id=student.id).count() == 0


def test_a_failed_placement_can_be_retried_on_the_same_student(django_tx: None) -> None:
    school = make_school()
    registrar = enrollment_actor(school.id, REGISTRAR)
    structure = _structure(school.id)
    with tenant_scope(school.id):
        session = _session(
            structure,
            FIRST_SESSION,
            starts_on=date(2026, 9, 1),
            ends_on=date(2027, 7, 31),
            current=True,
        )
        school_class, _arm = _class_and_arm(structure)
        student = _register(registrar)

        # The first placement attempt names a target that does not exist and is refused.
        with pytest.raises(NotFoundError):
            _enroll(registrar, student, session_id=session.id, class_id=uuid4())
        # The failure does not remove or duplicate the student: the retry targets the same record.
        assert Student.objects.filter(id=student.id).count() == 1

        _enroll(registrar, student, session_id=session.id, class_id=school_class.id)
        assert Student.objects.filter(id=student.id).count() == 1
        assert Enrollment.objects.filter(student_id=student.id).count() == 1


def test_enrollment_keeps_its_canonical_authorization(django_tx: None) -> None:
    school = make_school()
    registrar = enrollment_actor(school.id, REGISTRAR)
    reader = enrollment_actor(school.id, READER)
    structure = _structure(school.id)
    with tenant_scope(school.id):
        session = _session(
            structure,
            FIRST_SESSION,
            starts_on=date(2026, 9, 1),
            ends_on=date(2027, 7, 31),
            current=True,
        )
        school_class, _arm = _class_and_arm(structure)
        student = _register(registrar)
        with pytest.raises(ForbiddenError):
            _enroll(reader, student, session_id=session.id, class_id=school_class.id)
        assert Enrollment.objects.filter(student_id=student.id).count() == 0
