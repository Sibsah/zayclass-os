"""Tenant-plane person-document endpoints (PROMPT 10).

A person document is private ``SC-2`` content: the handlers never return bytes. An upload is validated and
stored through the enrollment domain's classified-store port; a download is a short-lived signed reference
minted only after the domain re-checks the caller's authority against the person the document belongs to.
The bound school comes from the resolved tenant context, never from a request field, and no handler does an
ORM query or decides a permission itself (ARC-006, ADR-0013).
"""

from __future__ import annotations

from typing import Any, cast
from uuid import UUID

from django.http import HttpRequest  # type: ignore[import-untyped]
from ninja import File, Form, Router, Schema, UploadedFile

from domains.enrollment import documents as documents_service
from platform_core.authorization import security_context
from platform_core.common.errors import UnauthorizedError
from platform_core.identity.authentication import utcnow
from platform_core.storage.runtime import classified_store

router = Router(tags=["documents"])


class PersonDocumentIn(Schema):
    subject_kind: str
    subject_id: UUID
    title: str
    reason: str
    category: str = ""


class DocumentRevokeIn(Schema):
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


def _store() -> Any:
    store = classified_store()
    if store is None:
        raise RuntimeError("document storage is not configured")
    return store


def _document_payload(document: Any) -> dict[str, Any]:
    view = documents_service.to_view(document)
    return {
        "id": str(view.id),
        "subject_kind": view.subject_kind,
        "subject_id": str(view.subject_id),
        "title": view.title,
        "category": view.category,
        "content_type": view.content_type,
        "size_bytes": view.size_bytes,
        "classification": view.classification,
        "uploaded_at": view.uploaded_at.isoformat(),
    }


@router.get("/person")
def list_person_documents(
    request: HttpRequest, subject_kind: str, subject_id: UUID
) -> dict[str, Any]:
    """List a person's active documents, after the person's own object-level check."""
    documents = documents_service.list_person_documents(
        _principal(request),
        subject_kind=subject_kind,
        subject_id=subject_id,
        now=utcnow(),
    )
    return {"documents": [_document_payload(document) for document in documents]}


@router.post("/person")
def attach_person_document(
    request: HttpRequest, data: Form[PersonDocumentIn], file: File[UploadedFile]
) -> dict[str, Any]:
    """Validate, store and register a classified document against one person."""
    document = documents_service.attach_person_document(
        _principal(request),
        subject_kind=data.subject_kind,
        subject_id=data.subject_id,
        title=data.title,
        category=data.category,
        reason=data.reason,
        data=documents_service.read_document_upload(file),
        now=utcnow(),
        storage=_store(),
    )
    return _document_payload(document)


@router.get("/person/{document_id}/download")
def download_person_document(request: HttpRequest, document_id: UUID) -> dict[str, Any]:
    """Mint a short-lived signed reference to one active document. The bytes are never returned here."""
    url = documents_service.document_download_url(
        _principal(request),
        document_id=document_id,
        now=utcnow(),
        storage=_store(),
    )
    return {"url": url}


@router.post("/person/{document_id}/revoke")
def revoke_person_document(
    request: HttpRequest, document_id: UUID, payload: DocumentRevokeIn
) -> dict[str, Any]:
    """Revoke a document's access non-destructively; the metadata and evidence survive."""
    document = documents_service.revoke_person_document(
        _principal(request),
        document_id=document_id,
        reason=payload.reason,
        now=utcnow(),
    )
    return _document_payload(document)
