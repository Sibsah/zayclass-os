from __future__ import annotations

from django.apps import AppConfig  # type: ignore[import-untyped]


class SubscriptionsConfig(AppConfig):  # type: ignore[misc]
    name = "control_plane.subscriptions"
    # A short label so the migration graph names it "subscriptions" rather than the full package path.
    label = "subscriptions"
    verbose_name = "Control plane: subscriptions"
