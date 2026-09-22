"""Emission points for the enrollment domain's lifecycle changes.

Same shape as ``domains.academics.events`` and ``domains.organization.events``: the append-only audit
kernel (``platform_core.audit``, ADR-0007) is not installed, so this module provides the single explicit
emission point each service calls on a state change or a refusal, plus the reason and actor persisted on
the affected row. A security fact is written where it is observed rather than deferred behind an
uninstalled kernel.

``emit`` takes a sink rather than a module-level logger so a caller cannot invent a second, unrecorded
path. A caller that supplies no sink emits nothing; a test supplies a collector and asserts the sequence.
The durable-sink half stays PENDING until the audit kernel lands and is reported as such.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

# One action per state change, kept as a closed set so a typo is a missing constant rather than a
# silently new event name.
STUDENT_CREATED = "student.created"
STUDENT_UPDATED = "student.updated"
GUARDIAN_CREATED = "guardian.created"
GUARDIAN_UPDATED = "guardian.updated"
GUARDIAN_RELATIONSHIP_CREATED = "guardian_relationship.created"
GUARDIAN_RELATIONSHIP_UPDATED = "guardian_relationship.updated"
GUARDIAN_RELATIONSHIP_ENDED = "guardian_relationship.ended"
STAFF_PROFILE_CREATED = "staff_profile.created"
STAFF_PROFILE_UPDATED = "staff_profile.updated"
STAFF_PHOTO_SET = "staff_photo.set"
STAFF_INVITATION_ISSUED = "staff_invitation.issued"
STAFF_INVITATION_ACCEPTED = "staff_invitation.accepted"
STAFF_INVITATION_REVOKED = "staff_invitation.revoked"
STAFF_CLAIM_OPENED = "staff_claim.opened"
STAFF_CLAIM_EMAIL_CHALLENGE_ISSUED = "staff_claim.email_challenge_issued"
STAFF_CLAIM_EMAIL_VERIFIED = "staff_claim.email_verified"
STAFF_CLAIM_AUTHENTICATED = "staff_claim.authenticated"
STAFF_CLAIM_STEPPED_UP = "staff_claim.stepped_up"
STAFF_CLAIM_REFUSED = "staff_claim.refused"
SECURITY_EMAIL = "enrollment.security_email"
STAFF_ROLE_ASSIGNED = "staff_role.assigned"
STAFF_DELEGATION_REFUSED = "staff_delegation.refused"
PERSON_DOCUMENT_ATTACHED = "person_document.attached"
PERSON_DOCUMENT_REVOKED = "person_document.revoked"
STUDENT_PHOTO_SET = "student_photo.set"
STUDENT_CARD_ISSUED = "student_card.issued"
STUDENT_CARD_REVOKED = "student_card.revoked"
STUDENTS_IMPORTED = "students.imported"
STUDENTS_EXPORTED = "students.exported"
ENROLLMENT_CREATED = "enrollment.created"
ENROLLMENT_WITHDRAWN = "enrollment.withdrawn"
PROMOTION_RECORDED = "enrollment.promotion_recorded"
REFUSED = "enrollment.refused"


@dataclass(frozen=True, slots=True)
class SecurityEvent:
    """One security fact about a people or enrollment change."""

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
