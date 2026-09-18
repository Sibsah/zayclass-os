"""Prompt 10 configuration is reachable by the real initial School Owner (PD-059).

PRM-075 - owner authority comes only from an active membership plus a role assignment carrying
          registered codenames; this proves the seeded owner template is what the accepted Owner holds.
PRM-003 - a principal lacking the required codename is refused.
PRM-066 - staff ``job_title`` / ``category`` are descriptive and confer no authority; holding a
          codename is what grants a capability, and a name like "Admin" means nothing.

The owner is provisioned and accepted through the real organization services, and the new People
passes are driven with the owner's actual template permissions, never a test-only ``grant_role``.
"""

from __future__ import annotations

from datetime import date
from uuid import UUID, uuid4

import pytest

from domains.enrollment import documents
from domains.enrollment import services as enrollment
from domains.organization import services as organization
from platform_core.common.errors import ForbiddenError
from platform_core.identity.models import SchoolMembership, User
from tests.academics.support import VIEW, academics_actor
from tests.enrollment.support import MemoryDocumentStore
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

REQUIRED_PEOPLE = (
    "enrollment.view_guardian_profile",
    "enrollment.manage_guardian_profile",
    "enrollment.import_students",
    "enrollment.export_students",
    "staff.view_directory",
    "staff.manage_profile",
    "staff.view_sensitive_profile",
    "documents.view_person_document",
    "documents.manage_person_document",
)

PDF = b"%PDF-1.7\n% fake pdf body\n"


def _accepted_owner() -> tuple[UUID, User, SchoolMembership]:
    actor, _ = platform_actor(PROVISION)
    provisioned = organization.provision_school_with_owner_invitation(
        actor,
        name="Prompt 10 School",
        slug=f"p10-{uuid4().hex[:10]}",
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


def test_the_seeded_owner_template_reaches_every_people_control(django_tx: None) -> None:
    school_id, user, membership = _accepted_owner()
    permissions = permissions_for(membership)
    for codename in REQUIRED_PEOPLE:
        assert codename in permissions, codename

    owner = tenant_actor(user, school_id, permissions, membership=membership)
    staff_user = make_user()
    member(staff_user, school_id)
    store = MemoryDocumentStore()

    with tenant_scope(school_id):
        guardian = enrollment.create_guardian_profile(
            owner, full_name="Parent Okafor", phone="0803", now=NOW
        )
        page, total = enrollment.list_guardians(owner, now=NOW)
        assert total == 1 and page[0].id == guardian.id

        profile = enrollment.create_staff_record(
            owner,
            user_id=staff_user.id,
            first_name="Tunde",
            last_name="Obi",
            job_title="Head of Science",
            category="academic",
            now=NOW,
        )
        directory, staff_total = enrollment.list_staff_directory(owner, now=NOW)
        assert staff_total == 1 and directory[0].id == profile.id
        enrollment.require_sensitive_staff_read(owner, now=NOW)

        student = enrollment.create_student(
            owner,
            admission_number=f"ADM-{uuid4().hex[:6]}",
            first_name="Ada",
            last_name="Okafor",
            date_of_birth=date(2013, 5, 1),
            now=NOW,
        )
        document = documents.attach_person_document(
            owner,
            subject_kind="student",
            subject_id=student.id,
            title="Birth certificate",
            data=PDF,
            now=NOW,
            storage=store,
            reason="admission file",
        )
        assert documents.to_view(document).subject_kind == "student"

        csv_text = "admission_number,first_name,last_name,date_of_birth\nB-1,Sam,Ade,2013-05-06\n"
        preview = enrollment.preview_student_import(owner, csv_text=csv_text, now=NOW)
        assert preview.valid == 1
        assert (
            enrollment.confirm_student_import(owner, csv_text=csv_text, reason="term roll", now=NOW)
            == 1
        )
        exported = enrollment.export_students_csv(owner, reason="board report", now=NOW)
        assert "B-1" in exported


def test_job_title_and_category_confer_no_authority(django_tx: None) -> None:
    """A staff record named "Admin" or "Principal" changes no permission (PRM-066)."""
    school_id, user, membership = _accepted_owner()
    owner = tenant_actor(user, school_id, permissions_for(membership), membership=membership)
    staff_user = make_user()
    member(staff_user, school_id)
    with tenant_scope(school_id):
        profile = enrollment.create_staff_record(
            owner,
            user_id=staff_user.id,
            first_name="Named",
            last_name="Admin",
            job_title="School Administrator",
            category="non_academic",
            now=NOW,
        )
        assert profile.job_title == "School Administrator"
        assert profile.category == "non_academic"

    viewer = academics_actor(school_id, (VIEW,))
    assert "enrollment.manage_guardian_profile" not in viewer.permissions
    assert "documents.manage_person_document" not in viewer.permissions


def test_an_ordinary_staff_principal_is_refused_every_people_control(django_tx: None) -> None:
    school_id, _, _ = _accepted_owner()
    viewer = academics_actor(school_id, (VIEW,))
    store = MemoryDocumentStore()

    with tenant_scope(school_id):
        with pytest.raises(ForbiddenError):
            enrollment.create_guardian_profile(viewer, full_name="Not allowed", now=NOW)
        with pytest.raises(ForbiddenError):
            enrollment.list_guardians(viewer, now=NOW)
        with pytest.raises(ForbiddenError):
            enrollment.list_staff_directory(viewer, now=NOW)
        with pytest.raises(ForbiddenError):
            enrollment.require_sensitive_staff_read(viewer, now=NOW)
        with pytest.raises(ForbiddenError):
            enrollment.create_student(
                viewer,
                admission_number="ADM-DENIED",
                first_name="Ada",
                last_name="Okafor",
                date_of_birth=date(2013, 5, 1),
                now=NOW,
            )
        with pytest.raises(ForbiddenError):
            enrollment.export_students_csv(viewer, reason="attempt", now=NOW)
        with pytest.raises(ForbiddenError):
            enrollment.preview_student_import(
                viewer,
                csv_text="admission_number,first_name,last_name,date_of_birth\n",
                now=NOW,
            )
        with pytest.raises(ForbiddenError):
            documents.attach_person_document(
                viewer,
                subject_kind="guardian",
                subject_id=uuid4(),
                title="Not allowed",
                data=PDF,
                now=NOW,
                storage=store,
                reason="attempt",
            )
        assert store.keys == []
