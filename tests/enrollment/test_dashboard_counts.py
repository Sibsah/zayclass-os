"""The initial dashboard's people counts: per-metric authorization and tenant scope.

``dashboard_counts`` is a summary read, so its contract differs from the list services it draws on: a
metric the caller may not read is omitted rather than refused, and the staff-plane requirement still
applies to the guardian and staff counts. These tests build each actor from the reused organization
helpers, so a present count is a real permission pass and an absent one is a real denial, never a
test-only bypass. The ``django_tx`` fixture supplies the migration-built schema and rolls back.
"""

from __future__ import annotations

from datetime import date
from uuid import uuid4

from domains.academics.models import AcademicSession, SchoolClass
from domains.enrollment import services
from domains.enrollment.models import Enrollment, Student
from platform_core.authorization.policies import Principal
from tests.enrollment.support import enrollment_actor, make_membership, staff_account
from tests.organization.support import (
    NOW,
    STEP_UP,
    make_school,
    make_user,
    tenant_actor,
    tenant_scope,
)

VIEW_LIST = "enrollment.view_student_list"
VIEW_GUARDIAN_PROFILE = "enrollment.view_guardian_profile"
STAFF_VIEW_DIRECTORY = "staff.view_directory"
CREATE_STUDENT = "enrollment.create_student"
MANAGE_GUARDIAN_PROFILE = "enrollment.manage_guardian_profile"
ASSIGN_TEACHER = "academics.assign_teacher"

SEED = (CREATE_STUDENT, MANAGE_GUARDIAN_PROFILE, ASSIGN_TEACHER)


def _guardian_plane_actor(school_id, *codenames: str) -> Principal:  # type: ignore[no-untyped-def]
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


def _seed_student(actor: Principal) -> None:
    services.create_student(
        actor,
        admission_number=f"ADM-{uuid4().hex[:8]}",
        first_name="Ada",
        last_name="Okafor",
        date_of_birth=date(2013, 5, 1),
        now=NOW,
    )


def test_dashboard_counts_reports_every_permitted_metric(django_tx: None) -> None:
    school = make_school()
    actor = enrollment_actor(
        school.id, (*SEED, VIEW_LIST, VIEW_GUARDIAN_PROFILE, STAFF_VIEW_DIRECTORY)
    )
    staff_user, _ = staff_account(school.id)
    with tenant_scope(school.id):
        _seed_student(actor)
        _seed_student(actor)
        services.create_guardian_profile(actor, full_name="Ngozi Okafor", now=NOW)
        services.create_staff_profile(
            actor, user_id=staff_user.id, first_name="Invited", last_name="Owner", now=NOW
        )

        counts = services.dashboard_counts(actor, now=NOW)
        assert counts.students == 2
        assert counts.guardians == 1
        assert counts.staff == 1


def test_dashboard_counts_omits_a_metric_the_caller_may_not_read(django_tx: None) -> None:
    """Only student-list authority: the other two metrics are absent, not zero and not an error."""
    school = make_school()
    actor = enrollment_actor(school.id, (*SEED, VIEW_LIST))
    with tenant_scope(school.id):
        _seed_student(actor)
        counts = services.dashboard_counts(actor, now=NOW)
        assert counts.students == 1
        assert counts.guardians is None
        assert counts.staff is None


def test_dashboard_counts_requires_the_staff_plane_for_staff_only_metrics(django_tx: None) -> None:
    """A guardian membership holding the codenames still cannot read the staff-only metrics.

    The student count has no staff-plane requirement, so it is present (zero, because row-level
    security scopes it); the guardian and staff counts are omitted despite the codenames.
    """
    school = make_school("guardian-dashboard")
    actor = _guardian_plane_actor(school.id, VIEW_LIST, VIEW_GUARDIAN_PROFILE, STAFF_VIEW_DIRECTORY)
    with tenant_scope(school.id):
        counts = services.dashboard_counts(actor, now=NOW)
        assert counts.students == 0
        assert counts.guardians is None
        assert counts.staff is None


def test_dashboard_counts_is_tenant_scoped(django_tx: None) -> None:
    """School A's counts never include School B's people."""
    school_a = make_school("dashboard-a")
    school_b = make_school("dashboard-b")
    actor_a = enrollment_actor(school_a.id, (*SEED, VIEW_LIST, VIEW_GUARDIAN_PROFILE))
    actor_b = enrollment_actor(school_b.id, (*SEED, VIEW_LIST))
    with tenant_scope(school_b.id):
        _seed_student(actor_b)
        _seed_student(actor_b)
        _seed_student(actor_b)
    with tenant_scope(school_a.id):
        _seed_student(actor_a)
        counts = services.dashboard_counts(actor_a, now=NOW)
        assert counts.students == 1


def _session_and_class(school_id) -> tuple[AcademicSession, SchoolClass]:  # type: ignore[no-untyped-def]
    session = AcademicSession.objects.create(
        school_id=school_id,
        name="2026/2027",
        starts_on=date(2026, 9, 1),
        ends_on=date(2027, 7, 31),
    )
    school_class = SchoolClass.objects.create(school_id=school_id, name="Class One", order_index=1)
    return session, school_class


def _student(actor: Principal, admission: str) -> Student:
    return services.create_student(
        actor,
        admission_number=admission,
        first_name="Ada",
        last_name="Okafor",
        date_of_birth=date(2013, 5, 1),
        now=NOW,
    )


def test_students_without_active_enrollment_counts_only_the_unplaced(django_tx: None) -> None:
    school = make_school()
    actor = enrollment_actor(school.id, (*SEED, VIEW_LIST))
    with tenant_scope(school.id):
        session, school_class = _session_and_class(school.id)
        placed = _student(actor, f"ADM-{uuid4().hex[:8]}")
        _student(actor, f"ADM-{uuid4().hex[:8]}")
        Enrollment.objects.create(
            school_id=school.id,
            student=placed,
            session=session,
            school_class=school_class,
            status=Enrollment.Status.ACTIVE,
            enrolled_on=NOW.date(),
        )
        unplaced = services.students_without_active_enrollment(
            actor, session_id=session.id, now=NOW
        )
        assert unplaced == 1


def test_students_without_active_enrollment_ignores_placements_in_other_sessions(
    django_tx: None,
) -> None:
    """A student placed in a different session is still unplaced in the queried one."""
    school = make_school()
    actor = enrollment_actor(school.id, (*SEED, VIEW_LIST))
    with tenant_scope(school.id):
        session, school_class = _session_and_class(school.id)
        student = _student(actor, f"ADM-{uuid4().hex[:8]}")
        other = AcademicSession.objects.create(
            school_id=school.id,
            name="2025/2026",
            starts_on=date(2025, 9, 1),
            ends_on=date(2026, 7, 31),
        )
        Enrollment.objects.create(
            school_id=school.id,
            student=student,
            session=other,
            school_class=school_class,
            status=Enrollment.Status.ACTIVE,
            enrolled_on=NOW.date(),
        )
        assert (
            services.students_without_active_enrollment(actor, session_id=session.id, now=NOW) == 1
        )


def test_students_without_active_enrollment_omits_without_student_read(django_tx: None) -> None:
    """Without the student-list codename the count is absent, not zero and not an error."""
    school = make_school("no-read")
    actor = enrollment_actor(school.id, SEED)
    with tenant_scope(school.id):
        session, _ = _session_and_class(school.id)
        assert (
            services.students_without_active_enrollment(actor, session_id=session.id, now=NOW)
            is None
        )


def test_students_without_active_enrollment_is_tenant_scoped(django_tx: None) -> None:
    """School B's unplaced students are never counted for School A's session id."""
    school_a = make_school("unplaced-a")
    school_b = make_school("unplaced-b")
    actor_a = enrollment_actor(school_a.id, (*SEED, VIEW_LIST))
    actor_b = enrollment_actor(school_b.id, (*SEED, VIEW_LIST))
    with tenant_scope(school_b.id):
        _student(actor_b, f"ADM-{uuid4().hex[:8]}")
    with tenant_scope(school_a.id):
        session, _ = _session_and_class(school_a.id)
        assert (
            services.students_without_active_enrollment(actor_a, session_id=session.id, now=NOW)
            == 0
        )
