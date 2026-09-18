"""Person documents: private, classified stored files attached to a Student, Guardian or StaffProfile.

A person document is ``SC-2`` (CONFIDENTIAL, ``docs/security/ASSUME-BREACH.md`` section 10). It is never
public and never served inline: the bytes are written through a domain-owned ``PersonDocumentStorage``
port, the client receives only a short-lived signed reference, and the metadata row records what was
stored, by whom, and when it was revoked. Revocation is non-destructive (ADR-0017): the metadata and the
stored evidence survive because a revoked document is still part of the record.

The accepted formats are PDF, PNG and JPEG, decided from the bytes rather than from the declared filename
or content type, and served as an attachment under that server-derived type. The class is contained: a
document reaches a client only through the download reference. The intake control is the signature check
plus the byte limit rather than a full transcode; that is the honest boundary for this phase and it is
recorded rather than overstated.

Authorization is two-part and both parts run before any byte is read or written: the caller holds the
canonical codename (``documents.manage_person_document`` to attach or revoke, with step-up and a typed
reason; ``documents.view_person_document`` to read metadata or mint a reference), and the caller can
reach the *person* the document belongs to through that person's own object-level rule
(``policies.require_person_subject_access``). A person-document permission grants nothing over exam
questions, safeguarding evidence, health records, finance documents or any other classified storage.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import BinaryIO, Protocol, cast
from uuid import UUID, uuid4

from django.conf import settings  # type: ignore[import-untyped]
from django.db import transaction  # type: ignore[import-untyped]

from domains.enrollment import events
from domains.enrollment.events import SecurityEventSink
from domains.enrollment.models import PersonDocument
from domains.enrollment.policies import authorize_tenant, require_person_subject_access
from platform_core.authorization.policies import Principal
from platform_core.common.errors import ConflictError, NotFoundError
from platform_core.storage.keys import tenant_object_key
from platform_core.tenancy.context import require_tenant

MANAGE_PERSON_DOCUMENT = "documents.manage_person_document"
VIEW_PERSON_DOCUMENT = "documents.view_person_document"

# Subject kind as the caller names it, mapped to the PersonDocument foreign-key field.
_SUBJECT_FIELDS: dict[str, str] = {
    "student": "student",
    "guardian": "guardian",
    "staff": "staff_profile",
}

_DOWNLOAD_TTL_SECONDS = 300

# Bytes, not names. A PDF header, a PNG signature and a JPEG SOI are the only accepted starts; a file
# that does not begin with one of them is refused regardless of what its extension or Content-Type say.
_SIGNATURES: tuple[tuple[bytes, str, str], ...] = (
    (b"%PDF-", "application/pdf", "pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png", "png"),
    (b"\xff\xd8\xff", "image/jpeg", "jpg"),
)


class PersonDocumentStorage(Protocol):
    """The byte store the enrollment domain needs for classified person documents.

    Three methods only: write, mint a short-lived download reference, and remove. The domain never sees
    a provider type and never builds a public URL; the composition root supplies the adapter and the
    classification.
    """

    def put(self, key: str, data: bytes, content_type: str) -> int: ...

    def sign_download(self, key: str, content_type: str, ttl_seconds: int) -> str: ...

    def remove(self, key: str) -> None: ...


def _max_bytes() -> int:
    return int(getattr(settings, "PERSON_DOCUMENT_MAX_BYTES", 10 * 1024 * 1024))


def max_document_bytes() -> int:
    """The accepted upload size, public so a request boundary can reject a declared-oversize body."""
    return _max_bytes()


def read_document_upload(stream: BinaryIO) -> bytes:
    """Read at most the accepted size plus one sentinel byte, and refuse an over-limit stream.

    The bound is on the stream, not on a client-supplied ``Content-Length``, so a missing or dishonest
    length cannot make the process read an unbounded body. The sentinel byte is what detects the
    over-limit case without reading the whole stream.
    """
    limit = _max_bytes()
    chunks = bytearray()
    while len(chunks) <= limit:
        block = stream.read(limit + 1 - len(chunks))
        if not block:
            break
        chunks.extend(block)
    if len(chunks) > limit:
        raise ConflictError("document upload exceeds the accepted size")
    return bytes(chunks)


def detect_content_type(data: bytes) -> tuple[str, str]:
    """Return ``(content_type, extension)`` for an accepted document, or refuse it."""
    if not data:
        raise ConflictError("document is not a supported file type")
    for signature, content_type, extension in _SIGNATURES:
        if data.startswith(signature):
            return content_type, extension
    raise ConflictError("document is not a supported file type")


@dataclass(frozen=True, slots=True)
class DocumentView:
    """The minimal metadata a client may see. The binary is never included."""

    id: UUID
    subject_kind: str
    subject_id: UUID
    title: str
    category: str
    content_type: str
    size_bytes: int
    classification: str
    uploaded_at: datetime


def _subject_ref(document: PersonDocument) -> tuple[str, UUID]:
    if document.student_id is not None:
        return "student", cast("UUID", document.student_id)
    if document.guardian_id is not None:
        return "guardian", cast("UUID", document.guardian_id)
    if document.staff_profile_id is not None:
        return "staff", cast("UUID", document.staff_profile_id)
    raise NotFoundError("not found")


def _require_reason(reason: str) -> str:
    reason = reason.strip()
    if not reason:
        raise ConflictError("a typed reason is required for this document operation")
    return reason


def _authorize_subject(
    principal: Principal, *, subject_kind: str, subject_id: UUID, now: datetime
) -> None:
    if subject_kind not in _SUBJECT_FIELDS:
        raise NotFoundError("not found")
    require_person_subject_access(
        principal, subject_kind=subject_kind, subject_id=subject_id, now=now
    )


def attach_person_document(
    principal: Principal,
    *,
    subject_kind: str,
    subject_id: UUID,
    title: str,
    data: bytes,
    now: datetime,
    storage: PersonDocumentStorage,
    reason: str,
    category: str = "",
    events_sink: SecurityEventSink | None = None,
) -> PersonDocument:
    """Validate, store and register a classified document against one person.

    Authorization and the subject's own object rule run first, then the bytes are validated and written,
    then the metadata row is created. The object is written before the row so a failure leaves at most an
    unreferenced object rather than a row pointing at nothing, and any failure after the write removes it.
    """
    school_id = require_tenant().school_id
    authorize_tenant(principal, MANAGE_PERSON_DOCUMENT, object_school_id=school_id, now=now)
    _authorize_subject(principal, subject_kind=subject_kind, subject_id=subject_id, now=now)
    reason = _require_reason(reason)
    if not title.strip():
        raise ConflictError("a document title is required")
    content_type, extension = detect_content_type(data)
    if len(data) > _max_bytes():
        raise ConflictError("document upload exceeds the accepted size")

    key = tenant_object_key("person-document", uuid4(), f"document.{extension}")
    storage.put(key, data, content_type)
    try:
        with transaction.atomic():
            document: PersonDocument = PersonDocument.objects.create(
                school_id=school_id,
                title=title.strip(),
                category=category.strip(),
                object_key=key,
                content_type=content_type,
                size_bytes=len(data),
                classification=PersonDocument.Classification.CONFIDENTIAL,
                uploaded_by=principal.user.id if principal.user is not None else None,
                uploaded_at=now,
                **{f"{_SUBJECT_FIELDS[subject_kind]}_id": subject_id},
            )
    except BaseException:
        storage.remove(key)
        raise
    events.emit(
        events_sink,
        events.PERSON_DOCUMENT_ATTACHED,
        occurred_at=now,
        school_id=school_id,
        actor_kind="tenant",
        actor_id=principal.user.id if principal.user is not None else None,
        entity_id=document.id,
        reason=reason,
    )
    return document


def list_person_documents(
    principal: Principal, *, subject_kind: str, subject_id: UUID, now: datetime
) -> list[PersonDocument]:
    """Active documents for one person. Revoked documents are history and are not listed to callers."""
    school_id = require_tenant().school_id
    authorize_tenant(principal, VIEW_PERSON_DOCUMENT, object_school_id=school_id, now=now)
    _authorize_subject(principal, subject_kind=subject_kind, subject_id=subject_id, now=now)
    return list(
        PersonDocument.objects.filter(
            school_id=school_id,
            revoked_at__isnull=True,
            **{f"{_SUBJECT_FIELDS[subject_kind]}_id": subject_id},
        ).order_by("uploaded_at", "id")[:MAX_LIST]
    )


def document_download_url(
    principal: Principal, *, document_id: UUID, now: datetime, storage: PersonDocumentStorage
) -> str:
    """Mint a short-lived signed reference to one active document, after both authorization parts."""
    document = _find_document(document_id)
    subject_kind, subject_id = _subject_ref(document)
    school_id = require_tenant().school_id
    authorize_tenant(principal, VIEW_PERSON_DOCUMENT, object_school_id=school_id, now=now)
    _authorize_subject(principal, subject_kind=subject_kind, subject_id=subject_id, now=now)
    if document.revoked_at is not None:
        raise NotFoundError("not found")
    return storage.sign_download(document.object_key, document.content_type, _DOWNLOAD_TTL_SECONDS)


def revoke_person_document(
    principal: Principal,
    *,
    document_id: UUID,
    reason: str,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> PersonDocument:
    """Revoke a document's access non-destructively, keeping the metadata and evidence."""
    document = _find_document(document_id)
    subject_kind, subject_id = _subject_ref(document)
    school_id = require_tenant().school_id
    authorize_tenant(principal, MANAGE_PERSON_DOCUMENT, object_school_id=school_id, now=now)
    _authorize_subject(principal, subject_kind=subject_kind, subject_id=subject_id, now=now)
    reason = _require_reason(reason)
    with transaction.atomic():
        if document.revoked_at is None:
            document.revoked_at = now
            document.revoked_reason = reason
            document.save(update_fields=["revoked_at", "revoked_reason"])
    events.emit(
        events_sink,
        events.PERSON_DOCUMENT_REVOKED,
        occurred_at=now,
        school_id=school_id,
        actor_kind="tenant",
        actor_id=principal.user.id if principal.user is not None else None,
        entity_id=document.id,
        reason=reason,
    )
    return document


def to_view(document: PersonDocument) -> DocumentView:
    """Project a document row to the minimal fields a client may see."""
    subject_kind, subject_id = _subject_ref(document)
    return DocumentView(
        id=document.id,
        subject_kind=subject_kind,
        subject_id=subject_id,
        title=document.title,
        category=document.category,
        content_type=document.content_type,
        size_bytes=document.size_bytes,
        classification=document.classification,
        uploaded_at=document.uploaded_at,
    )


def _find_document(document_id: UUID) -> PersonDocument:
    document = cast(
        "PersonDocument | None",
        PersonDocument.objects.filter(id=document_id, school_id=require_tenant().school_id).first(),
    )
    if document is None:
        raise NotFoundError("not found")
    return document


# Bound the number of documents one list response returns, so a large upload history cannot be pulled
# into a single response. The cap is explicit rather than a silent truncation.
MAX_LIST = 200
