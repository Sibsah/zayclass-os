"""School-logo intake and public-branding reads.

The logo is the one tenant object served before authentication (ADR-0022 section 2, the ``SC-1``
public-branding class), so these tests pin the two properties that make that safe: the stored bytes are
produced by the server's own codec rather than copied from the upload, and the storage key is generated
from the bound school so one school cannot name, overwrite or read another's object.
"""

from __future__ import annotations

import io
from uuid import UUID, uuid4

import pytest
from django.test import override_settings
from PIL import Image

from domains.organization import logo as logo_service
from domains.organization.models import SchoolBrand
from platform_core.common.errors import ConflictError, ForbiddenError
from tests.organization.support import (
    NOW,
    grant_role,
    make_school,
    make_user,
    member,
    permissions_for,
    tenant_actor,
    tenant_scope,
)

MANAGE = "organization.manage_branding"


class FakeLogoStorage:
    """An in-memory stand-in for the domain-owned byte store, recording what was written and removed."""

    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str]] = {}
        self.removed: list[str] = []

    def put(self, key: str, data: bytes, content_type: str) -> int:
        self.objects[key] = (data, content_type)
        return len(data)

    def get(self, key: str, content_type: str) -> bytes:
        return self.objects[key][0]

    def remove(self, key: str) -> None:
        self.removed.append(key)
        self.objects.pop(key, None)


def raster(
    fmt: str = "PNG", size: tuple[int, int] = (8, 8), colour: tuple[int, int, int] = (10, 120, 90)
) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, colour).save(buffer, format=fmt)
    return buffer.getvalue()


def branding_principal(school_id: UUID, permissions: tuple[str, ...] = (MANAGE,)):
    user = make_user()
    membership = member(user, school_id)
    if permissions:
        grant_role(membership, permissions, name=f"branding-{uuid4().hex[:6]}")
    return tenant_actor(user, school_id, permissions_for(membership), membership=membership)


def test_validate_logo_re_encodes_to_the_canonical_raster() -> None:
    result = logo_service.validate_logo(raster("PNG"))
    assert result.content_type == "image/png"
    assert result.extension == "png"
    assert Image.open(io.BytesIO(result.data)).format == "PNG"


@pytest.mark.parametrize("fmt", ["PNG", "JPEG", "WEBP"])
def test_every_accepted_format_is_decoded_and_re_encoded(fmt: str) -> None:
    result = logo_service.validate_logo(raster(fmt))
    assert result.content_type == logo_service._FORMATS[fmt][0]


def test_validate_logo_refuses_svg_no_sanitisation_path_exists() -> None:
    with pytest.raises(ConflictError):
        logo_service.validate_logo(b'<svg xmlns="http://www.w3.org/2000/svg"></svg>')


@pytest.mark.parametrize(
    "payload",
    [b"", b"not an image at all", b"GIF89a\x01\x00\x01\x00\x00\x00\x00;"],
)
def test_validate_logo_refuses_non_raster_and_malformed_uploads(payload: bytes) -> None:
    with pytest.raises(ConflictError):
        logo_service.validate_logo(payload)


def test_validate_logo_refuses_a_trailing_payload_because_it_re_encodes() -> None:
    appended = raster("PNG") + b"<script>alert(1)</script>"
    result = logo_service.validate_logo(appended)
    assert b"<script>" not in result.data, "the stored bytes are the codec's output, not the upload"


def test_validate_logo_refuses_a_multi_frame_image() -> None:
    first = Image.new("RGB", (4, 4), (1, 2, 3))
    second = Image.new("RGB", (4, 4), (4, 5, 6))
    buffer = io.BytesIO()
    try:
        first.save(buffer, format="PNG", save_all=True, append_images=[second], duration=100)
    except OSError:
        pytest.skip("this Pillow build cannot write an animated PNG")
    with pytest.raises(ConflictError):
        logo_service.validate_logo(buffer.getvalue())


@override_settings(SCHOOL_LOGO_MAX_DIMENSION=4)
def test_validate_logo_refuses_oversize_dimensions() -> None:
    with pytest.raises(ConflictError):
        logo_service.validate_logo(raster("PNG", size=(8, 8)))


@override_settings(SCHOOL_LOGO_MAX_PIXELS=10)
def test_validate_logo_refuses_oversize_pixel_count() -> None:
    with pytest.raises(ConflictError):
        logo_service.validate_logo(raster("PNG", size=(8, 8)))


@override_settings(SCHOOL_LOGO_MAX_BYTES=10)
def test_validate_logo_refuses_oversize_bytes() -> None:
    with pytest.raises(ConflictError):
        logo_service.validate_logo(raster("PNG"))


def test_upload_binds_a_key_under_the_bound_school(django_tx: None) -> None:
    school = make_school()
    actor = branding_principal(school.id)
    storage = FakeLogoStorage()
    with tenant_scope(school.id):
        brand = logo_service.upload_school_logo(actor, data=raster("PNG"), now=NOW, storage=storage)
        assert brand.logo_key.startswith(f"{school.id}/")
        assert brand.logo_key in storage.objects
        stored = SchoolBrand.objects.get(school_id=school.id)
    assert stored.logo_key == brand.logo_key


def test_upload_requires_the_branding_permission(django_tx: None) -> None:
    school = make_school()
    actor = branding_principal(school.id, permissions=())
    storage = FakeLogoStorage()
    with tenant_scope(school.id), pytest.raises(ForbiddenError):
        logo_service.upload_school_logo(actor, data=raster("PNG"), now=NOW, storage=storage)
    assert storage.objects == {}


def test_upload_replaces_the_previous_object(django_tx: None) -> None:
    school = make_school()
    storage = FakeLogoStorage()
    actor = branding_principal(school.id)
    with tenant_scope(school.id):
        first = logo_service.upload_school_logo(
            actor, data=raster("PNG", colour=(1, 1, 1)), now=NOW, storage=storage
        )
        second = logo_service.upload_school_logo(
            actor, data=raster("PNG", colour=(2, 2, 2)), now=NOW, storage=storage
        )
    assert first.logo_key != second.logo_key
    assert first.logo_key in storage.removed
    assert second.logo_key in storage.objects


def test_a_failed_write_removes_the_new_object(
    django_tx: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    school = make_school()
    storage = FakeLogoStorage()
    actor = branding_principal(school.id)

    def explode(*args: object, **kwargs: object) -> None:
        raise RuntimeError("database refused the write")

    monkeypatch.setattr(SchoolBrand, "save", explode)
    with tenant_scope(school.id), pytest.raises(RuntimeError):
        logo_service.upload_school_logo(actor, data=raster("PNG"), now=NOW, storage=storage)
    assert storage.objects == {}
    assert len(storage.removed) == 1


def test_one_school_cannot_overwrite_or_read_anothers_logo(django_tx: None) -> None:
    school_a = make_school()
    school_b = make_school()
    actor_a = branding_principal(school_a.id)
    actor_b = branding_principal(school_b.id)
    storage = FakeLogoStorage()
    with tenant_scope(school_a.id):
        logo_service.upload_school_logo(
            actor_a, data=raster("PNG", colour=(1, 2, 3)), now=NOW, storage=storage
        )
    with tenant_scope(school_b.id):
        brand_b = logo_service.upload_school_logo(
            actor_b, data=raster("PNG", colour=(4, 5, 6)), now=NOW, storage=storage
        )
    key_b = brand_b.logo_key
    with tenant_scope(school_a.id):
        logo_service.upload_school_logo(
            actor_a, data=raster("PNG", colour=(9, 9, 9)), now=NOW, storage=storage
        )
    with tenant_scope(school_b.id):
        refreshed = SchoolBrand.objects.get(school_id=school_b.id)
    assert refreshed.logo_key == key_b
    assert key_b in storage.objects


def test_public_branding_and_logo_resolve_by_host_only(django_tx: None) -> None:
    school_a = make_school()
    school_b = make_school()
    actor_a = branding_principal(school_a.id)
    storage = FakeLogoStorage()
    with tenant_scope(school_a.id):
        logo_service.upload_school_logo(actor_a, data=raster("PNG"), now=NOW, storage=storage)

    host_a = f"{school_a.slug}.example.test"
    resolved = logo_service.school_logo_for_host(host_a, storage)
    assert resolved is not None
    body, content_type = resolved
    assert content_type == "image/png"
    assert Image.open(io.BytesIO(body)).format == "PNG"

    public = logo_service.public_branding_for_host(host_a)
    assert public is not None and public.has_logo is True

    assert logo_service.school_logo_for_host(f"{school_b.slug}.example.test", storage) is None
    assert logo_service.public_branding_for_host("unknown.example.test") is None


def test_remove_clears_the_row_and_deletes_the_object(django_tx: None) -> None:
    school = make_school()
    storage = FakeLogoStorage()
    actor = branding_principal(school.id)
    with tenant_scope(school.id):
        logo_service.upload_school_logo(actor, data=raster("PNG"), now=NOW, storage=storage)
        removed = logo_service.remove_school_logo(actor, now=NOW, storage=storage)
        assert removed is not None and removed.logo_key == ""
        assert logo_service.remove_school_logo(actor, now=NOW, storage=storage) is not None
        stored = SchoolBrand.objects.get(school_id=school.id)
    assert stored.logo_key == ""
    assert storage.objects == {}
