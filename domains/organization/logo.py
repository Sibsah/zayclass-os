"""Secure school-logo intake and storage (ADR-0022 section 2, the ``SC-1`` public-branding class).

A school logo is public branding: it appears on a login page and cannot require a signed URL for every
visitor. The exposure that buys is contained by class rule -- ``SC-1`` accepts only raster images, only
after the server has decoded and re-encoded them, never accepts SVG, and never stores a file an
unauthenticated actor wrote. Re-encoding is the control: the stored bytes are produced by this module's
codec rather than copied from the upload, so an appended payload, a polyglot, an embedded script or a
trailing executable is not carried across.

The key is generated on the server from the bound school and a fresh object id. A caller never chooses
or supplies a storage key, and a key that does not sit under the bound school's prefix is refused, so
naming another school's object is not a way to read or overwrite it. Byte I/O goes through the
domain-owned ``LogoStorage`` port; this module does not import the composition root's provider (ARC-001,
PROVIDERS).
"""

from __future__ import annotations

import io
import warnings
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import BinaryIO, Protocol, cast
from uuid import UUID, uuid4

from django.conf import settings  # type: ignore[import-untyped]
from django.db import connection, transaction  # type: ignore[import-untyped]
from PIL import Image, UnidentifiedImageError

from domains.organization import events
from domains.organization.events import SecurityEventSink
from domains.organization.models import SchoolBrand
from domains.organization.policies import authorize_tenant
from platform_core.authorization.policies import Principal
from platform_core.common.errors import ConflictError
from platform_core.storage.keys import tenant_object_key
from platform_core.tenancy.context import (
    RLS_SESSION_SETTING,
    TenantContext,
    bound_tenant,
    require_tenant,
)
from platform_core.tenancy.resolution import resolve_school_from_host

_MANAGE_BRANDING = "organization.manage_branding"

# The accepted raster formats and their canonical stored form. SVG is absent on purpose: the accepted
# architecture defines no sanitisation/rasterisation path for it, so it is refused for this phase rather
# than trusted. `GIF` and `BMP` are absent because neither is a needed logo format and keeping the set
# small keeps the decoder surface small.
_FORMATS: dict[str, tuple[str, str]] = {
    "PNG": ("image/png", "png"),
    "JPEG": ("image/jpeg", "jpg"),
    "WEBP": ("image/webp", "webp"),
}

_EXTENSIONS_TO_CONTENT_TYPE = {
    extension: content_type for content_type, extension in _FORMATS.values()
}

_LOGO_DOMAIN = "school-branding"


@dataclass(frozen=True, slots=True)
class ValidatedLogo:
    """A decoded upload that has been re-encoded to a single-frame canonical raster."""

    data: bytes
    content_type: str
    extension: str
    width: int
    height: int


class LogoStorage(Protocol):
    """The byte store the organization domain needs, expressed without any provider type."""

    def put(self, key: str, data: bytes, content_type: str) -> int: ...

    def get(self, key: str, content_type: str) -> bytes: ...

    def remove(self, key: str) -> None: ...


def _max_bytes() -> int:
    return int(getattr(settings, "SCHOOL_LOGO_MAX_BYTES", 2 * 1024 * 1024))


def _max_dimension() -> int:
    return int(getattr(settings, "SCHOOL_LOGO_MAX_DIMENSION", 1024))


def _max_pixels() -> int:
    return int(getattr(settings, "SCHOOL_LOGO_MAX_PIXELS", 1024 * 1024))


# Multipart framing (boundary, part headers, sibling fields) is small and bounded, so a whole request
# larger than the accepted bytes plus this allowance cannot be a legitimate logo upload.
_REQUEST_OVERHEAD_BYTES = 64 * 1024


def max_logo_bytes() -> int:
    """The accepted upload size. Public so the boundary can reject a declared size before it reads."""
    return _max_bytes()


def max_logo_request_bytes() -> int:
    """An upper bound on the multipart request that can carry an accepted logo."""
    return _max_bytes() + _REQUEST_OVERHEAD_BYTES


def within_request_bound(content_length: int | None) -> bool:
    """False when a declared request size already exceeds the largest possible logo upload.

    ``content_length`` is absent for a chunked request and is client-supplied, so this is only an early
    rejection when the client volunteers a size that cannot be valid. ``read_logo_upload`` is the
    control that still holds when the length is missing or dishonest.
    """
    return content_length is None or content_length <= max_logo_request_bytes()


def read_logo_upload(stream: BinaryIO) -> bytes:
    """Read at most the accepted size plus one sentinel byte from an upload, or refuse.

    This is the bound that does not trust ``Content-Length``: the stream itself is limited, so a
    missing or dishonest length cannot make the process read an unbounded body into memory. The extra
    byte is the sentinel - an over-limit stream is refused without reading it to the end - and the
    bytes reach the decoder only after the bound is confirmed. A short read is retried, so a stream
    that returns a partial block cannot pass by under-reporting.
    """
    limit = _max_bytes()
    chunks = bytearray()
    while len(chunks) <= limit:
        block = stream.read(limit + 1 - len(chunks))
        if not block:
            break
        chunks.extend(block)
    if len(chunks) > limit:
        raise ConflictError("logo upload is not a supported image")
    return bytes(chunks)


def content_type_for_key(key: str) -> str:
    """The stored content type, derived from the extension this module chose for the key."""
    extension = key.rsplit(".", 1)[-1].lower() if "." in key else ""
    return _EXTENSIONS_TO_CONTENT_TYPE.get(extension, "application/octet-stream")


def _open(data: bytes) -> Image.Image:
    """Open an image with the decompression-bomb warning treated as a refusal.

    ``Image.open`` reads headers lazily, so this is cheap, but a file that inflates past Pillow's own
    bomb threshold is refused here rather than decoded. The caller's own dimension and pixel checks run
    on the returned size before ``load``.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        return Image.open(io.BytesIO(data))


def _canonical(image: Image.Image, fmt: str) -> Image.Image:
    """Convert to the canonical mode for the format, flattening alpha only where the format lacks it."""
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


def validate_logo(data: bytes) -> ValidatedLogo:
    """Decode, bound and re-encode an upload, or refuse it with one non-disclosing conflict.

    The refusal does not say which check failed, so a caller learns nothing about the decoder from the
    error. The declared filename and content type are never consulted: the format is what the bytes are,
    and the stored object is what the codec produces.
    """
    if not data:
        raise ConflictError("logo upload is not a supported image")
    if len(data) > _max_bytes():
        raise ConflictError("logo upload is not a supported image")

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
        raise ConflictError("logo upload is not a supported image") from exc

    if fmt not in _FORMATS:
        raise ConflictError("logo upload is not a supported image")
    if frames != 1:
        raise ConflictError("logo upload is not a supported image")
    if (
        width < 1
        or height < 1
        or width > _max_dimension()
        or height > _max_dimension()
        or width * height > _max_pixels()
    ):
        raise ConflictError("logo upload is not a supported image")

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
        raise ConflictError("logo upload is not a supported image") from exc

    if not encoded or len(encoded) > _max_bytes():
        raise ConflictError("logo upload is not a supported image")
    return ValidatedLogo(
        data=encoded,
        content_type=content_type,
        extension=extension,
        width=canonical_width,
        height=canonical_height,
    )


def _locked_brand(school_id: UUID) -> SchoolBrand:
    brand = cast(
        "SchoolBrand | None",
        SchoolBrand.objects.select_for_update().filter(school_id=school_id).first(),
    )
    if brand is None:
        brand = SchoolBrand(school_id=school_id)
    return brand


def upload_school_logo(
    principal: Principal,
    *,
    data: bytes,
    now: datetime,
    storage: LogoStorage,
    events_sink: SecurityEventSink | None = None,
) -> SchoolBrand:
    """Validate, store and bind a school logo, replacing any previous object.

    Only an authorized tenant principal reaches this, and only for its own bound school: the row lock
    is on the bound school's brand row and the key is prefixed with the bound school id, so a caller
    cannot address another school's object. The new object is written before the row is changed and the
    previous object is removed after the change commits, so a failure leaves at most an unreferenced
    new object rather than a row pointing at nothing.
    """
    school_id = require_tenant().school_id
    authorize_tenant(principal, _MANAGE_BRANDING, object_school_id=school_id, now=now)
    validated = validate_logo(data)
    key = tenant_object_key(_LOGO_DOMAIN, uuid4(), f"logo.{validated.extension}")
    storage.put(key, validated.data, validated.content_type)
    try:
        with transaction.atomic():
            brand = _locked_brand(cast("UUID", school_id))
            previous_key = brand.logo_key
            brand.logo_key = key
            brand.save()
    except BaseException:
        storage.remove(key)
        raise
    if previous_key and previous_key != key:
        storage.remove(previous_key)
    events.emit(
        events_sink,
        events.BRANDING_UPDATED,
        occurred_at=now,
        school_id=school_id,
        actor_kind="tenant",
        actor_id=principal.user.id if principal.user is not None else None,
        entity_id=brand.id,
        reason="logo_uploaded",
    )
    return brand


def remove_school_logo(
    principal: Principal,
    *,
    now: datetime,
    storage: LogoStorage,
    events_sink: SecurityEventSink | None = None,
) -> SchoolBrand | None:
    """Clear a school's logo and delete the object. Removing an absent logo is a no-op."""
    school_id = require_tenant().school_id
    authorize_tenant(principal, _MANAGE_BRANDING, object_school_id=school_id, now=now)
    with transaction.atomic():
        brand = cast(
            "SchoolBrand | None",
            SchoolBrand.objects.select_for_update().filter(school_id=school_id).first(),
        )
        if brand is None or not brand.logo_key:
            return brand
        key = brand.logo_key
        brand.logo_key = ""
        brand.save(update_fields=["logo_key"])
    storage.remove(key)
    events.emit(
        events_sink,
        events.BRANDING_UPDATED,
        occurred_at=now,
        school_id=school_id,
        actor_kind="tenant",
        actor_id=principal.user.id if principal.user is not None else None,
        entity_id=brand.id,
        reason="logo_removed",
    )
    return brand


@contextmanager
def _public_read_scope(school_id: UUID) -> Iterator[None]:
    """Bind a school for one display-only read of public branding, then clear it.

    ``SCHOOL_BRAND`` is tenant-owned and row-level-secured, so a pre-authentication read of a school's
    public logo needs the bound school to pass RLS. The binding is transaction-local and discarded on
    exit; it is never a credential, never resolves a membership and never carries into the request that
    follows, which is what `TEN-039` asserts. The read returns presentation values only.
    """
    with (
        transaction.atomic(),
        bound_tenant(TenantContext(school_id=school_id)),
    ):
        with connection.cursor() as cursor:
            cursor.execute("SELECT set_config(%s, %s, true)", [RLS_SESSION_SETTING, str(school_id)])
        try:
            yield
        finally:
            with connection.cursor() as cursor:
                cursor.execute("SELECT set_config(%s, %s, true)", [RLS_SESSION_SETTING, ""])


@dataclass(frozen=True, slots=True)
class PublicSchoolBrand:
    """Presentation values shown before authentication. Not an identity and not an authority."""

    school_id: UUID
    school_name: str
    slug: str
    motto: str
    primary_colour: str
    secondary_colour: str
    has_logo: bool


def public_branding_for_host(host: str) -> PublicSchoolBrand | None:
    """Resolve a host to the school it presents, for display only.

    The host is public by definition; it selects which school's public branding is rendered and nothing
    more. No membership, permission, session or tenant authority is derived from it (Prompt 8 section
    10): authentication independently resolves the account's own school.
    """
    school = resolve_school_from_host(host)
    if school is None:
        return None
    with _public_read_scope(school.id):
        brand = cast("SchoolBrand | None", SchoolBrand.objects.filter(school_id=school.id).first())
    return PublicSchoolBrand(
        school_id=school.id,
        school_name=school.name,
        slug=school.slug,
        motto=brand.motto if brand is not None else "",
        primary_colour=brand.primary_colour if brand is not None else "",
        secondary_colour=brand.secondary_colour if brand is not None else "",
        has_logo=bool(brand is not None and brand.logo_key),
    )


def school_logo_for_host(host: str, storage: LogoStorage) -> tuple[bytes, str] | None:
    """Read the stored logo for the host-resolved school, or nothing when it has none."""
    school = resolve_school_from_host(host)
    if school is None:
        return None
    with _public_read_scope(school.id):
        brand = cast("SchoolBrand | None", SchoolBrand.objects.filter(school_id=school.id).first())
        key = brand.logo_key if brand is not None else ""
    if not key:
        return None
    content_type = content_type_for_key(key)
    try:
        return storage.get(key, content_type), content_type
    except (OSError, ValueError):
        return None
