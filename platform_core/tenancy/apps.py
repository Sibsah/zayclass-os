from __future__ import annotations

from django.apps import AppConfig  # type: ignore[import-untyped]


class TenancyConfig(AppConfig):  # type: ignore[misc]
    name = "platform_core.tenancy"
    label = "tenancy"
    verbose_name = "Tenancy"
