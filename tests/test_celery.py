"""Celery foundation refuses pickle and keeps isolated queues."""

from __future__ import annotations

from django.conf import settings

from config.celery import FORBIDDEN_SERIALIZERS, assert_safe_serialization


def test_json_serialization_only() -> None:
    assert settings.CELERY_TASK_SERIALIZER == "json"
    assert settings.CELERY_RESULT_SERIALIZER == "json"
    assert settings.CELERY_ACCEPT_CONTENT == ["json"]
    assert "pickle" in FORBIDDEN_SERIALIZERS
    assert_safe_serialization()


def test_queue_topology_matches_architecture() -> None:
    queues = set(settings.CELERY_TASK_QUEUES)
    assert queues == {
        "security",
        "critical",
        "notifications",
        "general",
        "documents",
        "reports",
        "maintenance",
    }
