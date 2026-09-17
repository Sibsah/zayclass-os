"""Enrollment-domain authority: parent-to-child isolation and the staff-record boundary.

PRM-019  - a guardian reaches a child only through an active ``GuardianRelationship``. An unlinked
           guardian, an ended relationship, a guardian whose own record is restricted and a principal
           of another school are all refused with the same non-disclosing not-found, so the route
           cannot be used to enumerate children.
SEC-002  - Parent A cannot access another parent's child.
PRM-066  - a ``StaffProfile`` write confers no ``platform.*`` authority and no column references the
           control plane.
PRM-068  - ``StaffProfile.user`` must resolve to a ``User`` holding a staff ``SchoolMembership`` in
           the same school, enforced by the composite foreign key as well as by the service.

Every assertion runs against real PostgreSQL rows created under a bound tenant; nothing is mocked.
"""

from __future__ import annotations

import inspect
from datetime import date
from uuid import uuid4

import pytest
from django.db import IntegrityError, connection, transaction  # type: ignore[import-untyped]

from domains.academics.models import AcademicSession, SchoolClass
from domains.enrollment import services as enrollment_services
from domains.enrollment.models import (
    Enrollment,
    Guardian,
    GuardianRelationship,
    RestrictionState,
    StaffProfile,
    Student,
)
from domains.enrollment.policies import require_student_access
from platform_core.authorization.models import PlatformRoleAssignment
from platform_core.authorization.permissions import all_platform_codenames
from platform_core.common.errors import ForbiddenError, NotFoundError
from platform_core.identity.models import PlatformPrincipal, SchoolMembership, User
from tests.organization.support import (
    NOW,
    UNUSABLE,
    bind,
    grant_role,
    make_school,
    make_user,
    member,
    permissions_for,
    tenant_actor,
    tenant_scope,
)

VIEW_STUDENT_PROFILE = "enrollment.view_student_profile"
VIEW_LIST = "enrollment.view_student_list"
ASSIGN_TEACHER = "academics.assign_teacher"


def _membership(
    user: User,
    school_id: object,
    person_type: str,
    *,
    status: str = SchoolMembership.Status.ACTIVE,
) -> SchoolMembership:
    """A membership of a specific person type, reusing the shared staff-membership helper."""
    membership = member(user, school_id)  # type: ignore[arg-type]
    membership.person_type = person_type
    membership.status = status
    bind(school_id)  # type: ignore[arg-type]
    try:
        membership.save(update_fields=["person_type", "status"])
    finally:
        bind(None)
    return membership


def _new_child(school_id: object, *, admission: str | None = None) -> Student:
    """A student row, created under the caller's bound tenant."""
    return Student.objects.create(
        school_id=school_id,
        admission_number=admission or f"ADM-{uuid4().hex[:10]}",
        first_name="Child",
        last_name="One",
        date_of_birth=date(2015, 1, 1),
    )


def _principal(
    user: User, school_id: object, person_type: str, *, permission: str = VIEW_STUDENT_PROFILE
) -> object:
    membership = _membership(user, school_id, person_type)
    return tenant_actor(
        user,
        school_id,
        frozenset({permission}),
        membership=membership,  # type: ignore[arg-type]
    )


# --------------------------------------------------------------------------------------------------
# PRM-019 / SEC-002: a guardian's relationship is the sole basis of access to a child
# --------------------------------------------------------------------------------------------------


def test_an_active_guardian_relationship_reaches_the_child(django_tx: None) -> None:
    """PRM-019/SEC-002: an active relationship lets a guardian read that specific child."""
    school = make_school(f"parent-own-{uuid4().hex[:8]}")
    guardian_user = make_user()
    principal = _principal(guardian_user, school.id, SchoolMembership.PersonType.GUARDIAN)
    with tenant_scope(school.id):
        child = _new_child(school.id)
        guardian = Guardian.objects.create(
            school_id=school.id, user=guardian_user, full_name="Parent A"
        )
        GuardianRelationship.objects.create(
            school_id=school.id, student=child, guardian=guardian, relationship="parent"
        )
        result = enrollment_services.get_student(principal, student_id=child.id, now=NOW)  # type: ignore[arg-type]
    assert result.id == child.id


def test_parent_a_cannot_access_another_parents_child(django_tx: None) -> None:
    """PRM-019/SEC-002: Parent A is refused Parent B's child, with no distinguishing disclosure.

    The refusal for another family's real child is byte-identical to the refusal for an id that does
    not exist, so the response cannot be used as an existence oracle.
    """
    school = make_school(f"parent-cross-{uuid4().hex[:8]}")
    parent_b_user = make_user()
    principal_b = _principal(parent_b_user, school.id, SchoolMembership.PersonType.GUARDIAN)
    with tenant_scope(school.id):
        child_a = _new_child(school.id)
        guardian_a = Guardian.objects.create(
            school_id=school.id, user=make_user(), full_name="Parent A"
        )
        GuardianRelationship.objects.create(
            school_id=school.id, student=child_a, guardian=guardian_a, relationship="parent"
        )
        child_b = _new_child(school.id)
        guardian_b = Guardian.objects.create(
            school_id=school.id, user=parent_b_user, full_name="Parent B"
        )
        GuardianRelationship.objects.create(
            school_id=school.id, student=child_b, guardian=guardian_b, relationship="parent"
        )
        with pytest.raises(NotFoundError) as foreign_child:
            require_student_access(
                principal_b,
                student_id=child_a.id,
                now=NOW,  # type: ignore[arg-type]
            )
        with pytest.raises(NotFoundError) as absent_child:
            require_student_access(principal_b, student_id=uuid4(), now=NOW)  # type: ignore[arg-type]
    assert str(foreign_child.value) == str(absent_child.value) == "not found"


def test_an_ended_guardian_relationship_no_longer_reaches_the_child(django_tx: None) -> None:
    """PRM-019/SEC-002: setting ``is_active=False`` ends access without deleting the record."""
    school = make_school(f"parent-ended-{uuid4().hex[:8]}")
    guardian_user = make_user()
    principal = _principal(guardian_user, school.id, SchoolMembership.PersonType.GUARDIAN)
    with tenant_scope(school.id):
        child = _new_child(school.id)
        guardian = Guardian.objects.create(
            school_id=school.id, user=guardian_user, full_name="Parent A"
        )
        GuardianRelationship.objects.create(
            school_id=school.id,
            student=child,
            guardian=guardian,
            relationship="parent",
            is_active=False,
        )
        with pytest.raises(NotFoundError):
            require_student_access(principal, student_id=child.id, now=NOW)  # type: ignore[arg-type]


def test_a_restricted_guardian_is_refused_even_with_a_live_relationship(django_tx: None) -> None:
    """PRM-019/SEC-002: a guardian whose own restriction state is not active is refused."""
    school = make_school(f"parent-restricted-{uuid4().hex[:8]}")
    guardian_user = make_user()
    principal = _principal(guardian_user, school.id, SchoolMembership.PersonType.GUARDIAN)
    with tenant_scope(school.id):
        child = _new_child(school.id)
        guardian = Guardian.objects.create(
            school_id=school.id,
            user=guardian_user,
            full_name="Parent A",
            restriction_state=RestrictionState.RESTRICTED,
        )
        GuardianRelationship.objects.create(
            school_id=school.id, student=child, guardian=guardian, relationship="parent"
        )
        with pytest.raises(NotFoundError):
            require_student_access(principal, student_id=child.id, now=NOW)  # type: ignore[arg-type]


def test_a_guardian_of_another_school_cannot_reach_the_child(django_tx: None) -> None:
    """PRM-019/SEC-002: an otherwise valid guardian of School B cannot read School A's child."""
    school_a = make_school(f"parent-a-{uuid4().hex[:8]}")
    school_b = make_school(f"parent-b-{uuid4().hex[:8]}")
    with tenant_scope(school_a.id):
        child_a = _new_child(school_a.id)
    guardian_b_user = make_user()
    principal_b = _principal(guardian_b_user, school_b.id, SchoolMembership.PersonType.GUARDIAN)
    with tenant_scope(school_b.id), pytest.raises(NotFoundError):
        require_student_access(principal_b, student_id=child_a.id, now=NOW)  # type: ignore[arg-type]


def test_a_student_principal_has_no_self_access_path(django_tx: None) -> None:
    """PRM-019/SEC-002: with no ``STUDENT``-to-``User`` link, a student principal fails closed.

    ``ERD.md`` section 3 declares no link from a student record to a user account, so there is no
    self-access path to grant; the check refuses rather than guessing at one.
    """
    assert not any(
        getattr(field, "related_model", None) is User for field in Student._meta.get_fields()
    )
    school = make_school(f"student-self-{uuid4().hex[:8]}")
    student_user = make_user()
    principal = _principal(student_user, school.id, SchoolMembership.PersonType.STUDENT)
    with tenant_scope(school.id):
        child = _new_child(school.id)
        with pytest.raises(NotFoundError):
            require_student_access(principal, student_id=child.id, now=NOW)  # type: ignore[arg-type]


# --------------------------------------------------------------------------------------------------
# PRM-066: a staff record confers no platform authority
# --------------------------------------------------------------------------------------------------


def _administrator(school_id: object) -> object:
    user = make_user()
    membership = member(user, school_id)  # type: ignore[arg-type]
    grant_role(membership, (ASSIGN_TEACHER,), name="Staff administrators")
    return tenant_actor(
        user,
        school_id,
        permissions_for(membership),
        membership=membership,  # type: ignore[arg-type]
    )


def test_staff_profile_writes_confer_no_platform_authority(django_tx: None) -> None:
    """PRM-066: create and update change no platform standing and expose no control-plane column."""
    school = make_school(f"staff-noplat-{uuid4().hex[:8]}")
    admin = _administrator(school.id)
    target_user = make_user()
    target_membership = member(target_user, school.id)

    assert not any(
        "platform" in name
        for name in inspect.signature(enrollment_services.create_staff_profile).parameters
    )
    assert not any(
        getattr(field, "related_model", None) is PlatformPrincipal
        for field in StaffProfile._meta.get_fields()
    )
    assert not any(field.name.startswith("platform") for field in StaffProfile._meta.get_fields())

    platform_before = PlatformPrincipal.objects.count()
    platform_roles_before = PlatformRoleAssignment.objects.count()

    with tenant_scope(school.id):
        profile = enrollment_services.create_staff_profile(
            admin,  # type: ignore[arg-type]
            user_id=target_user.id,
            first_name="Ada",
            last_name="Obi",
            now=NOW,
        )
        enrollment_services.update_staff_profile(
            admin,  # type: ignore[arg-type]
            staff_profile_id=profile.id,
            first_name="Adaeze",
            now=NOW,
        )
        profile.refresh_from_db()
        assert profile.first_name == "Adaeze"
        assert isinstance(profile.user, User)
        assert not isinstance(profile.user, PlatformPrincipal)

    assert PlatformPrincipal.objects.count() == platform_before
    assert PlatformRoleAssignment.objects.count() == platform_roles_before
    assert all_platform_codenames() & permissions_for(target_membership) == frozenset()


# --------------------------------------------------------------------------------------------------
# PRM-068: the user must be a same-school staff member, at the service and at the database
# --------------------------------------------------------------------------------------------------


def _staff_profile_fk() -> dict[str, object] | None:
    with connection.cursor() as cursor:
        constraints = connection.introspection.get_constraints(cursor, "staff_profile")
    for spec in constraints.values():
        columns = spec.get("columns") or []
        foreign_key = spec.get("foreign_key")
        if (
            set(columns) == {"user_id", "school_id", "person_type"}
            and foreign_key is not None
            and foreign_key[0] == "school_membership"
        ):
            return spec
    return None


def test_staff_profile_requires_a_same_school_staff_membership(django_tx: None) -> None:
    """PRM-068: a non-staff user is refused by the service and by the composite database key."""
    school_a = make_school(f"staff-a-{uuid4().hex[:8]}")
    school_b = make_school(f"staff-b-{uuid4().hex[:8]}")
    admin = _administrator(school_a.id)

    without_membership = make_user()
    other_school_user = make_user()
    member(other_school_user, school_b.id)

    with tenant_scope(school_a.id):
        with pytest.raises(ForbiddenError):
            enrollment_services.create_staff_profile(
                admin,  # type: ignore[arg-type]
                user_id=without_membership.id,
                first_name="No",
                last_name="Membership",
                now=NOW,
            )
        with pytest.raises(ForbiddenError):
            enrollment_services.create_staff_profile(
                admin,  # type: ignore[arg-type]
                user_id=other_school_user.id,
                first_name="Other",
                last_name="School",
                now=NOW,
            )
        with transaction.atomic(), pytest.raises(IntegrityError):
            StaffProfile.objects.create(
                school_id=school_a.id,
                user_id=other_school_user.id,
                first_name="Other",
                last_name="School",
            )


def test_the_staff_profile_key_cannot_be_satisfied_by_a_platform_principal(django_tx: None) -> None:
    """PRM-068: the composite key targets ``school_membership``, which a platform principal lacks."""
    spec = _staff_profile_fk()
    assert spec is not None, "staff_profile has no composite membership foreign key"
    assert set(spec["columns"]) == {"user_id", "school_id", "person_type"}
    foreign_key = spec["foreign_key"]
    assert foreign_key[0] == "school_membership"
    assert not any(
        getattr(field, "related_model", None) is PlatformPrincipal
        for field in StaffProfile._meta.get_fields()
    )

    school = make_school(f"staff-platform-{uuid4().hex[:8]}")
    platform = PlatformPrincipal.objects.create(
        email=f"platform-{uuid4().hex[:10]}@example.com", password_hash=UNUSABLE
    )
    with tenant_scope(school.id), transaction.atomic(), pytest.raises(IntegrityError):
        StaffProfile.objects.create(
            school_id=school.id,
            user_id=platform.id,
            first_name="Platform",
            last_name="Principal",
        )


# --------------------------------------------------------------------------------------------------
# The enrollment listing: authorized by the list codename, or by the guardian relationship per child
# --------------------------------------------------------------------------------------------------


def _placement(school_id: object, student: Student | None = None) -> tuple[Student, Enrollment]:
    """A student's placement in one session and class, created under the caller's bound tenant."""
    session = AcademicSession.objects.create(
        school_id=school_id,
        name="2026/2027",
        starts_on=date(2026, 9, 1),
        ends_on=date(2027, 7, 31),
    )
    school_class = SchoolClass.objects.create(school_id=school_id, name="Class One", order_index=1)
    student = student or _new_child(school_id)
    enrollment = Enrollment.objects.create(
        school_id=school_id,
        student=student,
        session=session,
        school_class=school_class,
        status=Enrollment.Status.ACTIVE,
        enrolled_on=date(2026, 9, 1),
    )
    return student, enrollment


def test_listing_enrollments_requires_the_list_codename(django_tx: None) -> None:
    """PRM-016: the unscoped listing authorizes on ``enrollment.view_student_list``."""
    school = make_school(f"enroll-list-negative-{uuid4().hex[:8]}")
    guardian_user = make_user()
    principal = _principal(guardian_user, school.id, SchoolMembership.PersonType.GUARDIAN)
    with tenant_scope(school.id):
        _new_child(school.id)
        with pytest.raises(ForbiddenError):
            enrollment_services.list_enrollments(
                principal,  # type: ignore[arg-type]
                student_id=None,
                session_id=None,
                class_id=None,
                now=NOW,
            )


def test_listed_enrollments_are_bound_to_the_callers_school(django_tx: None) -> None:
    """TEN-009/PRM-017: another school's placement never enters the caller's listing."""
    school_a = make_school(f"enroll-a-{uuid4().hex[:8]}")
    school_b = make_school(f"enroll-b-{uuid4().hex[:8]}")
    principal_a = _principal(
        make_user(), school_a.id, SchoolMembership.PersonType.STAFF, permission=VIEW_LIST
    )
    with tenant_scope(school_a.id):
        _, enrollment_a = _placement(school_a.id)
    with tenant_scope(school_b.id):
        _, enrollment_b = _placement(school_b.id)
    with tenant_scope(school_a.id):
        rows = enrollment_services.list_enrollments(
            principal_a,  # type: ignore[arg-type]
            student_id=None,
            session_id=None,
            class_id=None,
            now=NOW,
        )
    ids = {row.id for row in rows}
    assert ids == {enrollment_a.id}
    assert enrollment_b.id not in ids


def test_listing_one_childs_enrollments_enforces_the_guardian_relationship(django_tx: None) -> None:
    """PRM-019/SEC-002: naming a student is a relationship check, and the refusal does not disclose.

    An unlinked guardian is refused with the same not-found as an absent id, so the route is not an
    existence oracle; the active relationship then admits exactly that child's placements.
    """
    school = make_school(f"enroll-child-{uuid4().hex[:8]}")
    guardian_user = make_user()
    guardian = _principal(guardian_user, school.id, SchoolMembership.PersonType.GUARDIAN)
    stranger = _principal(make_user(), school.id, SchoolMembership.PersonType.GUARDIAN)
    with tenant_scope(school.id):
        child = _new_child(school.id)
        _, enrollment = _placement(school.id, child)
        with pytest.raises(NotFoundError) as foreign_child:
            enrollment_services.list_enrollments(
                stranger,  # type: ignore[arg-type]
                student_id=child.id,
                session_id=None,
                class_id=None,
                now=NOW,
            )
        with pytest.raises(NotFoundError) as absent_child:
            enrollment_services.list_enrollments(
                stranger,  # type: ignore[arg-type]
                student_id=uuid4(),
                session_id=None,
                class_id=None,
                now=NOW,
            )
        assert str(foreign_child.value) == str(absent_child.value) == "not found"

        record = Guardian.objects.create(
            school_id=school.id, user=guardian_user, full_name="Parent A"
        )
        GuardianRelationship.objects.create(
            school_id=school.id, student=child, guardian=record, relationship="parent"
        )
        rows = enrollment_services.list_enrollments(
            guardian,  # type: ignore[arg-type]
            student_id=child.id,
            session_id=None,
            class_id=None,
            now=NOW,
        )
    assert [row.id for row in rows] == [enrollment.id]
