from __future__ import annotations

from django.apps import AppConfig  # type: ignore[import-untyped]


class AuthorizationConfig(AppConfig):  # type: ignore[misc]
    name = "platform_core.authorization"
    label = "authorization"
    verbose_name = "Authorization"
