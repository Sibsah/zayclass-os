from __future__ import annotations

import hashlib
import json
from typing import Any, ClassVar

from django.db import models  # type: ignore[import-untyped]


class AuditEvent(models.Model):  # type: ignore[misc]
    class ActorKind(models.TextChoices):  # type: ignore[misc]
        TENANT_USER = "tenant_user"
        PLATFORM_PRINCIPAL = "platform_principal"
        SYSTEM = "system"
        INTEGRATION = "integration"

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey(
        "tenancy.School",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="audit_events",
    )
    actor_kind = models.CharField(max_length=32, choices=ActorKind.choices)
    actor_user_id = models.UUIDField(null=True, blank=True)
    impersonated_by = models.UUIDField(null=True, blank=True)
    action = models.CharField(max_length=128)
    entity_type = models.CharField(max_length=64)
    entity_id = models.UUIDField(null=True, blank=True)
    old_values = models.JSONField(null=True, blank=True)
    new_values = models.JSONField(null=True, blank=True)
    request_context = models.JSONField(default=dict)
    reason = models.TextField(blank=True, default="")
    occurred_at = models.DateTimeField()
    prev_hash = models.CharField(max_length=64, blank=True, default="")
    entry_hash = models.CharField(max_length=64)

    class Meta:
        db_table = "audit_event"
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "id"], name="audit_event_school_id_idx")
        ]


def canonical_payload(event: AuditEvent) -> str:
    body: dict[str, Any] = {
        "school_id": str(event.school_id) if event.school_id else None,
        "actor_kind": event.actor_kind,
        "actor_user_id": str(event.actor_user_id) if event.actor_user_id else None,
        "action": event.action,
        "entity_type": event.entity_type,
        "entity_id": str(event.entity_id) if event.entity_id else None,
        "occurred_at": event.occurred_at.isoformat(),
        "prev_hash": event.prev_hash,
    }
    return json.dumps(body, sort_keys=True, separators=(",", ":"))


def hash_entry(event: AuditEvent) -> str:
    return hashlib.sha256(canonical_payload(event).encode("utf-8")).hexdigest()
