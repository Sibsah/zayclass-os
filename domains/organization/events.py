"""Security-event emission for the owner-invitation lifecycle (ADR-0023 section 3, SEC-065).

The append-only audit kernel (``platform_core.audit``, ADR-0007) is not installed, so this module does
not write a durable event stream. What it provides is the single, explicit emission point the
lifecycle calls for every state change and every refusal, plus the actor/reason/timestamps persisted
on the invitation row itself, which is the same precedent ``control_plane/subscriptions/services.py``
follows: a security fact is written where it is observed, not deferred behind an uninstalled kernel.

``emit`` takes a sink rather than a module-level logger so a caller cannot accidentally invent a
second, unrecorded path to the event. A caller that supplies no sink emits nothing; a test supplies a
collector and asserts the sequence. The durable-sink half of SEC-065 stays PENDING until the audit
kernel lands, and is reported as such rather than claimed here.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

# The actions the invitation lifecycle can emit. Kept as a closed set so a typo is a missing constant
# rather than a silently new event name.
ISSUED = "owner_invitation.issued"
REISSUED = "owner_invitation.reissued"
ACCEPTED = "owner_invitation.accepted"
REFUSED = "owner_invitation.refused"
REVOKED = "owner_invitation.revoked"
ONBOARDED = "school.onboarding_completed"
ACTIVATION_REDEEMED = "school.activation_redeemed"


@dataclass(frozen=True, slots=True)
class SecurityEvent:
    """One security fact about an invitation. The token is never a field."""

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
