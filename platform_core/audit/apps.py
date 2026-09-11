from __future__ import annotations

from django.apps import AppConfig  # type: ignore[import-untyped]


class AuditConfig(AppConfig):  # type: ignore[misc]
    name = "platform_core.audit"
    label = "audit"
    verbose_name = "Audit"
