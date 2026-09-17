"""Prompt 9 configuration is reachable by the real initial School Owner (MEDIUM-2).

PRM-075  - owner authority is established only through an active membership and a role assignment
           carrying registered permission codenames; this proves the seeded owner template is what the
           real accepted Owner actually holds.
PRM-003  - a principal lacking the required codename is refused, which the negative case asserts.

Before the repair, every academics and enrollment management codename was marked `O` in the matrix and
granted to no role; Prompt 9 ships no role-administration surface, so the School-admin configuration
UI/API it delivered was unreachable by every real principal.

This test provisions a school, accepts the owner invitation through the real service, resolves the
owner principal's permissions from the **actual seeded owner template** (never a test-only
``grant_role`` shortcut), and drives the Prompt 9 configuration services. A staff member whose role
carries only the read codename is refused the same operations.
"""

from __future__ import annotations

from datetime import date
from uuid import UUID, uuid4

import pytest

from domains.academics import services as academics
from domains.enrollment import services as enrollment
from domains.enrollment.models import Enrollment
from domains.organization import services as organization
from platform_core.common.errors import ForbiddenError
from platform_core.identity.models import SchoolMembership, User
from tests.academics.support import VIEW, academics_actor
from tests.organization.support import (
    NOW,
    make_user,
    member,
    permissions_for,
    platform_actor,
    tenant_actor,
    tenant_scope,
)

PROVISION = "platform.provision_tenant"

REQUIRED_ACADEMICS = (
    "academics.manage_session_and_term",
    "academics.manage_class",
    "academics.manage_subject",
    "academics.manage_department",
    "academics.assign_teacher",
)
REQUIRED_ENROLLMENT = (
    "enrollment.create_student",
    "enrollment.edit_student",
    "enrollment.manage_guardian_relationship",
    "enrollment.withdraw_student",
    "enrollment.promote_students",
)


def _accepted_owner() -> tuple[UUID, User, SchoolMembership]:
    """Provision a school and accept its owner invitation through the real organization services."""
    actor, _ = platform_actor(PROVISION)
    provisioned = organization.provision_school_with_owner_invitation(
        actor,
        name="Prompt 9 School",
        slug=f"p9-{uuid4().hex[:10]}",
        recipient_email="owner@example.com",
        reason="initial provisioning",
        now=NOW,
    )
    user = make_user("owner@example.com")
    principal = tenant_actor(user, provisioned.school.id, frozenset())
    with tenant_scope(provisioned.school.id):
        organization.accept_owner_invitation(principal, token=provisioned.token, now=NOW)
        membership = SchoolMembership.objects.get(user=user, school_id=provisioned.school.id)
    return provisioned.school.id, user, membership


def test_the_seeded_owner_template_can_operate_prompt9_configuration(django_tx: None) -> None:
    """The initial Owner, with only the seeded template's authority, drives every Prompt 9 control."""
    school_id, user, membership = _accepted_owner()
    permissions = permissions_for(membership)
    for codename in REQUIRED_ACADEMICS + REQUIRED_ENROLLMENT:
        assert codename in permissions, codename

    owner = tenant_actor(user, school_id, permissions, membership=membership)
    staff_user = make_user()
    member(staff_user, school_id)

    with tenant_scope(school_id):
        department = academics.create_department(owner, name="Science", now=NOW)
        first = academics.create_session(
            owner,
            name="2026/2027",
            starts_on=date(2026, 9, 1),
            ends_on=date(2027, 7, 31),
            now=NOW,
        )
        second = academics.create_session(
            owner,
            name="2027/2028",
            starts_on=date(2027, 9, 1),
            ends_on=date(2028, 7, 31),
            now=NOW,
        )
        lower = academics.create_class(
            owner, name="JSS 1", order_index=1, department_id=department.id, now=NOW
        )
        upper = academics.create_class(
            owner, name="JSS 2", order_index=2, department_id=department.id, now=NOW
        )
        subject = academics.create_subject(owner, name="Mathematics", code="MTH", now=NOW)
        offering = academics.create_offering(
            owner,
            subject_id=subject.id,
            class_id=lower.id,
            arm_id=None,
            session_id=first.id,
            now=NOW,
        )
        profile = enrollment.create_staff_profile(
            owner,
            user_id=staff_user.id,
            first_name="Tunde",
            last_name="Obi",
            department_id=department.id,
            now=NOW,
        )
        assignment = academics.assign_teacher(
            owner, staff_id=profile.id, offering_id=offering.id, term_id=None, now=NOW
        )
        assert assignment.subject_class_assignment_id == offering.id

        student = enrollment.create_student(
            owner,
            admission_number=f"ADM-{uuid4().hex[:6]}",
            first_name="Ada",
            last_name="Okafor",
            date_of_birth=date(2013, 5, 1),
            now=NOW,
        )
        enrollment.update_student(owner, student_id=student.id, first_name="Adaeze", now=NOW)
        guardian = enrollment.create_guardian(
            owner, full_name="Parent Okafor", reason="recorded at admission", now=NOW
        )
        enrollment.link_guardian(
            owner,
            student_id=student.id,
            guardian_id=guardian.id,
            relationship="Mother",
            reason="primary contact",
            now=NOW,
        )
        placement = enrollment.enroll_student(
            owner,
            student_id=student.id,
            session_id=first.id,
            class_id=lower.id,
            enrolled_on=date(2026, 9, 1),
            now=NOW,
        )
        records = enrollment.promote_enrollments(
            owner,
            decisions=[
                enrollment.PromotionDecision(
                    enrollment_id=placement.id,
                    outcome=Enrollment.Status.PROMOTED,
                    to_session_id=second.id,
                    to_class_id=upper.id,
                )
            ],
            now=NOW,
        )
        successor = records[0].to_enrollment
        assert successor is not None
        enrollment.withdraw_student(
            owner, enrollment_id=successor.id, reason="family relocated", now=NOW
        )
        assert Enrollment.objects.get(id=successor.id).status == Enrollment.Status.WITHDRAWN


def test_an_ordinary_staff_principal_is_refused_the_same_configuration(django_tx: None) -> None:
    """A staff principal whose role lacks the management codenames cannot configure the school."""
    school_id, _, _ = _accepted_owner()
    viewer = academics_actor(school_id, (VIEW,))

    with tenant_scope(school_id):
        with pytest.raises(ForbiddenError):
            academics.create_department(viewer, name="Not allowed", now=NOW)
        with pytest.raises(ForbiddenError):
            academics.create_session(
                viewer,
                name="Not allowed",
                starts_on=date(2026, 9, 1),
                ends_on=date(2027, 7, 31),
                now=NOW,
            )
        with pytest.raises(ForbiddenError):
            enrollment.create_student(
                viewer,
                admission_number="ADM-DENIED",
                first_name="Ada",
                last_name="Okafor",
                date_of_birth=date(2013, 5, 1),
                now=NOW,
            )
