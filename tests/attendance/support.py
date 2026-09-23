"""Shared helpers for the attendance-domain suites.

Built on the reused organization/enrollment helpers rather than a copy: an actor is an active staff
membership plus a school-owned role carrying exactly the codenames the service demands, so a passing test
is a real policy pass. ``seed_*`` helpers write rows under a bound tenant scope; they are called at the
top level and never nested inside another ``tenant_scope``, because that helper clears the
row-level-security GUC on exit.
"""

from __future__ import annotations

from datetime import date
from uuid import UUID, uuid4

from domains.academics.models import AcademicSession, SchoolClass
from domains.enrollment.models import Enrollment, Student, StudentCard
from platform_core.authorization.policies import Principal
from tests.enrollment.support import enrollment_actor
from tests.organization.support import NOW, tenant_scope

ENROLLED_ON = date(2026, 9, 1)


def attendance_actor(school_id: UUID, codenames: tuple[str, ...]) -> Principal:
    """A tenant staff principal holding exactly ``codenames`` in ``school_id``."""
    return enrollment_actor(school_id, codenames)


def seed_session(
    school_id: UUID,
    *,
    name: str = "2026/2027",
    current: bool = True,
    starts_on: date = date(2026, 9, 1),
    ends_on: date = date(2027, 7, 31),
) -> AcademicSession:
    with tenant_scope(school_id):
        return AcademicSession.objects.create(
            school_id=school_id,
            name=name,
            starts_on=starts_on,
            ends_on=ends_on,
            is_current=current,
        )


def seed_class(school_id: UUID, *, name: str = "Class One", order_index: int = 1) -> SchoolClass:
    with tenant_scope(school_id):
        return SchoolClass.objects.create(school_id=school_id, name=name, order_index=order_index)


def seed_placed_student(
    school_id: UUID,
    session: AcademicSession,
    school_class: SchoolClass,
    *,
    first_name: str = "Ada",
    last_name: str = "Okafor",
    admission_number: str | None = None,
) -> tuple[Student, Enrollment]:
    """A live student with one active placement in the current session."""
    with tenant_scope(school_id):
        student = Student.objects.create(
            school_id=school_id,
            admission_number=admission_number or f"ADM-{uuid4().hex[:8]}",
            first_name=first_name,
            last_name=last_name,
            date_of_birth=date(2013, 5, 1),
        )
        enrollment = Enrollment.objects.create(
            school_id=school_id,
            student=student,
            session=session,
            school_class=school_class,
            status=Enrollment.Status.ACTIVE,
            enrolled_on=ENROLLED_ON,
        )
        return student, enrollment


def seed_card(
    school_id: UUID, student: Student, *, status: str = StudentCard.Status.ACTIVE
) -> StudentCard:
    with tenant_scope(school_id):
        return StudentCard.objects.create(
            school_id=school_id, student=student, status=status, issued_at=NOW
        )
