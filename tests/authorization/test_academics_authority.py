"""Academics-domain object-level authority for a teacher acting on a subject offering.

PRM-020  - a teacher cannot enter or edit scores for a subject, class or arm they are not assigned
           to. ``require_offering_assignment`` is the object-level half of that check: the acting
           staff member must hold an active ``TeacherAssignment`` to the specific offering.
SEC-003  - Teacher A cannot edit an unauthorized subject or class.

The testing role is never enough on its own. A staff principal passes only with an active assignment
to the offering in hand; a staff member with no assignment, a revoked assignment or an assignment to a
different offering is refused, and a non-staff membership cannot pass even when its role carries
``academics.assign_teacher``.

Every assertion runs against real PostgreSQL rows created under a bound tenant; nothing is mocked.
"""

from __future__ import annotations

from datetime import date
from uuid import UUID, uuid4

import pytest

from domains.academics import services
from domains.academics.models import (
    AcademicSession,
    ClassTeacherAssignment,
    SchoolClass,
    Subject,
    SubjectClassAssignment,
    TeacherAssignment,
)
from domains.academics.policies import require_offering_assignment
from domains.enrollment.models import StaffProfile
from platform_core.authorization.policies import Principal
from platform_core.common.errors import ForbiddenError
from platform_core.identity.models import SchoolMembership
from tests.academics.support import academics_actor
from tests.organization.support import (
    NOW,
    bind,
    grant_role,
    make_school,
    make_user,
    member,
    permissions_for,
    tenant_actor,
    tenant_scope,
)

ASSIGN_TEACHER = "academics.assign_teacher"
VIEW = "academics.view_structure"


def _person_membership(user: object, school_id: object, person_type: str) -> SchoolMembership:
    """A membership of a specific person type, reusing the shared staff-membership helper."""
    membership = member(user, school_id)  # type: ignore[arg-type]
    membership.person_type = person_type
    bind(school_id)  # type: ignore[arg-type]
    try:
        membership.save(update_fields=["person_type"])
    finally:
        bind(None)
    return membership


def _staff_principal(school_id: object) -> tuple[object, Principal]:
    """A staff member carrying the teaching codename, and the principal that presents it."""
    user = make_user()
    membership = member(user, school_id)  # type: ignore[arg-type]
    grant_role(membership, (ASSIGN_TEACHER,), name="Teachers")
    principal = tenant_actor(
        user,
        school_id,
        permissions_for(membership),
        membership=membership,  # type: ignore[arg-type]
    )
    return user, principal


def _structure(school_id: object) -> tuple[SubjectClassAssignment, SubjectClassAssignment]:
    """Two subject offerings for one class in one session, created under a bound tenant."""
    session = AcademicSession.objects.create(
        school_id=school_id,
        name="2026/2027",
        starts_on=date(2026, 9, 1),
        ends_on=date(2027, 7, 31),
    )
    school_class = SchoolClass.objects.create(school_id=school_id, name="Class One", order_index=1)
    subject_one = Subject.objects.create(
        school_id=school_id, name="Mathematics", code=f"MTH-{uuid4().hex[:4]}"
    )
    subject_two = Subject.objects.create(
        school_id=school_id, name="English", code=f"ENG-{uuid4().hex[:4]}"
    )
    offering_one = SubjectClassAssignment.objects.create(
        school_id=school_id, subject=subject_one, school_class=school_class, session=session
    )
    offering_two = SubjectClassAssignment.objects.create(
        school_id=school_id, subject=subject_two, school_class=school_class, session=session
    )
    return offering_one, offering_two


# --------------------------------------------------------------------------------------------------
# PRM-020 / SEC-003: the assignment, not the role, is the authority
# --------------------------------------------------------------------------------------------------


def test_an_active_assignment_to_the_offering_passes(django_tx: None) -> None:
    """PRM-020/SEC-003: a teacher assigned to the offering passes the object-level check."""
    school = make_school(f"acad-active-{uuid4().hex[:8]}")
    teacher_user, teacher = _staff_principal(school.id)
    with tenant_scope(school.id):
        offering, _ = _structure(school.id)
        profile = StaffProfile.objects.create(
            school_id=school.id, user_id=teacher_user.id, first_name="Tunde", last_name="Obi"
        )
        TeacherAssignment.objects.create(
            school_id=school.id, staff=profile, subject_class_assignment=offering
        )
        require_offering_assignment(teacher, offering_id=offering.id, now=NOW)


def test_a_staff_member_without_an_assignment_is_refused(django_tx: None) -> None:
    """PRM-020/SEC-003: holding the teaching codename is not an assignment to the offering."""
    school = make_school(f"acad-none-{uuid4().hex[:8]}")
    _, unassigned = _staff_principal(school.id)
    with tenant_scope(school.id):
        offering, _ = _structure(school.id)
        with pytest.raises(ForbiddenError):
            require_offering_assignment(unassigned, offering_id=offering.id, now=NOW)


def test_a_revoked_assignment_is_refused(django_tx: None) -> None:
    """PRM-020/SEC-003: setting ``revoked_at`` ends teaching authority without deleting the row."""
    school = make_school(f"acad-revoked-{uuid4().hex[:8]}")
    teacher_user, teacher = _staff_principal(school.id)
    with tenant_scope(school.id):
        offering, _ = _structure(school.id)
        profile = StaffProfile.objects.create(
            school_id=school.id, user_id=teacher_user.id, first_name="Tunde", last_name="Obi"
        )
        assignment = TeacherAssignment.objects.create(
            school_id=school.id, staff=profile, subject_class_assignment=offering
        )
        require_offering_assignment(teacher, offering_id=offering.id, now=NOW)

        assignment.revoked_at = NOW
        assignment.save(update_fields=["revoked_at"])
        with pytest.raises(ForbiddenError):
            require_offering_assignment(teacher, offering_id=offering.id, now=NOW)


def test_an_assignment_to_a_different_offering_is_refused(django_tx: None) -> None:
    """PRM-020/SEC-003: an assignment to another subject offering grants nothing for this one."""
    school = make_school(f"acad-other-{uuid4().hex[:8]}")
    teacher_user, teacher = _staff_principal(school.id)
    with tenant_scope(school.id):
        offering_one, offering_two = _structure(school.id)
        profile = StaffProfile.objects.create(
            school_id=school.id, user_id=teacher_user.id, first_name="Tunde", last_name="Obi"
        )
        TeacherAssignment.objects.create(
            school_id=school.id, staff=profile, subject_class_assignment=offering_two
        )
        with pytest.raises(ForbiddenError):
            require_offering_assignment(teacher, offering_id=offering_one.id, now=NOW)


def test_a_non_staff_membership_cannot_pass_even_with_the_codename(django_tx: None) -> None:
    """PRM-020/SEC-003: a guardian or student membership never passes, codename notwithstanding."""
    school = make_school(f"acad-nonstaff-{uuid4().hex[:8]}")
    guardian_user = make_user()
    guardian_membership = _person_membership(
        guardian_user, school.id, SchoolMembership.PersonType.GUARDIAN
    )
    grant_role(guardian_membership, (ASSIGN_TEACHER,), name="Guardians with a stray codename")
    guardian = tenant_actor(
        guardian_user,
        school.id,
        permissions_for(guardian_membership),
        membership=guardian_membership,
    )

    student_user = make_user()
    student_membership = _person_membership(
        student_user, school.id, SchoolMembership.PersonType.STUDENT
    )
    grant_role(student_membership, (ASSIGN_TEACHER,), name="Students with a stray codename")
    student = tenant_actor(
        student_user,
        school.id,
        permissions_for(student_membership),
        membership=student_membership,
    )

    assert ASSIGN_TEACHER in permissions_for(guardian_membership)
    assert ASSIGN_TEACHER in permissions_for(student_membership)

    with tenant_scope(school.id):
        offering, _ = _structure(school.id)
        with pytest.raises(ForbiddenError):
            require_offering_assignment(guardian, offering_id=offering.id, now=NOW)
        with pytest.raises(ForbiddenError):
            require_offering_assignment(student, offering_id=offering.id, now=NOW)


# --------------------------------------------------------------------------------------------------
# The structure reads: authorized by the read codename, bound to the caller's own school
# --------------------------------------------------------------------------------------------------


def _viewer(school_id: object) -> Principal:
    """A staff principal holding the structure read codename and nothing else."""
    user = make_user()
    membership = member(user, school_id)  # type: ignore[arg-type]
    grant_role(membership, (VIEW,), name="Structure readers")
    return tenant_actor(
        user,
        school_id,
        permissions_for(membership),  # type: ignore[arg-type]
        membership=membership,  # type: ignore[arg-type]
    )


def _staff_profile(school_id: object, user: object) -> StaffProfile:
    """An employment record created under the caller's bound tenant."""
    return StaffProfile.objects.create(
        school_id=school_id,
        user_id=user.id,
        first_name="Tunde",
        last_name="Obi",  # type: ignore[attr-defined]
    )


def test_the_structure_reads_require_the_view_codename(django_tx: None) -> None:
    """The three structure reads authorize on ``VIEW``; ``assign_teacher`` alone is refused."""
    school = make_school(f"acad-read-negative-{uuid4().hex[:8]}")
    _, assignment_only = _staff_principal(school.id)
    with tenant_scope(school.id):
        _structure(school.id)
        with pytest.raises(ForbiddenError):
            services.list_offerings(assignment_only, session_id=None, now=NOW)
        with pytest.raises(ForbiddenError):
            services.list_teacher_assignments(assignment_only, session_id=None, now=NOW)
        with pytest.raises(ForbiddenError):
            services.list_class_teacher_assignments(assignment_only, session_id=None, now=NOW)


def test_list_offerings_is_bound_to_the_callers_school(django_tx: None) -> None:
    """TEN-009/PRM-017: another school's offering never enters the caller's listing."""
    school_a = make_school(f"acad-offer-a-{uuid4().hex[:8]}")
    school_b = make_school(f"acad-offer-b-{uuid4().hex[:8]}")
    viewer_a = _viewer(school_a.id)
    with tenant_scope(school_a.id):
        offering_a, _ = _structure(school_a.id)
    with tenant_scope(school_b.id):
        offering_b, _ = _structure(school_b.id)
    with tenant_scope(school_a.id):
        rows = services.list_offerings(viewer_a, session_id=None, now=NOW)
    ids = {row.id for row in rows}
    assert offering_a.id in ids
    assert offering_b.id not in ids


def test_list_teacher_assignments_hides_revoked_and_foreign_rows(django_tx: None) -> None:
    """PRM-017: only live assignments of the caller's school are returned."""
    school_a = make_school(f"acad-ta-a-{uuid4().hex[:8]}")
    school_b = make_school(f"acad-ta-b-{uuid4().hex[:8]}")
    viewer_a = _viewer(school_a.id)
    staff_user_a, _ = _staff_principal(school_a.id)
    staff_user_b, _ = _staff_principal(school_b.id)
    with tenant_scope(school_a.id):
        offering_a, offering_a_two = _structure(school_a.id)
        profile_a = _staff_profile(school_a.id, staff_user_a)
        active = TeacherAssignment.objects.create(
            school_id=school_a.id, staff=profile_a, subject_class_assignment=offering_a
        )
        revoked = TeacherAssignment.objects.create(
            school_id=school_a.id, staff=profile_a, subject_class_assignment=offering_a_two
        )
        revoked.revoked_at = NOW
        revoked.save(update_fields=["revoked_at"])
    with tenant_scope(school_b.id):
        offering_b, _ = _structure(school_b.id)
        profile_b = _staff_profile(school_b.id, staff_user_b)
        foreign = TeacherAssignment.objects.create(
            school_id=school_b.id, staff=profile_b, subject_class_assignment=offering_b
        )
    with tenant_scope(school_a.id):
        rows = services.list_teacher_assignments(viewer_a, session_id=None, now=NOW)
    ids = {row.id for row in rows}
    assert ids == {active.id}
    assert revoked.id not in ids
    assert foreign.id not in ids


def test_list_class_teacher_assignments_hides_revoked_and_foreign_rows(django_tx: None) -> None:
    """PRM-017: only live class-teacher assignments of the caller's school are returned."""
    school_a = make_school(f"acad-ct-a-{uuid4().hex[:8]}")
    school_b = make_school(f"acad-ct-b-{uuid4().hex[:8]}")
    viewer_a = _viewer(school_a.id)
    staff_user_a, _ = _staff_principal(school_a.id)
    staff_user_b, _ = _staff_principal(school_b.id)
    with tenant_scope(school_a.id):
        offering_a, _ = _structure(school_a.id)
        session_a = AcademicSession.objects.get(id=offering_a.session_id)
        class_a = SchoolClass.objects.get(id=offering_a.school_class_id)
        profile_a = _staff_profile(school_a.id, staff_user_a)
        revoked = ClassTeacherAssignment.objects.create(
            school_id=school_a.id,
            staff=profile_a,
            school_class=class_a,
            session=session_a,
        )
        revoked.revoked_at = NOW
        revoked.save(update_fields=["revoked_at"])
        active = ClassTeacherAssignment.objects.create(
            school_id=school_a.id, staff=profile_a, school_class=class_a, session=session_a
        )
    with tenant_scope(school_b.id):
        offering_b, _ = _structure(school_b.id)
        session_b = AcademicSession.objects.get(id=offering_b.session_id)
        class_b = SchoolClass.objects.get(id=offering_b.school_class_id)
        profile_b = _staff_profile(school_b.id, staff_user_b)
        foreign = ClassTeacherAssignment.objects.create(
            school_id=school_b.id, staff=profile_b, school_class=class_b, session=session_b
        )
    with tenant_scope(school_a.id):
        rows = services.list_class_teacher_assignments(viewer_a, session_id=None, now=NOW)
    ids = {row.id for row in rows}
    assert ids == {active.id}
    assert revoked.id not in ids
    assert foreign.id not in ids


# --------------------------------------------------------------------------------------------------
# LOW-2: a retired offering or structure must not retain present assignment authority
# --------------------------------------------------------------------------------------------------


def _assigned_teacher(school_id: object) -> tuple[Principal, SubjectClassAssignment, UUID]:
    """A teacher principal, with a profile assigned to a live offering of a fresh structure."""
    teacher_user, teacher = _staff_principal(school_id)
    with tenant_scope(school_id):  # type: ignore[arg-type]
        offering, _ = _structure(school_id)
        profile = StaffProfile.objects.create(
            school_id=school_id,
            user_id=teacher_user.id,
            first_name="Tunde",
            last_name="Obi",
        )
        assignment = TeacherAssignment.objects.create(
            school_id=school_id, staff=profile, subject_class_assignment=offering
        )
    return teacher, offering, assignment.id


def test_an_assignment_to_an_archived_offering_is_refused_and_the_row_survives(
    django_tx: None,
) -> None:
    """LOW-2/ADR-0017: archiving ends present authority but never deletes the assignment history."""
    school = make_school(f"acad-arch-off-{uuid4().hex[:8]}")
    teacher, offering, assignment_id = _assigned_teacher(school.id)
    admin = academics_actor(school.id)
    with tenant_scope(school.id):
        require_offering_assignment(teacher, offering_id=offering.id, now=NOW)

        services.archive_offering(admin, offering_id=offering.id, now=NOW)

        with pytest.raises(ForbiddenError):
            require_offering_assignment(teacher, offering_id=offering.id, now=NOW)
        assert TeacherAssignment.objects.filter(id=assignment_id).exists()


@pytest.mark.parametrize("target", ["session", "class", "subject"])
def test_archiving_the_offering_structure_revokes_present_authority(
    django_tx: None, target: str
) -> None:
    """LOW-2: the assignment survives, but present authority requires the whole structure to be live."""
    school = make_school(f"acad-arch-{target}-{uuid4().hex[:8]}")
    teacher, offering, assignment_id = _assigned_teacher(school.id)
    admin = academics_actor(school.id)
    with tenant_scope(school.id):
        require_offering_assignment(teacher, offering_id=offering.id, now=NOW)

        if target == "session":
            services.archive_session(admin, session_id=offering.session_id, now=NOW)
        elif target == "class":
            services.archive_class(admin, class_id=offering.school_class_id, now=NOW)
        else:
            services.archive_subject(admin, subject_id=offering.subject_id, now=NOW)

        with pytest.raises(ForbiddenError):
            require_offering_assignment(teacher, offering_id=offering.id, now=NOW)
        assert TeacherAssignment.objects.filter(id=assignment_id).exists()


def test_archiving_the_assigned_term_revokes_present_authority(django_tx: None) -> None:
    """LOW-2: an assignment bound to an archived term is not present authority."""
    school = make_school(f"acad-arch-term-{uuid4().hex[:8]}")
    teacher_user, teacher = _staff_principal(school.id)
    admin = academics_actor(school.id)
    with tenant_scope(school.id):
        offering, _ = _structure(school.id)
        term = services.create_term(
            admin,
            session_id=offering.session_id,
            name="First Term",
            order_index=1,
            starts_on=date(2026, 9, 1),
            ends_on=date(2026, 12, 15),
            now=NOW,
        )
        profile = StaffProfile.objects.create(
            school_id=school.id, user_id=teacher_user.id, first_name="Tunde", last_name="Obi"
        )
        assignment = TeacherAssignment.objects.create(
            school_id=school.id,
            staff=profile,
            subject_class_assignment=offering,
            term=term,
        )
        require_offering_assignment(teacher, offering_id=offering.id, now=NOW)

        services.archive_term(admin, term_id=term.id, now=NOW)

        with pytest.raises(ForbiddenError):
            require_offering_assignment(teacher, offering_id=offering.id, now=NOW)
        assert TeacherAssignment.objects.filter(id=assignment.id).exists()


def test_archiving_a_term_does_not_revoke_a_term_less_assignment(django_tx: None) -> None:
    """LOW-2: the liveness rule narrows present authority; it must not over-reach to term-less rows."""
    school = make_school(f"acad-arch-termless-{uuid4().hex[:8]}")
    teacher, offering, assignment_id = _assigned_teacher(school.id)
    admin = academics_actor(school.id)
    with tenant_scope(school.id):
        term = services.create_term(
            admin,
            session_id=offering.session_id,
            name="First Term",
            order_index=1,
            starts_on=date(2026, 9, 1),
            ends_on=date(2026, 12, 15),
            now=NOW,
        )
        services.archive_term(admin, term_id=term.id, now=NOW)

        require_offering_assignment(teacher, offering_id=offering.id, now=NOW)
        assert TeacherAssignment.objects.filter(id=assignment_id).exists()
