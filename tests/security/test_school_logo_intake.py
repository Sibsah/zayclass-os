"""School-logo intake through the ``SC-1`` public-branding path.

SEC-023: ``SC-1`` accepts only validated, re-encoded raster images; it rejects SVG; it rejects
unauthenticated writes; and it holds nothing else. SEC-029: no caller can choose or downgrade the
storage class. SEC-038: oversized uploads are refused. The uploaded bytes are never stored: the stored
object is what the server's own decoder re-encodes, which is what drops an appended payload.
"""

from __future__ import annotations

import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, override_settings
from PIL import Image

from config.ports.storage import LogoObjectStorage, StorageClass, StoredObjectRef
from domains.organization import logo as logo_service
from platform_core.common.errors import ConflictError

HOST = "branding.testserver"


def png(size: tuple[int, int] = (8, 8)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, (10, 120, 90)).save(buffer, format="PNG")
    return buffer.getvalue()


class _RecordingProvider:
    """A provider that records the references the adapter hands it and stores nothing."""

    def __init__(self) -> None:
        self.refs: list[StoredObjectRef] = []

    def write(self, ref: StoredObjectRef, data: bytes) -> StoredObjectRef:
        self.refs.append(ref)
        return ref

    def read(self, ref: StoredObjectRef) -> bytes:
        self.refs.append(ref)
        return b""

    def delete(self, ref: StoredObjectRef) -> None:
        self.refs.append(ref)

    def authorize_upload(self, ref: StoredObjectRef) -> str:
        return ""

    def sign_download(self, ref: StoredObjectRef, *, ttl_seconds: int) -> str:
        return ""

    def copy(self, source: StoredObjectRef, destination: StoredObjectRef) -> None:
        raise NotImplementedError

    def stat(self, ref: StoredObjectRef) -> StoredObjectRef:
        return ref


def test_sc1_refuses_svg_and_stores_only_a_format_the_codec_produces() -> None:
    """SEC-023: SVG is refused -- no sanitisation path exists -- and a raster is re-encoded."""
    with pytest.raises(ConflictError):
        logo_service.validate_logo(b'<svg xmlns="http://www.w3.org/2000/svg"><script/></svg>')

    uploaded = png() + b"<script>alert(1)</script>"
    stored = logo_service.validate_logo(uploaded)
    assert stored.content_type == "image/png"
    assert b"<script>" not in stored.data
    assert Image.open(io.BytesIO(stored.data)).format == "PNG"


def test_sc1_refuses_an_oversized_upload() -> None:
    """SEC-038: an upload that exceeds the byte bound is refused before it is decoded."""
    with pytest.raises(ConflictError):
        logo_service.validate_logo(b"x" * (2 * 1024 * 1024 + 1))


def test_the_domain_cannot_choose_or_downgrade_the_storage_class() -> None:
    """SEC-029: the adapter assigns ``SC-1``; the domain port has no class parameter to abuse."""
    provider = _RecordingProvider()
    adapter = LogoObjectStorage(provider)
    adapter.put("school/branding/object/logo.png", png(), "image/png")
    adapter.get("school/branding/object/logo.png", "image/png")
    adapter.remove("school/branding/object/logo.png")
    assert provider.refs, "the adapter must have reached the provider"
    assert {ref.storage_class for ref in provider.refs} == {StorageClass.SC_1}


@override_settings(ALLOWED_HOSTS=["testserver", HOST])
def test_sc1_rejects_an_unauthenticated_write(django_tx: None) -> None:
    """SEC-023: no anonymous caller can write a logo; the route fails closed with 401."""
    upload = SimpleUploadedFile("logo.png", png(), content_type="image/png")
    client = Client()
    response = client.post("/api/v1/organization/branding/logo", {"logo": upload}, SERVER_NAME=HOST)
    assert response.status_code == 401
