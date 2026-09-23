"""Emission points for the attendance domain's lifecycle changes.

Same shape as the sibling domain event modules: the append-only audit kernel (``platform_core.audit``,
ADR-0007) is not installed, so this module is the single explicit emission point each service calls on a
state change or refusal, and the reason and actor are also persisted on the affected row. A security fact
is written where it is observed rather than deferred behind an uninstalled kernel; the durable-sink half
stays PENDING and is reported as such.

``attendance.absent`` is the event name ``docs/MASTER_PRODUCT_SPEC.md`` uses (also
``docs/architecture/02-DOMAIN-MODEL.md`` §8 and ``docs/product/WORKFLOWS.md`` §13). Both the
closure-generated absent rows and any manual absent marking emit it.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

ATTENDANCE_MARKED = "attendance.marked"
ATTENDANCE_CORRECTED = "attendance.corrected"
ATTENDANCE_ABSENT = "attendance.absent"
REGISTER_CLOSED = "attendance.register_closed"
REFUSED = "attendance.refused"


@dataclass(frozen=True, slots=True)
class SecurityEvent:
    """One security fact about an attendance change."""

    action: str
    occurred_at: datetime
    school_id: UUID | None
    actor_kind: str
    actor_id: UUID | None
    entity_id: UUID | None
    reason: str = ""


SecurityEventSink = Callable[[SecurityEvent], None]


def emit(
    sink: SecurityEventSink | None,
    action: str,
    *,
    occurred_at: datetime,
    school_id: UUID | None,
    actor_kind: str,
    actor_id: UUID | None,
    entity_id: UUID | None,
    reason: str = "",
) -> None:
    """Hand one event to the configured sink, or do nothing when none is configured."""
    if sink is None:
        return
    sink(
        SecurityEvent(
            action=action,
            occurred_at=occurred_at,
            school_id=school_id,
            actor_kind=actor_kind,
            actor_id=actor_id,
            entity_id=entity_id,
            reason=reason,
        )
    )
