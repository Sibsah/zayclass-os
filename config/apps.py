"""Django app config so foundation system checks load."""

from __future__ import annotations

from django.apps import AppConfig  # type: ignore[import-untyped]


class ConfigAppConfig(AppConfig):  # type: ignore[misc]
    name = "config"
    label = "config"
    verbose_name = "Foundation configuration"

    def ready(self) -> None:
        from config import checks  # noqa: F401
