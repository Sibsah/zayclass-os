"""StorageProvider port and classification vocabulary. No bucket implementation."""

from __future__ import annotations

import os
import tempfile
from contextlib import suppress
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import Protocol

from django.core.exceptions import ImproperlyConfigured  # type: ignore[import-untyped]


class StorageClass(StrEnum):
    SC_1 = "SC-1"
    SC_2 = "SC-2"
    SC_3 = "SC-3"
    SC_4 = "SC-4"
    SC_5 = "SC-5"
    SC_6 = "SC-6"


PUBLIC_STORAGE_CLASSES = frozenset({StorageClass.SC_1})
CLIENT_SIGNING_FORBIDDEN = frozenset({StorageClass.SC_5, StorageClass.SC_6})


@dataclass(frozen=True, slots=True)
class StoredObjectRef:
    storage_class: StorageClass
    key: str
    content_type: str
    size_bytes: int


class StorageProvider(Protocol):
    def authorize_upload(self, ref: StoredObjectRef) -> str: ...

    def sign_download(self, ref: StoredObjectRef, *, ttl_seconds: int) -> str: ...

    def delete(self, ref: StoredObjectRef) -> None: ...

    def copy(self, source: StoredObjectRef, destination: StoredObjectRef) -> None: ...

    def stat(self, ref: StoredObjectRef) -> StoredObjectRef: ...

    def write(self, ref: StoredObjectRef, data: bytes) -> StoredObjectRef: ...

    def read(self, ref: StoredObjectRef) -> bytes: ...


LOCAL_BACKEND = "local"
APPROVED_PRODUCTION_BACKENDS = frozenset({"s3", "object"})


class StorageConfigurationError(ImproperlyConfigured):  # type: ignore[misc]
    """Raised when STORAGE_BACKEND would write production objects to local disk."""


class LocalStorageProvider:
    """Development substitute. Objects stay private; no public URL is minted.

    Bytes are written under ``STORAGE_LOCAL_ROOT`` with directory traversal refused, and the file is
    created 0600 through a same-directory temporary file so a reader never observes a partial object.
    ``read`` exists for the controlled ``SC-1`` serving path; a private class never becomes public just
    because the bytes are on local disk.
    """

    def __init__(self, root: Path | None = None) -> None:
        self._root = Path(root) if root is not None else local_storage_root()

    def authorize_upload(self, ref: StoredObjectRef) -> str:
        return f"local://upload/{ref.storage_class}/{ref.key}"

    def sign_download(self, ref: StoredObjectRef, *, ttl_seconds: int) -> str:
        if ref.storage_class in CLIENT_SIGNING_FORBIDDEN:
            raise PermissionError(f"{ref.storage_class} is not client-facing")
        if ref.storage_class in PUBLIC_STORAGE_CLASSES:
            return f"local://public/{ref.key}"
        return f"local://signed/{ref.storage_class}/{ref.key}?ttl={ttl_seconds}"

    def delete(self, ref: StoredObjectRef) -> None:
        with suppress(FileNotFoundError):
            resolve_local_path(self._root, ref.key).unlink()

    def copy(self, source: StoredObjectRef, destination: StoredObjectRef) -> None:
        resolve_local_path(self._root, destination.key).write_bytes(self.read(source))

    def stat(self, ref: StoredObjectRef) -> StoredObjectRef:
        try:
            size = resolve_local_path(self._root, ref.key).stat().st_size
        except OSError:
            return ref
        return StoredObjectRef(
            storage_class=ref.storage_class,
            key=ref.key,
            content_type=ref.content_type,
            size_bytes=size,
        )

    def write(self, ref: StoredObjectRef, data: bytes) -> StoredObjectRef:
        target = resolve_local_path(self._root, ref.key)
        target.parent.mkdir(parents=True, exist_ok=True)
        handle, temporary = tempfile.mkstemp(dir=str(target.parent), prefix=".upload-")
        try:
            with os.fdopen(handle, "wb") as stream:
                stream.write(data)
            os.chmod(temporary, 0o600)
            os.replace(temporary, target)
        except BaseException:
            with suppress(OSError):
                os.unlink(temporary)
            raise
        return StoredObjectRef(
            storage_class=ref.storage_class,
            key=ref.key,
            content_type=ref.content_type,
            size_bytes=len(data),
        )

    def read(self, ref: StoredObjectRef) -> bytes:
        return resolve_local_path(self._root, ref.key).read_bytes()


def local_storage_root() -> Path:
    from django.conf import settings  # type: ignore[import-untyped]

    configured = getattr(settings, "STORAGE_LOCAL_ROOT", None)
    if configured:
        return Path(str(configured))
    return Path(tempfile.gettempdir()) / "zayclass-storage"


def resolve_local_path(root: Path, key: str) -> Path:
    """Map a server-generated object key to a path inside ``root``, refusing traversal.

    Possession of a key is not access (``platform_core.storage``), and a key that escapes the storage
    root is refused rather than followed, so a tampered ``logo_key`` cannot read or write an arbitrary
    filesystem path.
    """
    candidate = PurePosixPath(key)
    if (
        candidate.is_absolute()
        or not candidate.parts
        or any(part in {"", ".", ".."} for part in candidate.parts)
    ):
        raise ValueError("object key must be a normalised relative path")
    resolved = (root / Path(*candidate.parts)).resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise ValueError("object key escapes the storage root")
    return resolved


class LogoObjectStorage:
    """Adapts the ``StorageProvider`` port to the organization domain's branding byte store.

    The domain owns the port it needs (a key in, bytes out) and never imports this module; the
    composition root supplies this adapter, which assigns the ``SC-1`` public-branding class the domain
    may not choose for itself.
    """

    def __init__(self, provider: StorageProvider) -> None:
        self._provider = provider

    def put(self, key: str, data: bytes, content_type: str) -> int:
        ref = StoredObjectRef(
            storage_class=StorageClass.SC_1,
            key=key,
            content_type=content_type,
            size_bytes=len(data),
        )
        return self._provider.write(ref, data).size_bytes

    def get(self, key: str, content_type: str) -> bytes:
        ref = StoredObjectRef(
            storage_class=StorageClass.SC_1,
            key=key,
            content_type=content_type,
            size_bytes=0,
        )
        return self._provider.read(ref)

    def remove(self, key: str) -> None:
        self._provider.delete(
            StoredObjectRef(
                storage_class=StorageClass.SC_1,
                key=key,
                content_type="application/octet-stream",
                size_bytes=0,
            )
        )


class ConfidentialObjectStorage:
    """Adapts the ``StorageProvider`` port to the enrollment domain's classified person-document store.

    Person documents are ``SC-2`` CONFIDENTIAL, so the adapter assigns that class and never returns a
    stable public URL: a download is a short-lived signed reference minted only after the domain's own
    tenant and object authorization has passed. The domain never imports this module or sees the class.
    """

    def __init__(self, provider: StorageProvider) -> None:
        self._provider = provider

    def _ref(self, key: str, content_type: str, size_bytes: int = 0) -> StoredObjectRef:
        return StoredObjectRef(
            storage_class=StorageClass.SC_2,
            key=key,
            content_type=content_type,
            size_bytes=size_bytes,
        )

    def put(self, key: str, data: bytes, content_type: str) -> int:
        return self._provider.write(self._ref(key, content_type, len(data)), data).size_bytes

    def sign_download(self, key: str, content_type: str, ttl_seconds: int) -> str:
        return self._provider.sign_download(self._ref(key, content_type), ttl_seconds=ttl_seconds)

    def remove(self, key: str) -> None:
        self._provider.delete(self._ref(key, "application/octet-stream"))


class ConfidentialImageStorage:
    """Adapts the ``StorageProvider`` port to the enrollment domain's classified portrait store.

    A student portrait is ``SC-2`` CONFIDENTIAL. Unlike a person document it is streamed by an authorized
    API read rather than handed a signed reference, so this adapter exposes ``get`` and never mints a URL.
    The domain owns the read-and-stream port and never imports this module or sees the class.
    """

    def __init__(self, provider: StorageProvider) -> None:
        self._provider = provider

    def _ref(self, key: str, content_type: str, size_bytes: int = 0) -> StoredObjectRef:
        return StoredObjectRef(
            storage_class=StorageClass.SC_2,
            key=key,
            content_type=content_type,
            size_bytes=size_bytes,
        )

    def put(self, key: str, data: bytes, content_type: str) -> int:
        return self._provider.write(self._ref(key, content_type, len(data)), data).size_bytes

    def get(self, key: str, content_type: str) -> bytes:
        return self._provider.read(self._ref(key, content_type))

    def remove(self, key: str) -> None:
        self._provider.delete(self._ref(key, "application/octet-stream"))


def configured_backend() -> str:
    from django.conf import settings

    return str(getattr(settings, "STORAGE_BACKEND", "") or "").strip().lower()


def default_storage_provider() -> StorageProvider:
    from config.settings.env import environment_name

    backend = configured_backend()
    environment = environment_name()
    if not backend:
        raise StorageConfigurationError("STORAGE_BACKEND is required")
    if backend == LOCAL_BACKEND:
        if environment in {"production", "staging"}:
            raise StorageConfigurationError("local storage is not permitted in production")
        return LocalStorageProvider()
    if backend in APPROVED_PRODUCTION_BACKENDS:
        raise StorageConfigurationError(
            f"STORAGE_BACKEND={backend} is approved but no production provider is wired"
        )
    raise StorageConfigurationError(f"unknown STORAGE_BACKEND: {backend}")
