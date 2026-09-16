"""Resource bounds on the school-logo upload.

SEC-038 requires an oversized upload be refused, and the audit found the original intake read the whole
upload into memory before any length check. These tests hold the layered repair: the declared request
size is refused when it cannot be a logo, the read itself is bounded to the accepted size plus one
sentinel byte so a missing or dishonest ``Content-Length`` cannot force an unbounded read, and an
ordinary small logo still uploads.
"""

from __future__ import annotations

import io
import json
from collections.abc import Iterator
from uuid import UUID

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, override_settings
from PIL import Image

from domains.organization import logo as logo_service
from domains.organization.models import SchoolBrand
from platform_core.common.errors import ConflictError
from platform_core.identity import authentication as auth
from platform_core.identity.models import User
from platform_core.tenancy.models import School
from tests.organization.support import grant_role, tenant_scope
from tests.support import enroll_user_totp, seed_member

BRANDING = "organization.manage_branding"
PASSWORD = "Corr" + "ect-Horse-Battery-9"
HOST = "logobound.testserver"
SLUG = "logobound"


class _SpyStream:
    """A binary stream that records every read request and how far it was actually consumed."""

    def __init__(self, payload: bytes) -> None:
        self._buffer = io.BytesIO(payload)
        self.requests: list[int] = []

    def read(self, size: int = -1) -> bytes:
        self.requests.append(size)
        return self._buffer.read(size)

    @property
    def consumed(self) -> int:
        return int(self._buffer.tell())


class _FakeStore:
    """A byte store that keeps everything in memory so the endpoint test touches no filesystem."""

    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str]] = {}

    def put(self, key: str, data: bytes, content_type: str) -> int:
        self.objects[key] = (data, content_type)
        return len(data)

    def get(self, key: str, content_type: str) -> bytes:
        return self.objects[key][0]

    def remove(self, key: str) -> None:
        self.objects.pop(key, None)


# --------------------------------------------------------------------------------------------------
# The bounded read, independent of Content-Length
# --------------------------------------------------------------------------------------------------


@override_settings(SCHOOL_LOGO_MAX_BYTES=1024)
def test_read_logo_upload_never_requests_more_than_the_bound() -> None:
    payload = b"x" * 100
    stream = _SpyStream(payload)

    assert logo_service.read_logo_upload(stream) == payload
    assert stream.requests, "the helper must read the stream"
    assert max(stream.requests) <= logo_service.max_logo_bytes() + 1
    assert stream.consumed == len(payload)


@override_settings(SCHOOL_LOGO_MAX_BYTES=1024)
def test_read_logo_upload_refuses_a_stream_over_the_bound() -> None:
    stream = _SpyStream(b"x" * (logo_service.max_logo_bytes() + 1))
    with pytest.raises(ConflictError):
        logo_service.read_logo_upload(stream)


@override_settings(SCHOOL_LOGO_MAX_BYTES=1024)
def test_read_logo_upload_stops_at_the_sentinel_byte() -> None:
    """A far-larger stream is not read to the end: exactly the bound plus one sentinel byte is taken."""
    stream = _SpyStream(b"x" * (logo_service.max_logo_bytes() * 8))
    with pytest.raises(ConflictError):
        logo_service.read_logo_upload(stream)
    assert stream.consumed == logo_service.max_logo_bytes() + 1


@override_settings(SCHOOL_LOGO_MAX_BYTES=1024)
def test_read_logo_upload_tolerates_a_short_read_stream() -> None:
    """A stream that returns one byte at a time is still read fully and never past the bound."""

    class _Drip:
        def __init__(self, payload: bytes) -> None:
            self._payload = payload
            self._offset = 0

        def read(self, size: int = -1) -> bytes:
            if self._offset >= len(self._payload):
                return b""
            self._offset += 1
            return self._payload[self._offset - 1 : self._offset]

    payload = b"y" * 64
    assert logo_service.read_logo_upload(_Drip(payload)) == payload


@override_settings(SCHOOL_LOGO_MAX_BYTES=1024)
def test_within_request_bound_rejects_only_a_declared_size_that_cannot_be_a_logo() -> None:
    bound = logo_service.max_logo_request_bytes()
    assert logo_service.within_request_bound(None) is True, "a chunked request has no declared size"
    assert logo_service.within_request_bound(bound) is True
    assert logo_service.within_request_bound(bound + 1) is False


# --------------------------------------------------------------------------------------------------
# Endpoint-level evidence: an oversized upload is refused, a small one still succeeds.
# --------------------------------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _allowed_hosts() -> Iterator[None]:
    with override_settings(ALLOWED_HOSTS=["testserver", HOST]):
        yield


@pytest.fixture(autouse=True)
def _fake_store(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("api.v1.endpoints.organization.binary_store", lambda: _FakeStore())


def _owner(school: School) -> str:
    user = User.objects.create(
        email="owner@logo.example", password_hash=auth.hash_password(PASSWORD)
    )
    membership = seed_member(user, school)
    grant_role(membership, (BRANDING,), name="Owner bundle")
    return enroll_user_totp(user)


def _log_in(client: Client, secret: str) -> None:
    now = auth.utcnow().timestamp()
    response = client.post(
        "/api/v1/auth/login",
        data=json.dumps(
            {
                "email": "owner@logo.example",
                "password": PASSWORD,
                "totp": auth.totp_code(secret, timestamp=now),
            }
        ),
        content_type="application/json",
        SERVER_NAME=HOST,
    )
    assert response.status_code == 200
    step_up = client.post(
        "/api/v1/auth/step-up",
        data=json.dumps({"code": auth.totp_code(secret, timestamp=now + 30)}),
        content_type="application/json",
        SERVER_NAME=HOST,
    )
    assert step_up.status_code == 200


@override_settings(SCHOOL_LOGO_MAX_BYTES=1024)
def test_an_oversized_logo_upload_is_refused_and_leaves_no_row(django_tx: None) -> None:
    school = School.objects.create(name="Logo Bound", slug=SLUG, status=School.Status.PROVISIONED)
    school_id: UUID = school.id
    secret = _owner(school)
    client = Client()
    _log_in(client, secret)

    oversized = SimpleUploadedFile(
        "logo.png",
        b"\x00" * (logo_service.max_logo_request_bytes() + 1024),
        content_type="image/png",
    )
    response = client.post(
        "/api/v1/organization/branding/logo", {"logo": oversized}, SERVER_NAME=HOST
    )

    assert response.status_code == 413
    with tenant_scope(school_id):
        assert not SchoolBrand.objects.filter(school_id=school_id).exists()


@override_settings(SCHOOL_LOGO_MAX_BYTES=1024)
def test_a_small_logo_still_uploads(django_tx: None) -> None:
    school = School.objects.create(name="Logo Bound", slug=SLUG, status=School.Status.PROVISIONED)
    school_id: UUID = school.id
    secret = _owner(school)
    client = Client()
    _log_in(client, secret)

    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), (1, 2, 3)).save(buffer, format="PNG")
    upload = SimpleUploadedFile("logo.png", buffer.getvalue(), content_type="image/png")
    response = client.post("/api/v1/organization/branding/logo", {"logo": upload}, SERVER_NAME=HOST)

    assert response.status_code == 200
    with tenant_scope(school_id):
        stored = SchoolBrand.objects.filter(school_id=school_id).first()
    assert stored is not None and stored.logo_key
