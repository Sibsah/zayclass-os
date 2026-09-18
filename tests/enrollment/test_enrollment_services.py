"""Unit and integration behaviour for the ``enrollment`` foundation domain (STG-003 stage 3).

The ``django_tx`` fixture supplies the real schema and rolls every test back; ``tenant_scope`` binds the
request context and the row-level-security GUC, so every service call runs as the runtime application
role and no policy is mocked. Actors are built from the reused organization helpers.

The register obligations cited where the test genuinely exercises the invariant are INT-108 (declared
unique constraints exist and hold), INT-109 (the committed ERD matches the schema - exercised through the
constraints, while ``tests/integrity`` owns the introspection) and INT-111 (a foreign key is a reference,
not a write permission; the staff-profile membership key is the structural half of PRM-068).
"""

from __future__ import annotations

import inspect
from dataclasses import dataclass
from datetime import date
from uuid import UUID, uuid4

import pytest
from django.db import IntegrityError, transaction  # type: ignore[import-untyped]

from domains.academics import services as academics_services
from domains.academics.models import AcademicSession, ClassArm, SchoolClass
from domains.enrollment import services
from domains.enrollment.models import (
    Enrollment,
    GuardianRelationship,
    PromotionRecord,
    Student,
)
from platform_core.authorization.policies import Principal
from platform_core.common.errors import ConflictError, ForbiddenError, NotFoundError
from platform_core.identity.models import SchoolMembership
from tests.academics.support import (
    ASSIGN_TEACHER,
    MANAGE_CLASS,
    MANAGE_SESSION_AND_TERM,
    academics_actor,
)
from tests.enrollment.support import (
    enrollment_actor,
    make_membership,
    seed_staff_profile,
)
from tests.organization.support import (
    NOW,
    make_school,
    make_user,
    member,
    tenant_actor,
    tenant_scope,
)

CREATE_STUDENT = "enrollment.create_student"
EDIT_STUDENT = "enrollment.edit_student"
MANAGE_RELATIONSHIP = "enrollment.manage_guardian_relationship"
WITHDRAW_STUDENT = "enrollment.withdraw_student"
PROMOTE_STUDENTS = "enrollment.promote_students"
VIEW_LIST = "enrollment.view_student_list"
VIEW_STUDENT_PROFILE = "enrollment.view_student_profile"
VIEW_ALUMNI = "enrollment.view_alumni"

FIRST_SESSION_START = date(2026, 9, 1)
FIRST_SESSION_END = date(2027, 7, 31)
SECOND_SESSION_START = date(2027, 9, 1)
SECOND_SESSION_END = date(2028, 7, 31)
ENROLLED_ON = date(2026, 9, 1)


@dataclass(frozen=True, slots=True)
class Ladder:
    """A two-session, three-class structure with a live ``lower -> upper`` progression edge."""

    first_session: AcademicSession
    second_session: AcademicSession
    lower: SchoolClass
    upper: SchoolClass
    third: SchoolClass
    arm: ClassArm


def _seed_ladder(structure: Principal) -> Ladder:
    """Build the ladder with a bound tenant; ``structure`` holds the session and class codenames."""
    first_session = academics_services.create_session(
        structure,
        name="2026/2027",
        starts_on=FIRST_SESSION_START,
        ends_on=FIRST_SESSION_END,
        now=NOW,
    )
    second_session = academics_services.create_session(
        structure,
        name="2027/2028",
        starts_on=SECOND_SESSION_START,
        ends_on=SECOND_SESSION_END,
        now=NOW,
    )
    lower = academics_services.create_class(
        structure, name="JSS 1", order_index=1, department_id=None, now=NOW
    )
    upper = academics_services.create_class(
        structure, name="JSS 2", order_index=2, department_id=None, now=NOW
    )
    third = academics_services.create_class(
        structure, name="JSS 3", order_index=3, department_id=None, now=NOW
    )
    arm = academics_services.create_arm(structure, class_id=lower.id, name="A", now=NOW)
    academics_services.create_progression(
        structure, from_class_id=lower.id, to_class_id=upper.id, now=NOW
    )
    return Ladder(first_session, second_session, lower, upper, third, arm)


def _student(actor: Principal, *, admission: str) -> Student:
    return services.create_student(
        actor,
        admission_number=admission,
        first_name="Ada",
        last_name="Okafor",
        date_of_birth=date(2013, 5, 1),
        now=NOW,
    )


def test_student_create_update_and_duplicate_admission_number(django_tx: None) -> None:
    """Student create/read/update and the tenant-local admission-number uniqueness."""
    school = make_school(f"stu-{uuid4().hex[:8]}")
    actor = enrollment_actor(school.id, (CREATE_STUDENT, EDIT_STUDENT, VIEW_LIST))

    with tenant_scope(school.id):
        student = _student(actor, admission=f"ADM-{uuid4().hex[:8]}")
        with pytest.raises(ConflictError):
            services.create_student(
                actor,
                admission_number=student.admission_number,
                first_name="Other",
                last_name="Child",
                date_of_birth=date(2014, 1, 1),
                now=NOW,
            )

        updated = services.update_student(
            actor,
            student_id=student.id,
            first_name="Adaeze",
            last_name="Okafor",
            date_of_birth=date(2013, 6, 1),
            now=NOW,
        )
        assert (updated.first_name, updated.status) == ("Adaeze", student.status)

        listed = services.list_students(actor, now=NOW)
        assert [row.id for row in listed] == [student.id]


def test_ordinary_student_update_cannot_set_derived_status(django_tx: None) -> None:
    """LOW-2: Student.status is derived by the enrollment lifecycle, never by a generic profile patch."""
    school = make_school(f"stu-status-{uuid4().hex[:8]}")
    actor = enrollment_actor(school.id, (CREATE_STUDENT, EDIT_STUDENT, VIEW_LIST))

    with tenant_scope(school.id):
        student = _student(actor, admission=f"ADM-{uuid4().hex[:8]}")
        assert student.status == Student.Status.ACTIVE

        updated = services.update_student(
            actor, student_id=student.id, first_name="Renamed", now=NOW
        )
        assert updated.status == Student.Status.ACTIVE
        assert Student.objects.get(id=student.id).status == Student.Status.ACTIVE

    # The public service does not accept the field at all, and the public API schema does not expose it,
    # so no ordinary People update can desynchronise status from the enrollment history.
    assert "status" not in inspect.signature(services.update_student).parameters
    from api.v1.endpoints.enrollment import StudentUpdateIn

    assert "status" not in StudentUpdateIn.model_fields


def test_guardian_relationship_lifecycle_is_non_destructive(django_tx: None) -> None:
    """A guardian gains no access until a relationship links them, and ending it never deletes the link."""
    school = make_school(f"grd-{uuid4().hex[:8]}")
    actor = enrollment_actor(school.id, (CREATE_STUDENT, MANAGE_RELATIONSHIP))

    with tenant_scope(school.id):
        student = _student(actor, admission=f"ADM-{uuid4().hex[:8]}")

        with pytest.raises(ConflictError):
            services.create_guardian(actor, full_name="Grace Okafor", reason="   ", now=NOW)
        with pytest.raises(NotFoundError):
            services.create_guardian(
                actor, full_name="Grace Okafor", reason="enrolment form", user_id=uuid4(), now=NOW
            )

        guardian = services.create_guardian(
            actor, full_name="Grace Okafor", reason="enrolment form", now=NOW
        )
        with pytest.raises(ConflictError):
            services.link_guardian(
                actor,
                student_id=student.id,
                guardian_id=guardian.id,
                relationship="Mother",
                reason="",
                now=NOW,
            )

        link = services.link_guardian(
            actor,
            student_id=student.id,
            guardian_id=guardian.id,
            relationship="Mother",
            reason="enrolment form",
            is_primary_contact=True,
            may_authorize_pickup=True,
            now=NOW,
        )
        assert link.is_active and link.is_primary_contact

        with pytest.raises(ConflictError):
            services.link_guardian(
                actor,
                student_id=student.id,
                guardian_id=guardian.id,
                relationship="Mother",
                reason="duplicate",
                now=NOW,
            )

        other = services.create_guardian(
            actor, full_name="Emeka Okafor", reason="enrolment form", now=NOW
        )
        with pytest.raises(ConflictError):
            services.link_guardian(
                actor,
                student_id=student.id,
                guardian_id=other.id,
                relationship="Father",
                reason="enrolment form",
                is_primary_contact=True,
                now=NOW,
            )

        updated = services.update_guardian_relationship(
            actor,
            relationship_id=link.id,
            reason="consent updated",
            may_receive_communication=True,
            now=NOW,
        )
        assert updated.may_receive_communication is True

        ended = services.end_guardian_relationship(
            actor, relationship_id=link.id, reason="guardian handed over", now=NOW
        )
        assert ended.is_active is False
        assert ended.is_primary_contact is False
        assert GuardianRelationship.objects.filter(id=link.id).exists()
        with pytest.raises(ConflictError):
            services.update_guardian_relationship(
                actor, relationship_id=link.id, reason="again", may_authorize_pickup=True, now=NOW
            )

        revived = services.link_guardian(
            actor,
            student_id=student.id,
            guardian_id=guardian.id,
            relationship="Mother",
            reason="reinstated",
            now=NOW,
        )
        assert revived.id != link.id
        assert GuardianRelationship.objects.filter(id=link.id, is_active=False).exists()


def test_create_staff_profile_requires_an_active_staff_membership(django_tx: None) -> None:
    """PRM-068 / INT-111: the user must hold an active staff membership in this school."""
    school = make_school(f"sta-{uuid4().hex[:8]}")
    actor = enrollment_actor(school.id, (ASSIGN_TEACHER,))

    outsider = make_user()
    inactive_user = make_user()
    member(inactive_user, school.id, status=SchoolMembership.Status.INACTIVE)

    with tenant_scope(school.id):
        with pytest.raises(ForbiddenError):
            services.create_staff_profile(
                actor, user_id=outsider.id, first_name="No", last_name="Membership", now=NOW
            )
        with pytest.raises(ForbiddenError):
            services.create_staff_profile(
                actor, user_id=inactive_user.id, first_name="Inactive", last_name="Staff", now=NOW
            )

    profile = seed_staff_profile(school.id, actor=actor)
    with tenant_scope(school.id):
        with pytest.raises(ConflictError):
            services.create_staff_profile(
                actor, user_id=profile.user_id, first_name="Duplicate", last_name="Staff", now=NOW
            )
        updated = services.update_staff_profile(
            actor,
            staff_profile_id=profile.id,
            first_name="Adaeze",
            employment_status="on_leave",
            now=NOW,
        )
        assert (updated.first_name, updated.employment_status) == ("Adaeze", "on_leave")


def test_staff_profile_writes_require_a_staff_plane(django_tx: None) -> None:
    """A guardian-plane membership cannot write an employment record even holding the codename."""
    school = make_school(f"plane-{uuid4().hex[:8]}")
    user = make_user()
    guardian = make_membership(user, school.id, person_type=SchoolMembership.PersonType.GUARDIAN)
    principal = tenant_actor(user, school.id, frozenset({ASSIGN_TEACHER}), membership=guardian)
    target = make_user()
    member(target, school.id)

    with tenant_scope(school.id), pytest.raises(ForbiddenError):
        services.create_staff_profile(
            principal, user_id=target.id, first_name="Free", last_name="Plane", now=NOW
        )


def test_enroll_student_and_one_active_enrollment_per_session(django_tx: None) -> None:
    """Placement is an enrollment row, and at most one active row exists per (student, session).

    The database partial unique index is what the service translates, so the direct insert of a second
    active row is also refused (INT-108).
    """
    school = make_school(f"enr-{uuid4().hex[:8]}")
    structure = academics_actor_for(school.id)
    actor = enrollment_actor(school.id, (CREATE_STUDENT,))

    with tenant_scope(school.id):
        ladder = _seed_ladder(structure)
        other_class = academics_services.create_class(
            structure, name="JSS 9", order_index=9, department_id=None, now=NOW
        )
        other_arm = academics_services.create_arm(
            structure, class_id=other_class.id, name="A", now=NOW
        )
        student = _student(actor, admission=f"ADM-{uuid4().hex[:8]}")

        enrollment = services.enroll_student(
            actor,
            student_id=student.id,
            session_id=ladder.first_session.id,
            class_id=ladder.lower.id,
            arm_id=ladder.arm.id,
            enrolled_on=ENROLLED_ON,
            now=NOW,
        )
        assert enrollment.status == Enrollment.Status.ACTIVE

        with pytest.raises(ConflictError):
            services.enroll_student(
                actor,
                student_id=student.id,
                session_id=ladder.first_session.id,
                class_id=ladder.lower.id,
                arm_id=ladder.arm.id,
                enrolled_on=date(2026, 9, 2),
                now=NOW,
            )

        second = services.enroll_student(
            actor,
            student_id=student.id,
            session_id=ladder.second_session.id,
            class_id=ladder.upper.id,
            enrolled_on=date(2027, 9, 1),
            now=NOW,
        )
        assert second.id != enrollment.id

        with pytest.raises(ConflictError):
            services.enroll_student(
                actor,
                student_id=student.id,
                session_id=ladder.second_session.id,
                class_id=ladder.lower.id,
                arm_id=other_arm.id,
                enrolled_on=date(2027, 9, 2),
                now=NOW,
            )

        with pytest.raises(IntegrityError), transaction.atomic():
            Enrollment.objects.create(
                school_id=school.id,
                student=student,
                session=ladder.first_session,
                school_class=ladder.lower,
                arm=ladder.arm,
                status=Enrollment.Status.ACTIVE,
                enrolled_on=date(2026, 9, 3),
            )

        academics_services.archive_session(structure, session_id=ladder.second_session.id, now=NOW)
        with pytest.raises(NotFoundError):
            services.enroll_student(
                actor,
                student_id=student.id,
                session_id=ladder.second_session.id,
                class_id=ladder.upper.id,
                enrolled_on=date(2027, 9, 3),
                now=NOW,
            )


def test_withdraw_preserves_the_original_placement(django_tx: None) -> None:
    """Withdrawal records the outcome and leaves the original session, class and arm untouched."""
    school = make_school(f"wdr-{uuid4().hex[:8]}")
    structure = academics_actor_for(school.id)
    actor = enrollment_actor(school.id, (CREATE_STUDENT, WITHDRAW_STUDENT))

    with tenant_scope(school.id):
        ladder = _seed_ladder(structure)
        student = _student(actor, admission=f"ADM-{uuid4().hex[:8]}")
        enrollment = services.enroll_student(
            actor,
            student_id=student.id,
            session_id=ladder.first_session.id,
            class_id=ladder.lower.id,
            arm_id=ladder.arm.id,
            enrolled_on=ENROLLED_ON,
            now=NOW,
        )

        with pytest.raises(ConflictError):
            services.withdraw_student(actor, enrollment_id=enrollment.id, reason="  ", now=NOW)

        withdrawn = services.withdraw_student(
            actor, enrollment_id=enrollment.id, reason="family relocated", now=NOW
        )
        assert withdrawn.status == Enrollment.Status.WITHDRAWN
        assert withdrawn.session_id == ladder.first_session.id
        assert withdrawn.school_class_id == ladder.lower.id
        assert withdrawn.arm_id == ladder.arm.id
        assert Student.objects.get(id=student.id).status == Student.Status.INACTIVE

        with pytest.raises(ConflictError):
            services.withdraw_student(actor, enrollment_id=enrollment.id, reason="again", now=NOW)

        reenrolled = services.enroll_student(
            actor,
            student_id=student.id,
            session_id=ladder.first_session.id,
            class_id=ladder.lower.id,
            arm_id=ladder.arm.id,
            enrolled_on=date(2026, 10, 1),
            now=NOW,
        )
        assert reenrolled.id != enrollment.id


def test_promotion_creates_a_new_enrollment_and_marks_the_source(django_tx: None) -> None:
    """A promotion writes a successor for the next session and marks the source in place."""
    school = make_school(f"prm-{uuid4().hex[:8]}")
    structure = academics_actor_for(school.id)
    actor = enrollment_actor(
        school.id, (CREATE_STUDENT, PROMOTE_STUDENTS, VIEW_ALUMNI, VIEW_STUDENT_PROFILE)
    )

    with tenant_scope(school.id):
        ladder = _seed_ladder(structure)
        student = _student(actor, admission=f"ADM-{uuid4().hex[:8]}")
        source = services.enroll_student(
            actor,
            student_id=student.id,
            session_id=ladder.first_session.id,
            class_id=ladder.lower.id,
            arm_id=ladder.arm.id,
            enrolled_on=ENROLLED_ON,
            now=NOW,
        )

        records = services.promote_enrollments(
            actor,
            decisions=[
                services.PromotionDecision(
                    enrollment_id=source.id,
                    outcome=Enrollment.Status.PROMOTED,
                    to_session_id=ladder.second_session.id,
                )
            ],
            now=NOW,
        )

        assert len(records) == 1
        record = records[0]
        assert record.outcome == Enrollment.Status.PROMOTED
        assert record.from_enrollment_id == source.id
        assert actor.user is not None
        assert record.decided_by == actor.user.id
        assert record.to_enrollment is not None

        successor = record.to_enrollment
        assert successor.student_id == student.id
        assert successor.session_id == ladder.second_session.id
        assert successor.school_class_id == ladder.upper.id
        assert successor.arm_id is None
        assert successor.status == Enrollment.Status.ACTIVE

        source.refresh_from_db()
        assert source.status == Enrollment.Status.PROMOTED
        assert source.session_id == ladder.first_session.id
        assert source.school_class_id == ladder.lower.id
        assert source.arm_id == ladder.arm.id
        assert Student.objects.get(id=student.id).status == Student.Status.ACTIVE


@pytest.mark.parametrize(
    "outcome",
    [
        Enrollment.Status.TRANSFERRED,
        Enrollment.Status.WITHDRAWN,
        Enrollment.Status.GRADUATED,
    ],
)
def test_terminal_outcomes_create_no_successor(django_tx: None, outcome: str) -> None:
    """Transfer, withdrawal and graduation record the outcome and create no next placement."""
    school = make_school(f"term-{outcome}-{uuid4().hex[:8]}")
    structure = academics_actor_for(school.id)
    actor = enrollment_actor(school.id, (CREATE_STUDENT, PROMOTE_STUDENTS))

    with tenant_scope(school.id):
        ladder = _seed_ladder(structure)
        student = _student(actor, admission=f"ADM-{uuid4().hex[:8]}")
        source = services.enroll_student(
            actor,
            student_id=student.id,
            session_id=ladder.first_session.id,
            class_id=ladder.lower.id,
            arm_id=ladder.arm.id,
            enrolled_on=ENROLLED_ON,
            now=NOW,
        )

        records = services.promote_enrollments(
            actor,
            decisions=[
                services.PromotionDecision(
                    enrollment_id=source.id, outcome=outcome, note="terminal outcome recorded"
                )
            ],
            now=NOW,
        )
        assert records[0].to_enrollment is None
        source.refresh_from_db()
        assert source.status == outcome
        assert Student.objects.get(id=student.id).status == Student.Status.INACTIVE


def test_repeat_stays_in_the_same_class(django_tx: None) -> None:
    """A repeat re-enrolls the student in the same class, not through the progression edge."""
    school = make_school(f"rep-{uuid4().hex[:8]}")
    structure = academics_actor_for(school.id)
    actor = enrollment_actor(school.id, (CREATE_STUDENT, PROMOTE_STUDENTS))

    with tenant_scope(school.id):
        ladder = _seed_ladder(structure)
        student = _student(actor, admission=f"ADM-{uuid4().hex[:8]}")
        source = services.enroll_student(
            actor,
            student_id=student.id,
            session_id=ladder.first_session.id,
            class_id=ladder.lower.id,
            arm_id=ladder.arm.id,
            enrolled_on=ENROLLED_ON,
            now=NOW,
        )

        records = services.promote_enrollments(
            actor,
            decisions=[
                services.PromotionDecision(
                    enrollment_id=source.id,
                    outcome=Enrollment.Status.REPEATED,
                    to_session_id=ladder.second_session.id,
                )
            ],
            now=NOW,
        )
        assert records[0].to_enrollment is not None
        assert records[0].to_enrollment.school_class_id == ladder.lower.id


def test_promotion_explicit_target_overrides_the_progression(django_tx: None) -> None:
    """A supplied target class is honoured even when a live progression edge exists."""
    school = make_school(f"tgt-{uuid4().hex[:8]}")
    structure = academics_actor_for(school.id)
    actor = enrollment_actor(school.id, (CREATE_STUDENT, PROMOTE_STUDENTS))

    with tenant_scope(school.id):
        ladder = _seed_ladder(structure)
        student = _student(actor, admission=f"ADM-{uuid4().hex[:8]}")
        source = services.enroll_student(
            actor,
            student_id=student.id,
            session_id=ladder.first_session.id,
            class_id=ladder.lower.id,
            arm_id=ladder.arm.id,
            enrolled_on=ENROLLED_ON,
            now=NOW,
        )

        records = services.promote_enrollments(
            actor,
            decisions=[
                services.PromotionDecision(
                    enrollment_id=source.id,
                    outcome=Enrollment.Status.PROMOTED,
                    to_session_id=ladder.second_session.id,
                    to_class_id=ladder.third.id,
                )
            ],
            now=NOW,
        )
        assert records[0].to_enrollment is not None
        assert records[0].to_enrollment.school_class_id == ladder.third.id


def test_promotion_without_a_progression_or_target_is_refused(django_tx: None) -> None:
    """A promotion with no explicit target and no live edge refuses rather than inventing a successor."""
    school = make_school(f"nop-{uuid4().hex[:8]}")
    structure = academics_actor_for(school.id)
    actor = enrollment_actor(school.id, (CREATE_STUDENT, PROMOTE_STUDENTS))

    with tenant_scope(school.id):
        ladder = _seed_ladder(structure)
        student = _student(actor, admission=f"ADM-{uuid4().hex[:8]}")
        source = services.enroll_student(
            actor,
            student_id=student.id,
            session_id=ladder.first_session.id,
            class_id=ladder.third.id,
            enrolled_on=ENROLLED_ON,
            now=NOW,
        )

        with pytest.raises(ConflictError):
            services.promote_enrollments(
                actor,
                decisions=[
                    services.PromotionDecision(
                        enrollment_id=source.id,
                        outcome=Enrollment.Status.PROMOTED,
                        to_session_id=ladder.second_session.id,
                    )
                ],
                now=NOW,
            )


def test_promotion_decisions_are_validated(django_tx: None) -> None:
    """An empty run, an unknown outcome, a missing target session and a repeat are each refused."""
    school = make_school(f"val-{uuid4().hex[:8]}")
    structure = academics_actor_for(school.id)
    actor = enrollment_actor(school.id, (CREATE_STUDENT, PROMOTE_STUDENTS))

    with tenant_scope(school.id):
        ladder = _seed_ladder(structure)
        student = _student(actor, admission=f"ADM-{uuid4().hex[:8]}")
        source = services.enroll_student(
            actor,
            student_id=student.id,
            session_id=ladder.first_session.id,
            class_id=ladder.lower.id,
            arm_id=ladder.arm.id,
            enrolled_on=ENROLLED_ON,
            now=NOW,
        )

        with pytest.raises(ConflictError):
            services.promote_enrollments(actor, decisions=[], now=NOW)
        with pytest.raises(ConflictError):
            services.promote_enrollments(
                actor,
                decisions=[
                    services.PromotionDecision(
                        enrollment_id=source.id,
                        outcome="not-an-outcome",
                        to_session_id=ladder.second_session.id,
                    )
                ],
                now=NOW,
            )
        with pytest.raises(ConflictError):
            services.promote_enrollments(
                actor,
                decisions=[
                    services.PromotionDecision(
                        enrollment_id=source.id, outcome=Enrollment.Status.PROMOTED
                    )
                ],
                now=NOW,
            )
        with pytest.raises(ConflictError):
            services.promote_enrollments(
                actor,
                decisions=[
                    services.PromotionDecision(
                        enrollment_id=source.id,
                        outcome=Enrollment.Status.PROMOTED,
                        to_session_id=ladder.first_session.id,
                    )
                ],
                now=NOW,
            )
        with pytest.raises(NotFoundError):
            services.promote_enrollments(
                actor,
                decisions=[
                    services.PromotionDecision(
                        enrollment_id=uuid4(), outcome=Enrollment.Status.GRADUATED
                    )
                ],
                now=NOW,
            )

        services.promote_enrollments(
            actor,
            decisions=[
                services.PromotionDecision(
                    enrollment_id=source.id,
                    outcome=Enrollment.Status.GRADUATED,
                    note="completed the final class",
                )
            ],
            now=NOW,
        )
        with pytest.raises(NotFoundError):
            services.promote_enrollments(
                actor,
                decisions=[
                    services.PromotionDecision(
                        enrollment_id=source.id,
                        outcome=Enrollment.Status.GRADUATED,
                        note="completed the final class",
                    )
                ],
                now=NOW,
            )


def test_list_alumni_and_student_read(django_tx: None) -> None:
    """A terminal history with no active placement is an alumnus, and a staff principal may read one."""
    school = make_school(f"alm-{uuid4().hex[:8]}")
    structure = academics_actor_for(school.id)
    actor = enrollment_actor(
        school.id,
        (
            CREATE_STUDENT,
            PROMOTE_STUDENTS,
            VIEW_ALUMNI,
            VIEW_STUDENT_PROFILE,
        ),
    )

    with tenant_scope(school.id):
        ladder = _seed_ladder(structure)
        leaver = _student(actor, admission=f"ADM-{uuid4().hex[:8]}")
        stayer = _student(actor, admission=f"ADM-{uuid4().hex[:8]}")
        services.enroll_student(
            actor,
            student_id=leaver.id,
            session_id=ladder.first_session.id,
            class_id=ladder.lower.id,
            arm_id=ladder.arm.id,
            enrolled_on=ENROLLED_ON,
            now=NOW,
        )
        services.enroll_student(
            actor,
            student_id=stayer.id,
            session_id=ladder.first_session.id,
            class_id=ladder.lower.id,
            arm_id=ladder.arm.id,
            enrolled_on=ENROLLED_ON,
            now=NOW,
        )
        services.promote_enrollments(
            actor,
            decisions=[
                services.PromotionDecision(
                    enrollment_id=Enrollment.objects.get(
                        student=leaver, session=ladder.first_session
                    ).id,
                    outcome=Enrollment.Status.GRADUATED,
                    note="completed the final class",
                )
            ],
            now=NOW,
        )

        alumni = services.list_alumni(actor, now=NOW)
        assert [row.id for row in alumni] == [leaver.id]
        assert services.get_student(actor, student_id=stayer.id, now=NOW).id == stayer.id


def academics_actor_for(school_id: UUID) -> Principal:
    """A structure actor holding the session and class codenames the ladder needs."""
    return academics_actor(school_id, (MANAGE_SESSION_AND_TERM, MANAGE_CLASS))


# --------------------------------------------------------------------------------------------------
# LOW-1: a terminal placement outcome is reason-mandatory, through every route
# --------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "outcome",
    [
        Enrollment.Status.TRANSFERRED,
        Enrollment.Status.WITHDRAWN,
        Enrollment.Status.GRADUATED,
    ],
)
def test_terminal_outcomes_require_a_typed_reason(django_tx: None, outcome: str) -> None:
    """LOW-1: recording a terminal outcome without a meaningful note is refused, and the source is
    left active; a non-empty note is accepted."""
    school = make_school(f"term-reason-{outcome}-{uuid4().hex[:8]}")
    structure = academics_actor_for(school.id)
    actor = enrollment_actor(school.id, (CREATE_STUDENT, PROMOTE_STUDENTS))

    with tenant_scope(school.id):
        ladder = _seed_ladder(structure)
        student = _student(actor, admission=f"ADM-{uuid4().hex[:8]}")
        source = services.enroll_student(
            actor,
            student_id=student.id,
            session_id=ladder.first_session.id,
            class_id=ladder.lower.id,
            arm_id=ladder.arm.id,
            enrolled_on=ENROLLED_ON,
            now=NOW,
        )

        with pytest.raises(ConflictError):
            services.promote_enrollments(
                actor,
                decisions=[services.PromotionDecision(enrollment_id=source.id, outcome=outcome)],
                now=NOW,
            )
        with pytest.raises(ConflictError):
            services.promote_enrollments(
                actor,
                decisions=[
                    services.PromotionDecision(enrollment_id=source.id, outcome=outcome, note="   ")
                ],
                now=NOW,
            )
        source.refresh_from_db()
        assert source.status == Enrollment.Status.ACTIVE

        records = services.promote_enrollments(
            actor,
            decisions=[
                services.PromotionDecision(
                    enrollment_id=source.id, outcome=outcome, note="family relocated abroad"
                )
            ],
            now=NOW,
        )
        assert records[0].note == "family relocated abroad"
        source.refresh_from_db()
        assert source.status == outcome


def test_an_ordinary_promotion_does_not_require_a_reason(django_tx: None) -> None:
    """LOW-1: a promotion with an active successor is not made reason-mandatory."""
    school = make_school(f"promote-noreason-{uuid4().hex[:8]}")
    structure = academics_actor_for(school.id)
    actor = enrollment_actor(school.id, (CREATE_STUDENT, PROMOTE_STUDENTS))

    with tenant_scope(school.id):
        ladder = _seed_ladder(structure)
        student = _student(actor, admission=f"ADM-{uuid4().hex[:8]}")
        source = services.enroll_student(
            actor,
            student_id=student.id,
            session_id=ladder.first_session.id,
            class_id=ladder.lower.id,
            arm_id=ladder.arm.id,
            enrolled_on=ENROLLED_ON,
            now=NOW,
        )

        records = services.promote_enrollments(
            actor,
            decisions=[
                services.PromotionDecision(
                    enrollment_id=source.id,
                    outcome=Enrollment.Status.PROMOTED,
                    to_session_id=ladder.second_session.id,
                )
            ],
            now=NOW,
        )
        assert records[0].note == ""
        assert records[0].to_enrollment is not None


def test_a_refused_decision_rolls_back_the_whole_promotion_run(django_tx: None) -> None:
    """MEDIUM-1(D): a run that writes a successor and a record and then refuses on a later decision
    leaves no partial successor and no partial record, and the source stays active."""
    school = make_school(f"rollback-{uuid4().hex[:8]}")
    structure = academics_actor_for(school.id)
    actor = enrollment_actor(school.id, (CREATE_STUDENT, PROMOTE_STUDENTS))

    with tenant_scope(school.id):
        ladder = _seed_ladder(structure)
        student = _student(actor, admission=f"ADM-{uuid4().hex[:8]}")
        source = services.enroll_student(
            actor,
            student_id=student.id,
            session_id=ladder.first_session.id,
            class_id=ladder.lower.id,
            arm_id=ladder.arm.id,
            enrolled_on=ENROLLED_ON,
            now=NOW,
        )

        with pytest.raises(NotFoundError):
            services.promote_enrollments(
                actor,
                decisions=[
                    services.PromotionDecision(
                        enrollment_id=source.id,
                        outcome=Enrollment.Status.PROMOTED,
                        to_session_id=ladder.second_session.id,
                    ),
                    services.PromotionDecision(
                        enrollment_id=source.id,
                        outcome=Enrollment.Status.PROMOTED,
                        to_session_id=ladder.second_session.id,
                    ),
                ],
                now=NOW,
            )

        source.refresh_from_db()
        assert source.status == Enrollment.Status.ACTIVE
        assert Enrollment.objects.filter(session=ladder.second_session).count() == 0
        assert PromotionRecord.objects.count() == 0


# --------------------------------------------------------------------------------------------------
# LOW-5: Student.status is derived from the placements that remain
# --------------------------------------------------------------------------------------------------


def test_withdrawing_the_only_active_enrollment_deactivates_the_student(django_tx: None) -> None:
    """LOW-5(A): no active placement remains, so the student is inactive."""
    school = make_school(f"l5a-{uuid4().hex[:8]}")
    structure = academics_actor_for(school.id)
    actor = enrollment_actor(school.id, (CREATE_STUDENT, WITHDRAW_STUDENT))

    with tenant_scope(school.id):
        ladder = _seed_ladder(structure)
        student = _student(actor, admission=f"ADM-{uuid4().hex[:8]}")
        enrollment = services.enroll_student(
            actor,
            student_id=student.id,
            session_id=ladder.first_session.id,
            class_id=ladder.lower.id,
            arm_id=ladder.arm.id,
            enrolled_on=ENROLLED_ON,
            now=NOW,
        )
        services.withdraw_student(
            actor, enrollment_id=enrollment.id, reason="family relocated", now=NOW
        )
        assert Student.objects.get(id=student.id).status == Student.Status.INACTIVE


def test_withdrawing_one_of_two_active_enrollments_keeps_the_student_active(
    django_tx: None,
) -> None:
    """LOW-5(B): another active placement exists, so the student stays active."""
    school = make_school(f"l5b-{uuid4().hex[:8]}")
    structure = academics_actor_for(school.id)
    actor = enrollment_actor(school.id, (CREATE_STUDENT, WITHDRAW_STUDENT))

    with tenant_scope(school.id):
        ladder = _seed_ladder(structure)
        student = _student(actor, admission=f"ADM-{uuid4().hex[:8]}")
        first = services.enroll_student(
            actor,
            student_id=student.id,
            session_id=ladder.first_session.id,
            class_id=ladder.lower.id,
            arm_id=ladder.arm.id,
            enrolled_on=ENROLLED_ON,
            now=NOW,
        )
        services.enroll_student(
            actor,
            student_id=student.id,
            session_id=ladder.second_session.id,
            class_id=ladder.upper.id,
            enrolled_on=date(2027, 9, 1),
            now=NOW,
        )
        services.withdraw_student(
            actor, enrollment_id=first.id, reason="left one session only", now=NOW
        )
        assert Student.objects.get(id=student.id).status == Student.Status.ACTIVE


def test_terminal_promotion_with_another_active_enrollment_keeps_the_student_active(
    django_tx: None,
) -> None:
    """LOW-5(C): a terminal outcome on one placement does not deactivate a student with another."""
    school = make_school(f"l5c-{uuid4().hex[:8]}")
    structure = academics_actor_for(school.id)
    actor = enrollment_actor(school.id, (CREATE_STUDENT, PROMOTE_STUDENTS))

    with tenant_scope(school.id):
        ladder = _seed_ladder(structure)
        student = _student(actor, admission=f"ADM-{uuid4().hex[:8]}")
        first = services.enroll_student(
            actor,
            student_id=student.id,
            session_id=ladder.first_session.id,
            class_id=ladder.lower.id,
            arm_id=ladder.arm.id,
            enrolled_on=ENROLLED_ON,
            now=NOW,
        )
        services.enroll_student(
            actor,
            student_id=student.id,
            session_id=ladder.second_session.id,
            class_id=ladder.upper.id,
            enrolled_on=date(2027, 9, 1),
            now=NOW,
        )
        services.promote_enrollments(
            actor,
            decisions=[
                services.PromotionDecision(
                    enrollment_id=first.id,
                    outcome=Enrollment.Status.GRADUATED,
                    note="completed the session",
                )
            ],
            now=NOW,
        )
        assert Student.objects.get(id=student.id).status == Student.Status.ACTIVE


def test_normal_promotion_with_an_active_successor_keeps_the_student_active(
    django_tx: None,
) -> None:
    """LOW-5(D): the successor is an active placement, so the student remains active."""
    school = make_school(f"l5d-{uuid4().hex[:8]}")
    structure = academics_actor_for(school.id)
    actor = enrollment_actor(school.id, (CREATE_STUDENT, PROMOTE_STUDENTS))

    with tenant_scope(school.id):
        ladder = _seed_ladder(structure)
        student = _student(actor, admission=f"ADM-{uuid4().hex[:8]}")
        source = services.enroll_student(
            actor,
            student_id=student.id,
            session_id=ladder.first_session.id,
            class_id=ladder.lower.id,
            arm_id=ladder.arm.id,
            enrolled_on=ENROLLED_ON,
            now=NOW,
        )
        services.promote_enrollments(
            actor,
            decisions=[
                services.PromotionDecision(
                    enrollment_id=source.id,
                    outcome=Enrollment.Status.PROMOTED,
                    to_session_id=ladder.second_session.id,
                )
            ],
            now=NOW,
        )
        assert Student.objects.get(id=student.id).status == Student.Status.ACTIVE
