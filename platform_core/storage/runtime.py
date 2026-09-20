"""The process binary-store seam the composition root installs at startup.

The kernel states the narrow interface a public-branding read needs -- a key in, bytes out -- and must
not know which provider serves it. The composition root supplies the adapter at startup, the same way
it installs the secret cipher; until the factory is registered, the accessor returns ``None`` and the
caller fails closed rather than reaching an unconfigured store.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol


class BinaryStore(Protocol):
    """A tenant-keyed byte store: write, read and remove by a server-generated key."""

    def put(self, key: str, data: bytes, content_type: str) -> int: ...

    def get(self, key: str, content_type: str) -> bytes: ...

    def remove(self, key: str) -> None: ...


_FACTORY: Callable[[], BinaryStore] | None = None


def configure_binary_store(factory: Callable[[], BinaryStore]) -> None:
    """Install the deployment store factory. Called by a startup wiring point, never by the kernel."""
    global _FACTORY
    _FACTORY = factory


def binary_store() -> BinaryStore | None:
    """The store the composition root installs, or ``None`` when the process was never wired."""
    return _FACTORY() if _FACTORY is not None else None


class ClassifiedStore(Protocol):
    """A private classified byte store: write, mint a short-lived reference, and remove.

    Distinct from ``BinaryStore`` because the access shape is different in a way that matters: a
    classified object is never read back inline or exposed through a stable public URL. A caller writes
    it, then hands a client a short-lived signed reference, then may revoke it.
    """

    def put(self, key: str, data: bytes, content_type: str) -> int: ...

    def sign_download(self, key: str, content_type: str, ttl_seconds: int) -> str: ...

    def remove(self, key: str) -> None: ...


_CLASSIFIED_FACTORY: Callable[[], ClassifiedStore] | None = None


def configure_classified_store(factory: Callable[[], ClassifiedStore]) -> None:
    """Install the deployment classified-store factory, called only by a startup wiring point."""
    global _CLASSIFIED_FACTORY
    _CLASSIFIED_FACTORY = factory


def classified_store() -> ClassifiedStore | None:
    """The classified store the composition root installs, or ``None`` when never wired."""
    return _CLASSIFIED_FACTORY() if _CLASSIFIED_FACTORY is not None else None


class PrivateImageStore(Protocol):
    """A private image store the API reads back after its own authorization: put, get, remove.

    Distinct from ``ClassifiedStore`` because the access shape differs: a portrait is streamed by an
    authorized API read rather than handed a signed reference, so the store must support a bounded read
    by key. It is never public and never has a stable URL.
    """

    def put(self, key: str, data: bytes, content_type: str) -> int: ...

    def get(self, key: str, content_type: str) -> bytes: ...

    def remove(self, key: str) -> None: ...


_PRIVATE_IMAGE_FACTORY: Callable[[], PrivateImageStore] | None = None


def configure_private_image_store(factory: Callable[[], PrivateImageStore]) -> None:
    """Install the deployment private-image factory, called only by a startup wiring point."""
    global _PRIVATE_IMAGE_FACTORY
    _PRIVATE_IMAGE_FACTORY = factory


def private_image_store() -> PrivateImageStore | None:
    """The private image store the composition root installs, or ``None`` when never wired."""
    return _PRIVATE_IMAGE_FACTORY() if _PRIVATE_IMAGE_FACTORY is not None else None
