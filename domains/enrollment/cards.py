"""Student ID cards: the school-bound credential behind the future attendance scanner.

A card is identified by a random opaque ``public_id``. The QR payload is that id and nothing else, so a
printed or photographed code identifies *a card*, never a student: it carries no password, no session, no
guardian or result or finance authority and no permission data, and scanning it authorizes nothing by
itself. Resolving a scan to a student, and marking attendance from it, is the future Attendance module's
workflow; it must run as an authenticated staff principal holding the Attendance codename, with its own
server-side checks. This module deliberately exposes no unauthenticated resolve route, so possession of
the code cannot be turned into a data read here.

Issuing, reissuing and revoking need ``enrollment.edit_student``; reading the card needs the student
object rule, ``policies.require_student_access``. Revocation is non-destructive (ADR-0017): a reissue
revokes the previous card and creates a new one, so a lost card is invalidated without touching the
student, and the record of the old card survives. Current class and arm are derived from the
session-aware ``Enrollment`` rows, never from a writable student column.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import cast
from uuid import UUID

import segno
from django.db import IntegrityError, transaction  # type: ignore[import-untyped]

from domains.enrollment import events
from domains.enrollment.events import SecurityEventSink
from domains.enrollment.models import Enrollment, Student, StudentCard
from domains.enrollment.policies import authorize_tenant, require_student_access
from domains.enrollment.services import EDIT_STUDENT, _find
from platform_core.authorization.policies import Principal
from platform_core.common.errors import ConflictError, NotFoundError
from platform_core.tenancy.context import require_tenant

_ACTIVE = StudentCard.Status.ACTIVE
_REVOKED = StudentCard.Status.REVOKED


@dataclass(frozen=True, slots=True)
class StudentCardView:
    """The card's own fields. It never includes anything that could act as a credential."""

    id: UUID
    student_id: UUID
    public_id: str
    status: str
    issued_at: datetime
    revoked_at: datetime | None


@dataclass(frozen=True, slots=True)
class PlacementView:
    """The student's current placement, derived from the active enrollment in the current session."""

    class_name: str
    arm_name: str
    session_name: str


@dataclass(frozen=True, slots=True)
class StudentIdCard:
    """Everything the ID-card surface renders, assembled server-side from authoritative rows."""

    student_id: UUID
    full_name: str
    admission_number: str
    admission_year: int | None
    card: StudentCardView | None
    placement: PlacementView | None
    has_photo: bool


def _card_view(card: StudentCard) -> StudentCardView:
    return StudentCardView(
        id=card.id,
        student_id=cast("UUID", card.student_id),
        public_id=str(card.public_id),
        status=card.status,
        issued_at=card.issued_at,
        revoked_at=card.revoked_at,
    )


def to_view(card: StudentCard) -> StudentCardView:
    """Public projection of a card row for a boundary that must not see the model."""
    return _card_view(card)


def _school_id() -> UUID:
    return cast("UUID", require_tenant().school_id)


def active_card(student_id: UUID) -> StudentCard | None:
    """The student's active card, or nothing. Tenant-scoped; no authorization here."""
    return cast(
        "StudentCard | None",
        StudentCard.objects.filter(student_id=student_id, status=_ACTIVE).first(),
    )


def current_placement(student_id: UUID) -> PlacementView | None:
    """The active enrollment in the session the school marks current, or nothing.

    Derived rather than stored: there is no ``Student.current_class`` and this function never creates
    one. A student with no active placement in the current session has no current class to print, which
    is stated rather than guessed.
    """
    enrollment = (
        Enrollment.objects.filter(
            student_id=student_id,
            status=Enrollment.Status.ACTIVE,
            session__is_current=True,
        )
        .select_related("school_class", "arm", "session")
        .first()
    )
    if enrollment is None:
        return None
    return PlacementView(
        class_name=enrollment.school_class.name,
        arm_name=enrollment.arm.name if enrollment.arm is not None else "",
        session_name=enrollment.session.name,
    )


def build_id_card(principal: Principal, *, student_id: UUID, now: datetime) -> StudentIdCard:
    """Assemble the card surface from authoritative rows, after the student object rule."""
    require_student_access(principal, student_id=student_id, now=now)
    student = _find(Student, student_id)
    from domains.enrollment.photos import current_photo

    card = active_card(student.id)
    return StudentIdCard(
        student_id=student.id,
        full_name=" ".join(
            part for part in [student.first_name, student.middle_name, student.last_name] if part
        ),
        admission_number=student.admission_number,
        admission_year=student.admission_date.year if student.admission_date else None,
        card=_card_view(card) if card is not None else None,
        placement=current_placement(student.id),
        has_photo=current_photo(student.id) is not None,
    )


def issue_student_card(
    principal: Principal,
    *,
    student_id: UUID,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> StudentCard:
    """Issue a first card, refusing when the student already holds an active one."""
    school_id = _school_id()
    authorize_tenant(principal, EDIT_STUDENT, object_school_id=school_id, now=now)
    require_student_access(principal, student_id=student_id, now=now)
    student = _find(Student, student_id)
    if active_card(student.id) is not None:
        raise ConflictError("the student already holds an active card; reissue or revoke it")
    return _create_card(principal, student=student, school_id=school_id, now=now, sink=events_sink)


def reissue_student_card(
    principal: Principal,
    *,
    student_id: UUID,
    reason: str,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> StudentCard:
    """Invalidate the active card and issue a replacement, keeping the old row for audit."""
    school_id = _school_id()
    authorize_tenant(principal, EDIT_STUDENT, object_school_id=school_id, now=now)
    require_student_access(principal, student_id=student_id, now=now)
    student = _find(Student, student_id)
    reason = _require_reason(reason)
    with transaction.atomic():
        current = active_card(student.id)
        if current is not None:
            _revoke(current, reason=reason, now=now, actor=_actor(principal))
            _emit(
                events_sink,
                events.STUDENT_CARD_REVOKED,
                now=now,
                school_id=school_id,
                principal=principal,
                entity_id=current.id,
                reason=reason,
            )
        return _create_card(
            principal, student=student, school_id=school_id, now=now, sink=events_sink
        )


def revoke_student_card(
    principal: Principal,
    *,
    student_id: UUID,
    reason: str,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> StudentCard:
    """Revoke the active card non-destructively. An already-revoked card is not-found."""
    school_id = _school_id()
    authorize_tenant(principal, EDIT_STUDENT, object_school_id=school_id, now=now)
    require_student_access(principal, student_id=student_id, now=now)
    student = _find(Student, student_id)
    reason = _require_reason(reason)
    current = active_card(student.id)
    if current is None:
        raise NotFoundError("not found")
    _revoke(current, reason=reason, now=now, actor=_actor(principal))
    _emit(
        events_sink,
        events.STUDENT_CARD_REVOKED,
        now=now,
        school_id=school_id,
        principal=principal,
        entity_id=current.id,
        reason=reason,
    )
    return current


def qr_svg(public_id: str) -> str:
    """Render the opaque card id as an SVG QR code. The payload is the public id and nothing else."""
    code = segno.make(public_id, error="m")
    return code.svg_inline(scale=4, border=2, dark="#111111", light="#ffffff")


def _create_card(
    principal: Principal,
    *,
    student: Student,
    school_id: UUID,
    now: datetime,
    sink: SecurityEventSink | None,
) -> StudentCard:
    try:
        card: StudentCard = StudentCard.objects.create(
            school_id=school_id,
            student_id=student.id,
            issued_by=_actor(principal),
            issued_at=now,
        )
    except IntegrityError as exc:
        # The partial unique constraint is the real one-active-card guarantee; the check above is a
        # friendlier path to the same refusal and never the control.
        raise ConflictError(
            "the student already holds an active card; reissue or revoke it"
        ) from exc
    _emit(
        sink,
        events.STUDENT_CARD_ISSUED,
        now=now,
        school_id=school_id,
        principal=principal,
        entity_id=card.id,
    )
    return card


def _revoke(card: StudentCard, *, reason: str, now: datetime, actor: UUID | None) -> None:
    card.status = _REVOKED
    card.revoked_at = now
    card.revoked_by = actor
    card.revoked_reason = reason
    card.save(update_fields=["status", "revoked_at", "revoked_by", "revoked_reason"])


def _require_reason(reason: str) -> str:
    reason = reason.strip()
    if not reason:
        raise ConflictError("a typed reason is required for this card operation")
    return reason


def _actor(principal: Principal) -> UUID | None:
    return principal.user.id if principal.user is not None else None


def _emit(
    sink: SecurityEventSink | None,
    action: str,
    *,
    now: datetime,
    school_id: UUID | None,
    principal: Principal,
    entity_id: UUID | None,
    reason: str = "",
) -> None:
    events.emit(
        sink,
        action,
        occurred_at=now,
        school_id=school_id,
        actor_kind="tenant",
        actor_id=_actor(principal),
        entity_id=entity_id,
        reason=reason,
    )
