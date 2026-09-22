"""Emission points for identity security facts (credential and session changes).

Same shape as ``domains.enrollment.events`` and ``domains.academics.events``: the append-only audit
kernel (``platform_core.audit``, ADR-0007) is not installed, so this module provides the single explicit
emission point each identity service calls on a security-relevant state change. A caller that supplies no
sink emits nothing; a test supplies a collector and asserts the sequence, and the durable-sink half stays
PENDING until the audit kernel lands and is reported as such.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

CREDENTIAL_CHANGED = "identity.credential_changed"
SESSIONS_REVOKED = "identity.sessions_revoked"


@dataclass(frozen=True, slots=True)
class SecurityEvent:
    """One security fact about an identity change."""

    action: str
    occurred_at: datetime
    actor_id: UUID | None
    school_id: UUID | None
    reason: str = ""


SecurityEventSink = Callable[[SecurityEvent], None]


def emit(
    sink: SecurityEventSink | None,
    action: str,
    *,
    occurred_at: datetime,
    actor_id: UUID | None,
    school_id: UUID | None = None,
    reason: str = "",
) -> None:
    """Hand one event to the configured sink, or do nothing when none is configured."""
    if sink is None:
        return
    sink(
        SecurityEvent(
            action=action,
            occurred_at=occurred_at,
            actor_id=actor_id,
            school_id=school_id,
            reason=reason,
        )
    )
