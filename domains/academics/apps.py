"""Wiring for the academics domain.

``ready()`` composes the domain's declared permissions into the kernel registry (ADR-0013), exactly as
``domains.organization.apps`` does. The import is local to ``ready`` so importing the app config never
triggers the kernel import at module scope.
"""

from __future__ import annotations

from django.apps import AppConfig  # type: ignore[import-untyped]


class AcademicsConfig(AppConfig):  # type: ignore[misc]
    name = "domains.academics"
    label = "academics"
    verbose_name = "Academics"

    def ready(self) -> None:
        from domains.academics.permissions import ACADEMICS_PERMISSIONS
        from platform_core.authorization.permissions import register_tenant_permissions

        register_tenant_permissions(ACADEMICS_PERMISSIONS)
