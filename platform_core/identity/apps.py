from __future__ import annotations

from django.apps import AppConfig  # type: ignore[import-untyped]


class IdentityConfig(AppConfig):  # type: ignore[misc]
    name = "platform_core.identity"
    label = "identity"
    verbose_name = "Identity"
