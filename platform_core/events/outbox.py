from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from platform_core.common.errors import UnboundTenantError
from platform_core.tenancy.context import require_tenant


@dataclass(frozen=True, slots=True)
class OutboxEvent:
    school_id: UUID
    event_type: str
    payload: dict[str, str]


def record_event(event_type: str, payload: dict[str, str]) -> OutboxEvent:
    context = require_tenant()
    if context.school_id is None:
        raise UnboundTenantError("outbox events require a bound tenant")
    return OutboxEvent(school_id=context.school_id, event_type=event_type, payload=payload)


def bind_consumer(event: OutboxEvent) -> UUID:
    return event.school_id
