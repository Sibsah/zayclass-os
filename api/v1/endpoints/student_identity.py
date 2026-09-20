"""Tenant-plane student identity endpoints: the private portrait and the ID card (founder slice).

A portrait is ``SC-2`` CONFIDENTIAL: an upload is validated and re-encoded by the enrollment domain, and
the bytes leave only through an authorized read that re-checks the caller can reach *this* student. The ID
card is a credential resolved from authoritative rows; its QR encodes only the card's opaque public id, so
possession of a code authorizes nothing. Every handler delegates to the domain, does not query the ORM and
does not decide a permission itself (ARC-006, ADR-0013). The bound school comes from the resolved tenant
context, never from the request body.
"""

from __future__ import annotations

from typing import Any, cast
from uuid import UUID

from django.http import HttpRequest, HttpResponse  # type: ignore[import-untyped]
from ninja import File, Router, Schema, UploadedFile

from domains.enrollment import cards as cards_service
from domains.enrollment import photos as photos_service
from platform_core.authorization import security_context
from platform_core.common.errors import NotFoundError, UnauthorizedError
from platform_core.identity.authentication import utcnow
from platform_core.storage.runtime import private_image_store

router = Router(tags=["student-identity"])


class CardReasonIn(Schema):
    reason: str


def _require_session(request: HttpRequest) -> Any:
    session = getattr(request, "auth_session", None)
    if session is None:
        raise UnauthorizedError("Authentication required")
    return session


def _bound_school_id(request: HttpRequest) -> UUID:
    school_id = getattr(request, "active_school_id", None) or getattr(
        getattr(request, "tenant", None), "school_id", None
    )
    if school_id is None:
        raise UnauthorizedError("Authentication required")
    return cast(UUID, school_id)


def _principal(request: HttpRequest) -> Any:
    return security_context.tenant_principal_from_session(
        session=_require_session(request), school_id=_bound_school_id(request), now=utcnow()
    )


def _image_store() -> Any:
    store = private_image_store()
    if store is None:
        raise RuntimeError("student photo storage is not configured")
    return store


def _photo_payload(photo: Any) -> dict[str, Any]:
    return {
        "content_type": photo.content_type,
        "size_bytes": photo.size_bytes,
        "width": photo.width,
        "height": photo.height,
        "classification": photo.classification,
        "uploaded_at": photo.uploaded_at.isoformat(),
    }


def _card_payload(card: cards_service.StudentCardView | None) -> dict[str, Any] | None:
    if card is None:
        return None
    return {
        "id": str(card.id),
        "public_id": card.public_id,
        "status": card.status,
        "issued_at": card.issued_at.isoformat(),
        "revoked_at": card.revoked_at.isoformat() if card.revoked_at else None,
    }


def _id_card_payload(view: cards_service.StudentIdCard) -> dict[str, Any]:
    return {
        "student_id": str(view.student_id),
        "full_name": view.full_name,
        "admission_number": view.admission_number,
        "admission_year": view.admission_year,
        "has_photo": view.has_photo,
        "placement": (
            {
                "class_name": view.placement.class_name,
                "arm_name": view.placement.arm_name,
                "session_name": view.placement.session_name,
            }
            if view.placement is not None
            else None
        ),
        "card": _card_payload(view.card),
    }


@router.post("/students/{student_id}/photo")
def set_student_photo(
    request: HttpRequest, student_id: UUID, file: File[UploadedFile]
) -> dict[str, Any]:
    """Set the student's current portrait; the previous one is superseded, never deleted."""
    photo = photos_service.set_student_photo(
        _principal(request),
        student_id=student_id,
        data=photos_service.read_photo_upload(file),
        now=utcnow(),
        storage=_image_store(),
    )
    return _photo_payload(photo)


@router.get("/students/{student_id}/photo")
def read_student_photo(request: HttpRequest, student_id: UUID) -> HttpResponse:
    """Stream the current portrait after the student object rule, or a non-disclosing not-found."""
    result = photos_service.read_student_photo(
        _principal(request),
        student_id=student_id,
        now=utcnow(),
        storage=_image_store(),
    )
    if result is None:
        raise NotFoundError("not found")
    data, content_type = result
    response = HttpResponse(data, content_type=content_type)
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@router.get("/students/{student_id}/card")
def get_student_id_card(request: HttpRequest, student_id: UUID) -> dict[str, Any]:
    """The card surface: authoritative identity, current placement, active-card state."""
    view = cards_service.build_id_card(_principal(request), student_id=student_id, now=utcnow())
    return _id_card_payload(view)


@router.post("/students/{student_id}/card")
def issue_student_id_card(request: HttpRequest, student_id: UUID) -> dict[str, Any]:
    """Issue a first active card, refusing when one already exists."""
    card = cards_service.issue_student_card(
        _principal(request), student_id=student_id, now=utcnow()
    )
    return cast("dict[str, Any]", _card_payload(cards_service.to_view(card)))


@router.post("/students/{student_id}/card/reissue")
def reissue_student_id_card(
    request: HttpRequest, student_id: UUID, payload: CardReasonIn
) -> dict[str, Any]:
    """Invalidate the active card and issue a replacement; the old row survives."""
    card = cards_service.reissue_student_card(
        _principal(request), student_id=student_id, reason=payload.reason, now=utcnow()
    )
    return cast("dict[str, Any]", _card_payload(cards_service.to_view(card)))


@router.post("/students/{student_id}/card/revoke")
def revoke_student_id_card(
    request: HttpRequest, student_id: UUID, payload: CardReasonIn
) -> dict[str, Any]:
    """Revoke the active card non-destructively; the record of the card survives."""
    card = cards_service.revoke_student_card(
        _principal(request), student_id=student_id, reason=payload.reason, now=utcnow()
    )
    return cast("dict[str, Any]", _card_payload(cards_service.to_view(card)))


@router.get("/students/{student_id}/card/qr.svg")
def student_id_card_qr(request: HttpRequest, student_id: UUID) -> HttpResponse:
    """Render the active card's opaque id as an SVG QR code, after the student object rule."""
    view = cards_service.build_id_card(_principal(request), student_id=student_id, now=utcnow())
    if view.card is None:
        raise NotFoundError("not found")
    response = HttpResponse(cards_service.qr_svg(view.card.public_id), content_type="image/svg+xml")
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response
