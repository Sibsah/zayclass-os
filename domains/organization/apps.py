"""Wiring for the organization domain.

``ready()`` composes the domain's declared permissions into the kernel registry (ADR-0013). It runs
once Django has set up the app registry, so the registry reads as the complete tenant set for every
caller that builds a ``Principal`` after startup. The import is local to ``ready`` so importing the app
config never triggers the kernel import at module scope.
"""

from __future__ import annotations

from django.apps import AppConfig  # type: ignore[import-untyped]


class OrganizationConfig(AppConfig):  # type: ignore[misc]
    name = "domains.organization"
    label = "organization"
    verbose_name = "Organization"

    def ready(self) -> None:
        from domains.organization.permissions import ORGANIZATION_PERMISSIONS
        from platform_core.authorization.permissions import register_tenant_permissions

        register_tenant_permissions(ORGANIZATION_PERMISSIONS)
