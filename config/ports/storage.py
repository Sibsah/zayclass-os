"""StorageProvider port and classification vocabulary. No bucket implementation."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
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


LOCAL_BACKEND = "local"
APPROVED_PRODUCTION_BACKENDS = frozenset({"s3", "object"})


class StorageConfigurationError(ImproperlyConfigured):  # type: ignore[misc]
    """Raised when STORAGE_BACKEND would write production objects to local disk."""


class LocalStorageProvider:
    """Development substitute. Objects stay private; no public URL is minted."""

    def authorize_upload(self, ref: StoredObjectRef) -> str:
        return f"local://upload/{ref.storage_class}/{ref.key}"

    def sign_download(self, ref: StoredObjectRef, *, ttl_seconds: int) -> str:
        if ref.storage_class in CLIENT_SIGNING_FORBIDDEN:
            raise PermissionError(f"{ref.storage_class} is not client-facing")
        if ref.storage_class in PUBLIC_STORAGE_CLASSES:
            return f"local://public/{ref.key}"
        return f"local://signed/{ref.storage_class}/{ref.key}?ttl={ttl_seconds}"

    def delete(self, ref: StoredObjectRef) -> None:
        return None

    def copy(self, source: StoredObjectRef, destination: StoredObjectRef) -> None:
        return None

    def stat(self, ref: StoredObjectRef) -> StoredObjectRef:
        return ref


def configured_backend() -> str:
    from django.conf import settings  # type: ignore[import-untyped]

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
