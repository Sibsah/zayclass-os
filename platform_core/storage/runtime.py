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
