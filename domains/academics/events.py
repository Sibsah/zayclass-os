"""Emission points for the academics domain's lifecycle changes.

The append-only audit kernel (``platform_core.audit``, ADR-0007) is not installed, so this module does not
write a durable event stream. It provides the single explicit emission point each service calls on a state
change or a refusal, plus the reason and actor persisted on the affected row, which is the precedent
``domains.organization.events`` and ``control_plane/subscriptions/services.py`` follow: a security fact is
written where it is observed, not deferred behind an uninstalled kernel.

``emit`` takes a sink rather than a module-level logger so a caller cannot accidentally invent a second,
unrecorded path to the event. A caller that supplies no sink emits nothing; a test supplies a collector and
asserts the sequence. The durable-sink half stays PENDING until the audit kernel lands and is reported as
such rather than claimed here.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

# One action per state change, kept as a closed set so a typo is a missing constant rather than a
# silently new event name.
SESSION_CREATED = "academic_session.created"
SESSION_UPDATED = "academic_session.updated"
SESSION_CURRENT_CHANGED = "academic_session.current_changed"
SESSION_ARCHIVED = "academic_session.archived"
TERM_CREATED = "term.created"
TERM_UPDATED = "term.updated"
TERM_ARCHIVED = "term.archived"
DEPARTMENT_CREATED = "department.created"
DEPARTMENT_UPDATED = "department.updated"
DEPARTMENT_ARCHIVED = "department.archived"
CLASS_CREATED = "school_class.created"
CLASS_UPDATED = "school_class.updated"
CLASS_ARCHIVED = "school_class.archived"
ARM_CREATED = "class_arm.created"
ARM_UPDATED = "class_arm.updated"
ARM_ARCHIVED = "class_arm.archived"
PROGRESSION_CREATED = "class_progression.created"
PROGRESSION_UPDATED = "class_progression.updated"
PROGRESSION_ARCHIVED = "class_progression.archived"
SUBJECT_CREATED = "subject.created"
SUBJECT_UPDATED = "subject.updated"
SUBJECT_ARCHIVED = "subject.archived"
OFFERING_CREATED = "subject_class_assignment.created"
OFFERING_ARCHIVED = "subject_class_assignment.archived"
TEACHER_ASSIGNED = "teacher_assignment.created"
TEACHER_ASSIGNMENT_REVOKED = "teacher_assignment.revoked"
CLASS_TEACHER_ASSIGNED = "class_teacher_assignment.created"
CLASS_TEACHER_ASSIGNMENT_REVOKED = "class_teacher_assignment.revoked"
REFUSED = "academics.refused"


@dataclass(frozen=True, slots=True)
class SecurityEvent:
    """One security fact about an academic configuration change."""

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
