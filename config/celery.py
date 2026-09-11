"""Celery application. JSON serialization only; pickle is refused."""

from __future__ import annotations

import os

from celery import Celery  # type: ignore[import-untyped]

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")

app = Celery("zayclass")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_reject_on_worker_lost=True,
)
app.autodiscover_tasks()

FORBIDDEN_SERIALIZERS = frozenset({"pickle", "yaml", "msgpack"})


def assert_safe_serialization() -> None:
    accepted = {str(item).lower() for item in app.conf.accept_content or []}
    unsafe = accepted & FORBIDDEN_SERIALIZERS
    if unsafe:
        raise RuntimeError(f"unsafe Celery serializers enabled: {sorted(unsafe)}")
    if str(app.conf.task_serializer).lower() in FORBIDDEN_SERIALIZERS:
        raise RuntimeError("CELERY_TASK_SERIALIZER must be json")
