"""Wiring for the enrollment domain.

``ready()`` composes the domain's declared permissions into the kernel registry (ADR-0013). The import is
local to ``ready`` so importing the app config never triggers the kernel import at module scope.
"""

from __future__ import annotations

from django.apps import AppConfig  # type: ignore[import-untyped]


class EnrollmentConfig(AppConfig):  # type: ignore[misc]
    name = "domains.enrollment"
    label = "enrollment"
    verbose_name = "Enrollment"

    def ready(self) -> None:
        from domains.enrollment.permissions import ENROLLMENT_PERMISSIONS
        from platform_core.authorization.permissions import register_tenant_permissions

        register_tenant_permissions(ENROLLMENT_PERMISSIONS)
