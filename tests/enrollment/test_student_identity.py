"""Student identity: the private portrait and the school-bound ID card (founder slice).

The suite proves the two-part authorization on the portrait (canonical ``enrollment.edit_student`` plus
the student's own object rule), the byte-derived content type, the size bound, the tenant-prefixed
server-generated key and the supersede-not-delete lifecycle; and, for the card, the opaque public id,
the one-active-card rule, non-destructive revoke/reissue, the QR payload carrying only that id, and the
placement derived from the current session's active enrollment. The store is an in-memory port double;
the provider is not under test.
"""

from __future__ import annotations

import io
from datetime import date
from uuid import UUID, uuid4

import pytest
from django.test import Client
from PIL import Image

from domains.academics import services as academics_services
from domains.enrollment import cards, photos, services
from domains.enrollment.models import Student, StudentCard, StudentPhoto
from platform_core.authorization.policies import Principal
from platform_core.common.errors import ConflictError, ForbiddenError, NotFoundError
from tests.academics.support import MANAGE_CLASS, MANAGE_SESSION_AND_TERM, academics_actor
from tests.enrollment.support import enrollment_actor
from tests.organization.support import NOW, make_school, tenant_scope

CREATE_STUDENT = "enrollment.create_student"
EDIT_STUDENT = "enrollment.edit_student"
VIEW_STUDENT_PROFILE = "enrollment.view_student_profile"

EDITOR = (CREATE_STUDENT, EDIT_STUDENT, VIEW_STUDENT_PROFILE)
VIEWER = (VIEW_STUDENT_PROFILE,)


class MemoryPhotoStore:
    """An in-memory ``StudentPhotoStorage`` that records the keys it was asked to write."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.keys: list[str] = []
        self.removed: list[str] = []

    def put(self, key: str, data: bytes, content_type: str) -> int:
        self.objects[key] = data
        self.keys.append(key)
        return len(data)

    def get(self, key: str, content_type: str) -> bytes:
        return self.objects[key]

    def remove(self, key: str) -> None:
        self.objects.pop(key, None)
        self.removed.append(key)


def _png(size: tuple[int, int] = (16, 16), colour: tuple[int, int, int] = (10, 20, 30)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, colour).save(buffer, format="PNG")
    return buffer.getvalue()


def _student(actor: Principal, *, admission: str = "") -> Student:
    return services.create_student(
        actor,
        admission_number=admission or f"ADM-{uuid4().hex[:8]}",
        first_name="Ada",
        last_name="Okafor",
        date_of_birth=date(2014, 1, 1),
        now=NOW,
    )


def _structure(school_id: UUID) -> Principal:
    return academics_actor(school_id, (MANAGE_SESSION_AND_TERM, MANAGE_CLASS))


def _place(
    actor: Principal, structure: Principal, student: object
) -> tuple[object, object, object]:
    session = academics_services.create_session(
        structure,
        name="2026/2027",
        starts_on=date(2026, 9, 1),
        ends_on=date(2027, 7, 31),
        is_current=True,
        now=NOW,
    )
    school_class = academics_services.create_class(
        structure, name="JSS 1", order_index=1, department_id=None, now=NOW
    )
    arm = academics_services.create_arm(structure, class_id=school_class.id, name="A", now=NOW)
    services.enroll_student(
        actor,
        student_id=student.id,
        session_id=session.id,
        class_id=school_class.id,
        arm_id=arm.id,
        enrolled_on=date(2026, 9, 1),
        now=NOW,
    )
    return session, school_class, arm


# Portrait ----------------------------------------------------------------------------------------


def test_set_photo_stores_under_a_tenant_prefixed_key_and_supersedes(django_tx: None) -> None:
    school = make_school()
    actor = enrollment_actor(school.id, EDITOR)
    store = MemoryPhotoStore()
    with tenant_scope(school.id):
        student = _student(actor)
        first = photos.set_student_photo(
            actor, student_id=student.id, data=_png(), now=NOW, storage=store
        )
        assert store.keys == [first.object_key]
        assert first.object_key.startswith(f"{school.id}/student-photo/")
        assert first.content_type == "image/png"
        assert first.classification == "SC-2"

        second = photos.set_student_photo(
            actor, student_id=student.id, data=_png(colour=(1, 2, 3)), now=NOW, storage=store
        )

        assert second.id != first.id
        current = photos.current_photo(student.id)
        assert current is not None and current.id == second.id
        first.refresh_from_db()
        assert first.superseded_at is not None
        # The superseded row is kept, so the record of what was on file survives (ADR-0017).
        assert StudentPhoto.objects.filter(student_id=student.id).count() == 2


def test_set_photo_requires_the_edit_authority(django_tx: None) -> None:
    school = make_school()
    editor = enrollment_actor(school.id, EDITOR)
    viewer = enrollment_actor(school.id, VIEWER)
    store = MemoryPhotoStore()
    with tenant_scope(school.id):
        student = _student(editor)
        with pytest.raises(ForbiddenError):
            photos.set_student_photo(
                viewer, student_id=student.id, data=_png(), now=NOW, storage=store
            )
        assert store.keys == []


def test_set_photo_is_not_found_for_another_schools_student(django_tx: None) -> None:
    school_a = make_school()
    school_b = make_school()
    actor_a = enrollment_actor(school_a.id, EDITOR)
    actor_b = enrollment_actor(school_b.id, EDITOR)
    store = MemoryPhotoStore()
    with tenant_scope(school_a.id):
        student = _student(actor_a)
    with tenant_scope(school_b.id):  # noqa: SIM117 - the two scopes are sequential, never nested
        with pytest.raises(NotFoundError):
            photos.set_student_photo(
                actor_b, student_id=student.id, data=_png(), now=NOW, storage=store
            )
    assert store.keys == []


def test_validate_refuses_a_non_image_and_an_svg() -> None:
    with pytest.raises(ConflictError):
        photos.validate_student_photo(b"not an image at all")
    with pytest.raises(ConflictError):
        photos.validate_student_photo(b"<svg xmlns='http://www.w3.org/2000/svg'></svg>")
    with pytest.raises(ConflictError):
        photos.validate_student_photo(b"")


def test_read_photo_streams_bytes_after_the_student_object_rule(django_tx: None) -> None:
    school = make_school()
    editor = enrollment_actor(school.id, EDITOR)
    viewer = enrollment_actor(school.id, VIEWER)
    store = MemoryPhotoStore()
    with tenant_scope(school.id):
        student = _student(editor)
        photos.set_student_photo(editor, student_id=student.id, data=_png(), now=NOW, storage=store)

        result = photos.read_student_photo(viewer, student_id=student.id, now=NOW, storage=store)
        assert result is not None
        data, content_type = result
        assert content_type == "image/png"
        assert data[:8] == b"\x89PNG\r\n\x1a\n"


def test_read_photo_requires_the_view_authority(django_tx: None) -> None:
    school = make_school()
    editor = enrollment_actor(school.id, EDITOR)
    store = MemoryPhotoStore()
    with tenant_scope(school.id):
        student = _student(editor)
        photos.set_student_photo(editor, student_id=student.id, data=_png(), now=NOW, storage=store)
        actor_without_view = enrollment_actor(school.id, (CREATE_STUDENT,))
        with pytest.raises(ForbiddenError):
            photos.read_student_photo(
                actor_without_view, student_id=student.id, now=NOW, storage=store
            )


def test_read_photo_returns_nothing_when_none_is_set(django_tx: None) -> None:
    school = make_school()
    actor = enrollment_actor(school.id, EDITOR)
    store = MemoryPhotoStore()
    with tenant_scope(school.id):
        student = _student(actor)
        assert (
            photos.read_student_photo(actor, student_id=student.id, now=NOW, storage=store) is None
        )


def test_photo_upload_bound_refuses_an_oversized_stream() -> None:
    limit = photos.max_photo_bytes()
    assert limit > 0
    oversized = io.BytesIO(b"x" * (limit + 1))
    with pytest.raises(ConflictError):
        photos.read_photo_upload(oversized)
    assert photos.read_photo_upload(io.BytesIO(b"x" * 16)) == b"x" * 16


# ID card -----------------------------------------------------------------------------------------


def test_issue_card_refuses_a_second_active_card(django_tx: None) -> None:
    school = make_school()
    actor = enrollment_actor(school.id, EDITOR)
    with tenant_scope(school.id):
        student = _student(actor)
        first = cards.issue_student_card(actor, student_id=student.id, now=NOW)
        assert first.status == StudentCard.Status.ACTIVE
        assert UUID(str(first.public_id))
        with pytest.raises(ConflictError):
            cards.issue_student_card(actor, student_id=student.id, now=NOW)


def test_reissue_revokes_the_previous_card_and_mints_a_new_public_id(django_tx: None) -> None:
    school = make_school()
    actor = enrollment_actor(school.id, EDITOR)
    with tenant_scope(school.id):
        student = _student(actor)
        first = cards.issue_student_card(actor, student_id=student.id, now=NOW)
        replacement = cards.reissue_student_card(
            actor, student_id=student.id, reason="lost", now=NOW
        )
        assert replacement.id != first.id
        assert replacement.public_id != first.public_id
        first.refresh_from_db()
        assert first.status == StudentCard.Status.REVOKED
        assert first.revoked_reason == "lost"
        assert cards.active_card(student.id).id == replacement.id
        # Both rows survive: a reissue is a new credential, never an edit (ADR-0017).
        assert StudentCard.objects.filter(student_id=student.id).count() == 2


def test_revoke_is_non_destructive_and_requires_a_reason(django_tx: None) -> None:
    school = make_school()
    actor = enrollment_actor(school.id, EDITOR)
    with tenant_scope(school.id):
        student = _student(actor)
        card = cards.issue_student_card(actor, student_id=student.id, now=NOW)
        with pytest.raises(ConflictError):
            cards.revoke_student_card(actor, student_id=student.id, reason="   ", now=NOW)
        revoked = cards.revoke_student_card(actor, student_id=student.id, reason="damaged", now=NOW)
        assert revoked.id == card.id
        assert cards.active_card(student.id) is None
        assert StudentCard.objects.filter(id=card.id).exists()
        with pytest.raises(NotFoundError):
            cards.revoke_student_card(actor, student_id=student.id, reason="again", now=NOW)


def test_card_mutations_require_the_edit_authority(django_tx: None) -> None:
    school = make_school()
    editor = enrollment_actor(school.id, EDITOR)
    viewer = enrollment_actor(school.id, VIEWER)
    with tenant_scope(school.id):
        student = _student(editor)
        with pytest.raises(ForbiddenError):
            cards.issue_student_card(viewer, student_id=student.id, now=NOW)
        assert cards.active_card(student.id) is None


def test_qr_payload_carries_only_the_opaque_public_id(django_tx: None) -> None:
    school = make_school()
    actor = enrollment_actor(school.id, EDITOR)
    with tenant_scope(school.id):
        student = _student(actor, admission="ADM-SECRET-1")
        card = cards.issue_student_card(actor, student_id=student.id, now=NOW)
        svg = cards.qr_svg(str(card.public_id))
        assert svg.startswith("<svg")
        # The payload is opaque: only the card's random id is encoded, and nothing about the student
        # or the admission number appears in the rendered code.
        assert "ADM-SECRET-1" not in svg
        assert str(student.id) not in svg
        # The code is a function of the card id alone, so two cards do not share one.
        assert cards.qr_svg(str(uuid4())) != svg


def test_build_id_card_derives_placement_from_the_current_session(django_tx: None) -> None:
    school = make_school()
    actor = enrollment_actor(school.id, EDITOR)
    structure = _structure(school.id)
    with tenant_scope(school.id):
        student = _student(actor)
        view = cards.build_id_card(actor, student_id=student.id, now=NOW)
        assert view.card is None
        assert view.has_photo is False
        assert view.placement is None

        _session, _class, _arm = _place(actor, structure, student)
        view = cards.build_id_card(actor, student_id=student.id, now=NOW)
        assert view.placement is not None
        assert (view.placement.class_name, view.placement.arm_name) == ("JSS 1", "A")
        assert view.placement.session_name == "2026/2027"


def test_build_id_card_reports_a_set_portrait(django_tx: None) -> None:
    school = make_school()
    actor = enrollment_actor(school.id, EDITOR)
    store = MemoryPhotoStore()
    with tenant_scope(school.id):
        student = _student(actor)
        photos.set_student_photo(actor, student_id=student.id, data=_png(), now=NOW, storage=store)
        view = cards.build_id_card(actor, student_id=student.id, now=NOW)
        assert view.has_photo is True
        assert view.full_name == "Ada Okafor"
        assert view.admission_number == student.admission_number


def test_identity_routes_fail_closed_without_a_session(django_tx: None) -> None:
    """PRM: a sensitive route is not reachable by an anonymous caller; every verb answers 401."""
    student_id = uuid4()
    client = Client()
    base = f"/api/v1/enrollment/students/{student_id}"
    assert client.get(f"{base}/card").status_code == 401
    assert client.post(f"{base}/card").status_code == 401
    assert (
        client.post(
            f"{base}/card/reissue", {"reason": "x"}, content_type="application/json"
        ).status_code
        == 401
    )
    assert (
        client.post(
            f"{base}/card/revoke", {"reason": "x"}, content_type="application/json"
        ).status_code
        == 401
    )
    assert client.get(f"{base}/card/qr.svg").status_code == 401
    assert client.get(f"{base}/photo").status_code == 401
    assert client.post(f"{base}/photo").status_code == 401
