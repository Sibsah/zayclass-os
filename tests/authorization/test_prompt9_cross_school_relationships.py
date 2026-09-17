"""Focused cross-School containment evidence for Prompt 9 relationships (LOW-3).

TEN-001  - a caller of School A receives not-found, never the School B object, for a representative set
           of Prompt 9 relationship targets.
TEN-002  - creating or mutating a row that would carry another School's reference fails before any row
           is written.

ADR-0003 permits the established defence: application scoping plus row-level security. Most Prompt 9
relationships are ordinary foreign keys - the deliberate composite same-School keys are reserved for staff
references - so containment comes from the caller's bound tenant making another School's row invisible,
not from a duplicate composite key on every relationship. These tests assert that representative service
paths refuse a related object from another School before a row can be written. They were added as evidence
rather than redesign, and they found no bypass needing a structural repair.
"""

from __future__ import annotations

from datetime import date
from uuid import UUID, uuid4

import pytest

from domains.academics import services as academics
from domains.academics.models import AcademicSession, ClassArm, SchoolClass
from domains.enrollment import services as enrollment
from domains.enrollment.models import Enrollment, Guardian, GuardianRelationship, Student
from platform_core.common.errors import NotFoundError
from tests.academics.support import academics_actor
from tests.enrollment.support import enrollment_actor
from tests.organization.support import NOW, make_school, tenant_scope

SESSION_NAME = "2026/2027"


def _structure(school_id: UUID) -> tuple[AcademicSession, SchoolClass, ClassArm]:
    """A session, class and arm of one school, created under that school's bound tenant."""
    session = AcademicSession.objects.create(
        school_id=school_id,
        name=SESSION_NAME,
        starts_on=date(2026, 9, 1),
        ends_on=date(2027, 7, 31),
    )
    school_class = SchoolClass.objects.create(school_id=school_id, name="Class One", order_index=1)
    arm = ClassArm.objects.create(school_id=school_id, school_class=school_class, name="A")
    return session, school_class, arm


def _student(school_id: UUID) -> Student:
    return Student.objects.create(
        school_id=school_id,
        admission_number=f"ADM-{uuid4().hex[:8]}",
        first_name="Ada",
        last_name="Okafor",
        date_of_birth=date(2013, 5, 1),
    )


def test_create_term_refuses_a_session_from_another_school(django_tx: None) -> None:
    """LOW-3: a conversation with another School's AcademicSession cannot create a Term here."""
    school_a = make_school(f"x-term-a-{uuid4().hex[:8]}")
    school_b = make_school(f"x-term-b-{uuid4().hex[:8]}")
    admin = academics_actor(school_a.id)
    with tenant_scope(school_b.id):
        session_b, _, _ = _structure(school_b.id)
    with tenant_scope(school_a.id), pytest.raises(NotFoundError):
        academics.create_term(
            admin,
            session_id=session_b.id,
            name="First Term",
            order_index=1,
            starts_on=date(2026, 9, 1),
            ends_on=date(2026, 12, 15),
            now=NOW,
        )


@pytest.mark.parametrize("foreign", ["session", "class", "arm"])
def test_enroll_student_refuses_a_foreign_placement_target(django_tx: None, foreign: str) -> None:
    """LOW-3: an Enrollment cannot name a Session, Class or Arm belonging to another School."""
    school_a = make_school(f"x-enroll-a-{uuid4().hex[:8]}")
    school_b = make_school(f"x-enroll-b-{uuid4().hex[:8]}")
    admin = enrollment_actor(school_a.id, ("enrollment.create_student",))
    with tenant_scope(school_a.id):
        session_a, class_a, arm_a = _structure(school_a.id)
        student_a = _student(school_a.id)
    with tenant_scope(school_b.id):
        session_b, class_b, arm_b = _structure(school_b.id)

    targets = {
        "session": {"session_id": session_b.id, "class_id": class_a.id, "arm_id": arm_a.id},
        "class": {"session_id": session_a.id, "class_id": class_b.id, "arm_id": arm_a.id},
        "arm": {"session_id": session_a.id, "class_id": class_a.id, "arm_id": arm_b.id},
    }[foreign]

    with tenant_scope(school_a.id):
        before = Enrollment.objects.count()
        with pytest.raises(NotFoundError):
            enrollment.enroll_student(
                admin,
                student_id=student_a.id,
                enrolled_on=date(2026, 9, 1),
                now=NOW,
                **targets,
            )
        assert Enrollment.objects.count() == before


def test_link_guardian_refuses_a_foreign_student_and_a_foreign_guardian(django_tx: None) -> None:
    """LOW-3: a GuardianRelationship cannot link across Schools in either direction."""
    school_a = make_school(f"x-guard-a-{uuid4().hex[:8]}")
    school_b = make_school(f"x-guard-b-{uuid4().hex[:8]}")
    admin = enrollment_actor(school_a.id, ("enrollment.manage_guardian_relationship",))
    with tenant_scope(school_a.id):
        student_a = _student(school_a.id)
        guardian_a = Guardian.objects.create(school_id=school_a.id, full_name="Parent A")
    with tenant_scope(school_b.id):
        student_b = _student(school_b.id)
        guardian_b = Guardian.objects.create(school_id=school_b.id, full_name="Parent B")

    with tenant_scope(school_a.id):
        with pytest.raises(NotFoundError):
            enrollment.link_guardian(
                admin,
                student_id=student_b.id,
                guardian_id=guardian_a.id,
                relationship="Mother",
                reason="cross-school student",
                now=NOW,
            )
        with pytest.raises(NotFoundError):
            enrollment.link_guardian(
                admin,
                student_id=student_a.id,
                guardian_id=guardian_b.id,
                relationship="Mother",
                reason="cross-school guardian",
                now=NOW,
            )
        assert GuardianRelationship.objects.count() == 0
