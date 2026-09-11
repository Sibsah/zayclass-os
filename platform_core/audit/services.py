from __future__ import annotations

from datetime import datetime
from uuid import UUID

from platform_core.audit.models import AuditEvent, hash_entry
from platform_core.common.errors import ForbiddenError
from platform_core.tenancy.context import current_tenant


def record(
    *,
    action: str,
    entity_type: str,
    occurred_at: datetime,
    actor_kind: str,
    school_id: UUID | None = None,
    actor_user_id: UUID | None = None,
    entity_id: UUID | None = None,
    reason: str = "",
) -> AuditEvent:
    previous = AuditEvent.objects.order_by("-id").first()
    event = AuditEvent(
        school_id=school_id,
        actor_kind=actor_kind,
        actor_user_id=actor_user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        occurred_at=occurred_at,
        reason=reason,
        prev_hash=previous.entry_hash if previous is not None else "",
        entry_hash="",
    )
    event.entry_hash = hash_entry(event)
    event.save()
    return event


def tenant_may_read(event: AuditEvent) -> None:
    context = current_tenant()
    if context is None or context.school_id is None:
        raise ForbiddenError("Not permitted")
    if event.school_id != context.school_id:
        raise ForbiddenError("Not permitted")
    if event.actor_kind == AuditEvent.ActorKind.PLATFORM_PRINCIPAL and event.school_id is None:
        raise ForbiddenError("Not permitted")
