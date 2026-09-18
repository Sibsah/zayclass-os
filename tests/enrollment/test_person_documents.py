"""PROMPT 10 person documents: classified storage, signature intake and non-destructive revocation.

The suite proves the two-part authorization (canonical codename plus the subject's own object rule),
the byte-derived content type, the stream bound, the tenant-prefixed server-generated key, and that
revocation keeps the evidence. The store is an in-memory port double; the provider is not under test.
"""

from __future__ import annotations

import io
from datetime import date
from uuid import uuid4

import pytest

from domains.enrollment import documents, services
from domains.enrollment.models import PersonDocument
from platform_core.common.errors import ConflictError, ForbiddenError, NotFoundError
from tests.enrollment.support import MemoryDocumentStore, enrollment_actor, make_membership
from tests.organization.support import (
    NOW,
    STEP_UP,
    make_school,
    make_user,
    tenant_actor,
    tenant_scope,
)

MANAGE_PERSON_DOCUMENT = "documents.manage_person_document"
VIEW_PERSON_DOCUMENT = "documents.view_person_document"
MANAGE_GUARDIAN_PROFILE = "enrollment.manage_guardian_profile"
VIEW_GUARDIAN_PROFILE = "enrollment.view_guardian_profile"
CREATE_STUDENT = "enrollment.create_student"
VIEW_STUDENT_PROFILE = "enrollment.view_student_profile"
STAFF_VIEW_DIRECTORY = "staff.view_directory"

PDF = b"%PDF-1.7\n% fake pdf body\n"
PNG = b"\x89PNG\r\n\x1a\nfake png"
JPEG = b"\xff\xd8\xff\xe0fake jpeg"


def _staff(*codenames: str):  # type: ignore[no-untyped-def]
    school = make_school()
    actor = enrollment_actor(school.id, tuple(codenames))
    return school, actor


def _make_student(actor, admission: str = "") -> object:  # type: ignore[no-untyped-def]
    return services.create_student(
        actor,
        admission_number=admission or f"ADM-{uuid4().hex[:8]}",
        first_name="Ada",
        last_name="Okafor",
        date_of_birth=date(2014, 1, 1),
        now=NOW,
    )


def _make_guardian(actor, user_id=None):  # type: ignore[no-untyped-def]
    return services.create_guardian_profile(actor, full_name="Ada Okafor", user_id=user_id, now=NOW)


def _guardian_actor(school_id, guardian_id, user, *codenames: str):  # type: ignore[no-untyped-def]
    membership = make_membership(user, school_id, person_type="guardian")
    return tenant_actor(
        user,
        school_id,
        frozenset(codenames),
        membership=membership,
        mfa=True,
        step_up=STEP_UP,
    )


def test_attach_stores_under_a_tenant_prefixed_server_key(django_tx: None) -> None:
    school, actor = _staff(MANAGE_PERSON_DOCUMENT, MANAGE_GUARDIAN_PROFILE, VIEW_GUARDIAN_PROFILE)
    store = MemoryDocumentStore()
    with tenant_scope(school.id):
        guardian = _make_guardian(actor)
        document = documents.attach_person_document(
            actor,
            subject_kind="guardian",
            subject_id=guardian.id,
            title="Birth certificate",
            data=PDF,
            now=NOW,
            storage=store,
            reason="admission file",
        )
        assert store.keys == [document.object_key]
        assert document.object_key.startswith(f"{school.id}/")
        assert store.objects[document.object_key] == PDF
        assert document.content_type == "application/pdf"
        assert document.classification == PersonDocument.Classification.CONFIDENTIAL


def test_content_type_comes_from_bytes_not_the_name(django_tx: None) -> None:
    assert documents.detect_content_type(PDF) == ("application/pdf", "pdf")
    assert documents.detect_content_type(PNG) == ("image/png", "png")
    assert documents.detect_content_type(JPEG) == ("image/jpeg", "jpg")
    with pytest.raises(ConflictError):
        documents.detect_content_type(b"just some text pretending to be a document")
    with pytest.raises(ConflictError):
        documents.detect_content_type(b"")


def test_upload_bound_is_enforced_on_the_stream_not_a_header(django_tx: None) -> None:
    limit = documents.max_document_bytes()
    assert documents.read_document_upload(io.BytesIO(b"x" * limit)) == b"x" * limit
    with pytest.raises(ConflictError):
        documents.read_document_upload(io.BytesIO(b"x" * (limit + 1)))


def test_attach_requires_both_the_codename_and_the_subject_rule(django_tx: None) -> None:
    school, actor = _staff(MANAGE_GUARDIAN_PROFILE)
    store = MemoryDocumentStore()
    with tenant_scope(school.id):
        guardian = _make_guardian(actor)
        with pytest.raises(ForbiddenError):
            documents.attach_person_document(
                actor,
                subject_kind="guardian",
                subject_id=guardian.id,
                title="No codename",
                data=PDF,
                now=NOW,
                storage=store,
                reason="attempt",
            )
        assert store.keys == [], "no bytes are written when authorization fails"


def test_revoke_is_non_destructive_and_hides_the_download(django_tx: None) -> None:
    school, actor = _staff(
        MANAGE_PERSON_DOCUMENT, VIEW_PERSON_DOCUMENT, MANAGE_GUARDIAN_PROFILE, VIEW_GUARDIAN_PROFILE
    )
    store = MemoryDocumentStore()
    with tenant_scope(school.id):
        guardian = _make_guardian(actor)
        document = documents.attach_person_document(
            actor,
            subject_kind="guardian",
            subject_id=guardian.id,
            title="Birth certificate",
            data=PDF,
            now=NOW,
            storage=store,
            reason="admission file",
        )
        assert documents.document_download_url(
            actor, document_id=document.id, now=NOW, storage=store
        ).startswith("memory://")

        documents.revoke_person_document(
            actor, document_id=document.id, reason="superseded", now=NOW
        )
        assert (
            documents.list_person_documents(
                actor, subject_kind="guardian", subject_id=guardian.id, now=NOW
            )
            == []
        )
        with pytest.raises(NotFoundError):
            documents.document_download_url(actor, document_id=document.id, now=NOW, storage=store)
        row = PersonDocument.objects.get(id=document.id)
        assert row.revoked_at is not None
        assert row.revoked_reason == "superseded"
        assert store.removed == [], "revocation keeps the stored evidence"


def test_one_guardian_cannot_read_another_familys_document(django_tx: None) -> None:
    school, staff = _staff(
        MANAGE_PERSON_DOCUMENT,
        VIEW_PERSON_DOCUMENT,
        MANAGE_GUARDIAN_PROFILE,
        VIEW_GUARDIAN_PROFILE,
    )
    store = MemoryDocumentStore()
    mine_user = make_user()
    other_user = make_user()
    mine_actor = _guardian_actor(
        school.id, uuid4(), mine_user, VIEW_PERSON_DOCUMENT, VIEW_GUARDIAN_PROFILE
    )
    other_actor = _guardian_actor(
        school.id, uuid4(), other_user, VIEW_PERSON_DOCUMENT, VIEW_GUARDIAN_PROFILE
    )
    with tenant_scope(school.id):
        mine = _make_guardian(staff, user_id=mine_user.id)
        _make_guardian(staff, user_id=other_user.id)
        document = documents.attach_person_document(
            staff,
            subject_kind="guardian",
            subject_id=mine.id,
            title="My document",
            data=PNG,
            now=NOW,
            storage=store,
            reason="own file",
        )

        assert documents.document_download_url(
            mine_actor, document_id=document.id, now=NOW, storage=store
        )
        assert (
            len(
                documents.list_person_documents(
                    mine_actor, subject_kind="guardian", subject_id=mine.id, now=NOW
                )
            )
            == 1
        )

        with pytest.raises(NotFoundError):
            documents.list_person_documents(
                other_actor, subject_kind="guardian", subject_id=mine.id, now=NOW
            )
        with pytest.raises(NotFoundError):
            documents.document_download_url(
                other_actor, document_id=document.id, now=NOW, storage=store
            )


def test_manage_does_not_imply_view(django_tx: None) -> None:
    school, actor = _staff(MANAGE_PERSON_DOCUMENT, MANAGE_GUARDIAN_PROFILE, VIEW_GUARDIAN_PROFILE)
    store = MemoryDocumentStore()
    with tenant_scope(school.id):
        guardian = _make_guardian(actor)
        documents.attach_person_document(
            actor,
            subject_kind="guardian",
            subject_id=guardian.id,
            title="Birth certificate",
            data=PDF,
            now=NOW,
            storage=store,
            reason="admission file",
        )
        with pytest.raises(ForbiddenError):
            documents.list_person_documents(
                actor, subject_kind="guardian", subject_id=guardian.id, now=NOW
            )


def test_student_document_is_reachable_only_through_student_access(django_tx: None) -> None:
    school, actor = _staff(
        MANAGE_PERSON_DOCUMENT,
        VIEW_PERSON_DOCUMENT,
        CREATE_STUDENT,
        VIEW_STUDENT_PROFILE,
    )
    store = MemoryDocumentStore()
    guardian_actor = _guardian_actor(
        school.id, uuid4(), make_user(), VIEW_PERSON_DOCUMENT, VIEW_STUDENT_PROFILE
    )
    with tenant_scope(school.id):
        student = _make_student(actor)
        document = documents.attach_person_document(
            actor,
            subject_kind="student",
            subject_id=student.id,
            title="Immunisation record",
            data=JPEG,
            now=NOW,
            storage=store,
            reason="admission file",
        )
        with pytest.raises(NotFoundError):
            documents.list_person_documents(
                guardian_actor, subject_kind="student", subject_id=student.id, now=NOW
            )
        assert document.content_type == "image/jpeg"
