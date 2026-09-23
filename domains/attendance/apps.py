"""Django app config for the attendance domain."""

from __future__ import annotations

from django.apps import AppConfig  # type: ignore[import-untyped]


class AttendanceConfig(AppConfig):  # type: ignore[misc]
    name = "domains.attendance"
    label = "attendance"
    verbose_name = "Student daily attendance"

    def ready(self) -> None:
        from domains.attendance.permissions import ATTENDANCE_PERMISSIONS
        from platform_core.authorization.permissions import register_tenant_permissions

        register_tenant_permissions(ATTENDANCE_PERMISSIONS)
