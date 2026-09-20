"""Student portraits: the canonical, private, tenant-bound image of a student.

A portrait is ``SC-2`` CONFIDENTIAL. It is not a general person document and it is not public: the bytes
are written through a domain-owned ``StudentPhotoStorage`` port, the client receives no stable URL, and
the only path to the bytes is an authorized API read that checks the caller can reach *this* student.
The intake control is the same one the ``SC-1`` logo path uses - decode the bytes, bound the dimensions
and pixels, and re-encode through the codec - with a format set that excludes SVG, so a script-bearing
or polyglot upload cannot be stored. A replacement supersedes the previous row rather than deleting it
(ADR-0017), so the record of what was on file survives while the current portrait is unambiguous.

Managing a portrait needs ``enrollment.edit_student`` (the same authority that edits the student's
ordinary profile) and reading it needs the student object rule, ``policies.require_student_access``, so
a guardian reaches only a linked child's portrait and a staff principal needs the codename.
"""

from __future__ import annotations

import io
import warnings
from dataclasses import dataclass
from datetime import datetime
from typing import BinaryIO, Protocol, cast
from uuid import UUID, uuid4

from django.conf import settings  # type: ignore[import-untyped]
from django.db import transaction  # type: ignore[import-untyped]
from PIL import Image, UnidentifiedImageError

from domains.enrollment import events
from domains.enrollment.events import SecurityEventSink
from domains.enrollment.models import Student, StudentPhoto
from domains.enrollment.policies import authorize_tenant, require_student_access
from domains.enrollment.services import EDIT_STUDENT, _find
from platform_core.authorization.policies import Principal
from platform_core.common.errors import ConflictError, NotFoundError
from platform_core.storage.keys import tenant_object_key
from platform_core.tenancy.context import require_tenant

# The accepted raster formats and their canonical stored form. SVG is absent on purpose: the accepted
# architecture defines no sanitisation path for it, so it is refused rather than trusted.
_FORMATS: dict[str, tuple[str, str]] = {
    "PNG": ("image/png", "png"),
    "JPEG": ("image/jpeg", "jpg"),
    "WEBP": ("image/webp", "webp"),
}

_PHOTO_DOMAIN = "student-photo"


@dataclass(frozen=True, slots=True)
class ValidatedPhoto:
    """A decoded portrait re-encoded to a single-frame canonical raster."""

    data: bytes
    content_type: str
    extension: str
    width: int
    height: int


class StudentPhotoStorage(Protocol):
    """The byte store the enrollment domain needs for a private portrait: put, read, remove."""

    def put(self, key: str, data: bytes, content_type: str) -> int: ...

    def get(self, key: str, content_type: str) -> bytes: ...

    def remove(self, key: str) -> None: ...


def _max_bytes() -> int:
    return int(getattr(settings, "STUDENT_PHOTO_MAX_BYTES", 5 * 1024 * 1024))


def _max_dimension() -> int:
    return int(getattr(settings, "STUDENT_PHOTO_MAX_DIMENSION", 2048))


def _max_pixels() -> int:
    return int(getattr(settings, "STUDENT_PHOTO_MAX_PIXELS", 4 * 1024 * 1024))


def max_photo_bytes() -> int:
    """The accepted upload size. Public so a request boundary can reject a declared-oversize body."""
    return _max_bytes()


def read_photo_upload(stream: BinaryIO) -> bytes:
    """Read at most the accepted size plus one sentinel byte, and refuse an over-limit stream.

    The bound is on the stream, not on a client-supplied length, so a missing or dishonest
    ``Content-Length`` cannot make the process read an unbounded body.
    """
    limit = _max_bytes()
    chunks = bytearray()
    while len(chunks) <= limit:
        block = stream.read(limit + 1 - len(chunks))
        if not block:
            break
        chunks.extend(block)
    if len(chunks) > limit:
        raise ConflictError("portrait upload exceeds the accepted size")
    return bytes(chunks)


def _open(data: bytes) -> Image.Image:
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        return Image.open(io.BytesIO(data))


def _canonical(image: Image.Image, fmt: str) -> Image.Image:
    if fmt == "JPEG":
        background = Image.new("RGB", image.size, (255, 255, 255))
        rgba = image.convert("RGBA")
        background.paste(rgba, mask=rgba.getchannel("A"))
        return background
    return image.convert("RGBA")


def _save_options(fmt: str) -> dict[str, object]:
    if fmt == "PNG":
        return {"optimize": True}
    if fmt == "WEBP":
        return {"quality": 90, "method": 6}
    return {"quality": 90, "optimize": True}


def validate_student_photo(data: bytes) -> ValidatedPhoto:
    """Decode, bound and re-encode an upload, or refuse it with one non-disclosing conflict.

    The declared filename and content type are never consulted: the format is what the bytes are, and
    the stored object is what the codec produces, so an appended payload or a polyglot is not carried
    across.
    """
    if not data:
        raise ConflictError("portrait upload is not a supported image")
    if len(data) > _max_bytes():
        raise ConflictError("portrait upload is not a supported image")

    try:
        with _open(data) as probe:
            fmt = (probe.format or "").upper()
            width, height = probe.size
            frames = int(getattr(probe, "n_frames", 1))
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as exc:
        raise ConflictError("portrait upload is not a supported image") from exc

    if fmt not in _FORMATS:
        raise ConflictError("portrait upload is not a supported image")
    if frames != 1:
        raise ConflictError("portrait upload is not a supported image")
    if (
        width < 1
        or height < 1
        or width > _max_dimension()
        or height > _max_dimension()
        or width * height > _max_pixels()
    ):
        raise ConflictError("portrait upload is not a supported image")

    content_type, extension = _FORMATS[fmt]
    try:
        with _open(data) as image:
            image.load()
            canonical = _canonical(image, fmt)
            buffer = io.BytesIO()
            canonical.save(buffer, format=fmt, **_save_options(fmt))
            encoded = buffer.getvalue()
            canonical_width, canonical_height = canonical.size
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as exc:
        raise ConflictError("portrait upload is not a supported image") from exc

    if not encoded or len(encoded) > _max_bytes():
        raise ConflictError("portrait upload is not a supported image")
    return ValidatedPhoto(
        data=encoded,
        content_type=content_type,
        extension=extension,
        width=canonical_width,
        height=canonical_height,
    )


def set_student_photo(
    principal: Principal,
    *,
    student_id: UUID,
    data: bytes,
    now: datetime,
    storage: StudentPhotoStorage,
    events_sink: SecurityEventSink | None = None,
) -> StudentPhoto:
    """Store a new canonical portrait and supersede the previous one.

    Authorization and the student's own object rule run first. The new object is written before the row
    is created so a failure leaves at most an unreferenced object, which is removed if the row write
    fails. The previous row is marked superseded in the same transaction; its object is kept because the
    record of what was on file is part of the student's history.
    """
    school_id = require_tenant().school_id
    # Reuse the student edit authority rather than inventing a second notion of "may change a student".
    authorize_tenant(principal, EDIT_STUDENT, object_school_id=school_id, now=now)
    require_student_access(principal, student_id=student_id, now=now)
    student = _find(Student, student_id)
    validated = validate_student_photo(data)

    key = tenant_object_key(_PHOTO_DOMAIN, uuid4(), f"portrait.{validated.extension}")
    storage.put(key, validated.data, validated.content_type)
    actor_id = principal.user.id if principal.user is not None else None
    try:
        with transaction.atomic():
            current = cast(
                "StudentPhoto | None",
                StudentPhoto.objects.filter(student_id=student.id, superseded_at__isnull=True)
                .select_for_update()
                .first(),
            )
            if current is not None:
                current.superseded_at = now
                current.superseded_by = actor_id
                current.save(update_fields=["superseded_at", "superseded_by"])
            photo: StudentPhoto = StudentPhoto.objects.create(
                school_id=school_id,
                student_id=student.id,
                object_key=key,
                content_type=validated.content_type,
                size_bytes=len(validated.data),
                width=validated.width,
                height=validated.height,
                uploaded_by=actor_id,
                uploaded_at=now,
            )
    except BaseException:
        storage.remove(key)
        raise
    events.emit(
        events_sink,
        events.STUDENT_PHOTO_SET,
        occurred_at=now,
        school_id=school_id,
        actor_kind="tenant",
        actor_id=actor_id,
        entity_id=photo.id,
    )
    return photo


def current_photo(student_id: UUID) -> StudentPhoto | None:
    """The student's current portrait row, or nothing. Tenant-scoped; no authorization here."""
    return cast(
        "StudentPhoto | None",
        StudentPhoto.objects.filter(student_id=student_id, superseded_at__isnull=True).first(),
    )


def read_student_photo(
    principal: Principal, *, student_id: UUID, now: datetime, storage: StudentPhotoStorage
) -> tuple[bytes, str] | None:
    """Read the current portrait bytes after the student object rule, or nothing when none is set.

    The bytes are returned to the caller to stream; this module never mints a public URL. The student
    object rule runs first, so a guardian of another child or a caller without the codename sees a
    uniform not-found and learns nothing about whether a portrait exists.
    """
    require_student_access(principal, student_id=student_id, now=now)
    photo = current_photo(student_id)
    if photo is None:
        return None
    try:
        return storage.get(photo.object_key, photo.content_type), photo.content_type
    except (OSError, ValueError) as exc:
        raise NotFoundError("not found") from exc
