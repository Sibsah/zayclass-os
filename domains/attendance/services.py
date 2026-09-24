"""Attendance services: daily marking by QR or register, correction and register closure.

Every function authorizes first, through ``policies.authorize_tenant``, and reads the school from
``require_tenant()``. No function accepts a school id: the tenant is server-derived, so a body or query
field can never name another school (CRITICAL SECURITY PRINCIPLE, TEN-009). Rows are reached through the
tenant-scoped manager, so a card, student or record from another school resolves to nothing rather than
to another school's data.

QR possession authorizes nothing. ``scan_and_mark`` resolves an *active* card inside the bound school,
requires an active enrollment, and only then records attendance under the caller's ``mark`` authority. A
revoked card is not-found; a card from another school is not-found because the lookup is tenant-scoped.

Time is server-authoritative (``clock``): the recorded instant is the server's ``now`` and the academic
date is the date in the school's own timezone, never a browser timestamp.

Duplicate safety is the database's: the unique ``(school, register, student)`` constraint means a second
or concurrent scan cannot create a second row, and the service returns the existing record with a clear
message rather than overwriting it. A genuine change is a correction, which writes history (INT-023).

``UNMARKED`` is the absence of a record. Closure is the only place unmarked students become absent, and it
is an explicit step-up operation, never a side effect of navigation. A day with no register row at all is
reported as ``NOT_STARTED``, never as ``OPEN``; merely viewing a day does not create a register.

Roster membership is canonical active enrollment. A restrictively enrolled student stays on the roster
with a safe ``restricted`` indicator and is refused ordinary card/manual marking, so attendance cannot
become a side channel around the student's restriction policy and the student is not hidden either.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import cast
from uuid import UUID

from django.db import IntegrityError, transaction  # type: ignore[import-untyped]
from django.db.models import Count  # type: ignore[import-untyped]

from domains.attendance import events
from domains.attendance.clock import school_local_date, school_local_datetime
from domains.attendance.defaults import DEFAULT_ATTENDANCE_STATES
from domains.attendance.events import SecurityEventSink
from domains.attendance.models import (
    AttendanceCorrection,
    AttendanceRecord,
    AttendanceRegister,
    AttendanceState,
)
from domains.attendance.policies import authorize_tenant
from domains.enrollment import services as enrollment_services
from domains.enrollment.services import AttendanceTarget
from platform_core.authorization.policies import Principal
from platform_core.common.errors import ConflictError, ForbiddenError, NotFoundError
from platform_core.tenancy.context import require_tenant

VIEW = "attendance.view_student_attendance"
MARK = "attendance.mark_student_attendance"
EDIT = "attendance.edit_student_attendance"
CLOSE = "attendance.close_attendance_register"
SUMMARY = "attendance.view_attendance_summary"

_OPEN = AttendanceRegister.Status.OPEN
_CLOSED = AttendanceRegister.Status.CLOSED
# No register row exists for the day. Reported honestly rather than as "open", which would claim a
# register that has not been started. Viewing must not create one.
_NOT_STARTED = "not_started"

_MAX_PAGE = 200
_DEFAULT_PAGE = 100


@dataclass(frozen=True, slots=True)
class ScanResult:
    """The outcome of one scan or manual mark, safe to show after authorization."""

    record_id: UUID
    student_id: UUID
    full_name: str
    class_name: str
    arm_name: str
    state_code: str
    state_label: str
    marked_at: datetime
    marked_at_local: datetime
    source: str
    already_marked: bool
    message: str


@dataclass(frozen=True, slots=True)
class RegisterRow:
    record_id: UUID | None
    student_id: UUID
    full_name: str
    admission_number: str
    class_name: str
    arm_name: str
    session_name: str
    state_code: str
    state_label: str
    marked_at: datetime | None
    source: str
    restricted: bool


@dataclass(frozen=True, slots=True)
class AttendanceSummary:
    """Counts for one day. ``unmarked`` is a real count, not a zeroed placeholder."""

    expected: int
    marked: int
    present: int
    absent: int
    unmarked: int
    counts: tuple[tuple[str, str, int], ...] = field(default_factory=tuple)


@dataclass(frozen=True, slots=True)
class RegisterView:
    academic_date: date
    status: str
    total: int
    offset: int
    limit: int
    rows: tuple[RegisterRow, ...]
    summary: AttendanceSummary


def _school() -> UUID:
    return cast("UUID", require_tenant().school_id)


def _actor(principal: Principal) -> UUID | None:
    return principal.user.id if principal.user is not None else None


def _emit(
    sink: SecurityEventSink | None,
    action: str,
    *,
    now: datetime,
    entity_id: UUID | None,
    principal: Principal,
    reason: str = "",
) -> None:
    events.emit(
        sink,
        action,
        occurred_at=now,
        school_id=_school(),
        actor_kind="tenant",
        actor_id=_actor(principal),
        entity_id=entity_id,
        reason=reason,
    )


def _require_reason(reason: str) -> str:
    reason = reason.strip()
    if not reason:
        raise ConflictError("a reason is required")
    return reason


def ensure_default_states() -> None:
    """Seed the school's default states if it has none. Idempotent and race-safe."""
    school_id = _school()
    if AttendanceState.objects.filter(school_id=school_id).exists():
        return
    with transaction.atomic():
        for code, label, order_index, counts_present, is_absent in DEFAULT_ATTENDANCE_STATES:
            try:
                with transaction.atomic():
                    AttendanceState.objects.create(
                        school_id=school_id,
                        code=code,
                        label=label,
                        order_index=order_index,
                        counts_as_present=counts_present,
                        is_absent=is_absent,
                    )
            except IntegrityError:
                continue


def list_states(principal: Principal, *, now: datetime) -> tuple[AttendanceState, ...]:
    authorize_tenant(principal, VIEW, object_school_id=_school(), now=now)
    ensure_default_states()
    return tuple(AttendanceState.objects.filter(is_archived=False).order_by("order_index", "code"))


def _state_by_code(code: str) -> AttendanceState:
    state = AttendanceState.objects.filter(code=code, is_archived=False).first()
    if state is None:
        raise NotFoundError("not found")
    return cast(AttendanceState, state)


def _default_present_state() -> AttendanceState:
    state = (
        AttendanceState.objects.filter(counts_as_present=True, is_archived=False)
        .order_by("order_index", "code")
        .first()
    )
    if state is None:
        raise ConflictError("no attendance state counts as present")
    return cast(AttendanceState, state)


def _absent_state() -> AttendanceState:
    state = AttendanceState.objects.filter(is_absent=True, is_archived=False).first()
    if state is None:
        raise ConflictError("no attendance state is configured as absent")
    return cast(AttendanceState, state)


def _student_for_card(card_public_id: str) -> AttendanceTarget:
    """Resolve an active card to its student and current placement inside the bound school.

    Enrollment owns the card and placement rules; this delegates to its service so the attendance
    domain never imports another domain's models (ARC-001 rule R2). A revoked card, a card this school
    does not have, a malformed code and a placement-less student are refused there.
    """
    return enrollment_services.attendance_target_for_card(card_public_id)


def _register_for(
    academic_date: date, now: datetime, *, school_id: UUID, lock: bool = False
) -> AttendanceRegister:
    try:
        with transaction.atomic():
            register, _ = AttendanceRegister.objects.get_or_create(
                school_id=school_id,
                academic_date=academic_date,
                defaults={"created_at": now},
            )
    except IntegrityError:
        register = AttendanceRegister.objects.get(school_id=school_id, academic_date=academic_date)
    if lock:
        register = AttendanceRegister.objects.select_for_update().get(id=register.id)
    return cast(AttendanceRegister, register)


def _mark(
    principal: Principal,
    *,
    target: AttendanceTarget,
    state: AttendanceState,
    source: str,
    note: str,
    now: datetime,
    sink: SecurityEventSink | None,
) -> tuple[AttendanceRecord, bool]:
    """Create one record under the unique constraint. Returns ``(record, created)``.

    Authorization is the caller's: this is the shared body of the scan and manual paths. A second or
    concurrent mark returns the existing row instead of overwriting it. The record names the student and
    enrollment by id, so attendance never holds another domain's model instance (ARC-001 rule R2).
    """
    school_id = _school()
    academic_date = school_local_date(now, school_id)
    ensure_default_states()
    with transaction.atomic():
        register = _register_for(academic_date, now, school_id=school_id, lock=True)
        if register.status == _CLOSED:
            raise ConflictError("the register for this day is closed; correct the record instead")
        created = True
        try:
            with transaction.atomic():
                record = AttendanceRecord.objects.create(
                    school_id=school_id,
                    register=register,
                    student_id=target.student_id,
                    enrollment_id=target.enrollment_id,
                    state=state,
                    source=source,
                    marked_at=now,
                    marked_by=_actor(principal),
                    note=note,
                )
        except IntegrityError:
            record = AttendanceRecord.objects.select_related("state").get(
                school_id=school_id, register=register, student_id=target.student_id
            )
            created = False
    if created:
        action = events.ATTENDANCE_ABSENT if state.is_absent else events.ATTENDANCE_MARKED
        _emit(sink, action, now=now, entity_id=record.id, principal=principal, reason=note)
    return record, created


def _scan_result(
    record: AttendanceRecord,
    target: AttendanceTarget,
    *,
    created: bool,
    school_id: UUID,
) -> ScanResult:
    local_marked = school_local_datetime(record.marked_at, school_id)
    verb = "Marked" if created else "Already marked"
    message = f"{verb} {record.state.label.lower()} at {local_marked:%H:%M}"
    return ScanResult(
        record_id=record.id,
        student_id=target.student_id,
        full_name=target.full_name,
        class_name=target.class_name,
        arm_name=target.arm_name,
        state_code=record.state.code,
        state_label=record.state.label,
        marked_at=record.marked_at,
        marked_at_local=local_marked,
        source=record.source,
        already_marked=not created,
        message=message,
    )


def scan_and_mark(
    principal: Principal,
    *,
    card_public_id: str,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> ScanResult:
    """Mark a student present from an active card, under the caller's mark authority."""
    school_id = _school()
    authorize_tenant(principal, MARK, object_school_id=school_id, now=now)
    ensure_default_states()
    target = _student_for_card(card_public_id)
    state = _default_present_state()
    record, created = _mark(
        principal,
        target=target,
        state=state,
        source=AttendanceRecord.Source.QR,
        note="",
        now=now,
        sink=events_sink,
    )
    return _scan_result(record, target, created=created, school_id=school_id)


def mark_manual(
    principal: Principal,
    *,
    student_id: UUID,
    state_code: str,
    now: datetime,
    note: str = "",
    events_sink: SecurityEventSink | None = None,
) -> ScanResult:
    """Mark a student from the manual register, under the caller's mark authority."""
    school_id = _school()
    authorize_tenant(principal, MARK, object_school_id=school_id, now=now)
    ensure_default_states()
    target = enrollment_services.attendance_target_for_student(student_id)
    state = _state_by_code(state_code)
    record, created = _mark(
        principal,
        target=target,
        state=state,
        source=AttendanceRecord.Source.MANUAL,
        note=note.strip(),
        now=now,
        sink=events_sink,
    )
    return _scan_result(record, target, created=created, school_id=school_id)


def _summary_for(
    register: AttendanceRegister | None, *, expected: int, class_id: UUID | None
) -> AttendanceSummary:
    states = list(AttendanceState.objects.filter(is_archived=False).order_by("order_index", "code"))
    aggregates: dict[str, int] = {}
    if register is not None:
        queryset = AttendanceRecord.objects.filter(register=register)
        if class_id is not None:
            queryset = queryset.filter(enrollment__school_class_id=class_id)
        for row in queryset.values("state__code").annotate(n=Count("id")):
            aggregates[str(row["state__code"])] = int(row["n"])
    counts: list[tuple[str, str, int]] = []
    present = 0
    absent = 0
    marked = 0
    for state in states:
        n = aggregates.get(state.code, 0)
        counts.append((state.code, state.label, n))
        marked += n
        if state.counts_as_present:
            present += n
        if state.is_absent:
            absent += n
    known = {state.code for state in states}
    for code, n in aggregates.items():
        if code not in known:
            counts.append((code, code, n))
            marked += n
    return AttendanceSummary(
        expected=expected,
        marked=marked,
        present=present,
        absent=absent,
        unmarked=max(expected - marked, 0),
        counts=tuple(counts),
    )


def register_view(
    principal: Principal,
    *,
    academic_date: date,
    now: datetime,
    class_id: UUID | None = None,
    offset: int = 0,
    limit: int = _DEFAULT_PAGE,
) -> RegisterView:
    """A bounded page of the day's register plus the day's real counts."""
    school_id = _school()
    authorize_tenant(principal, VIEW, object_school_id=school_id, now=now)
    ensure_default_states()
    limit = max(1, min(limit, _MAX_PAGE))
    offset = max(0, offset)
    page, total = enrollment_services.attendance_roster(
        class_id=class_id, offset=offset, limit=limit
    )
    register = AttendanceRegister.objects.filter(academic_date=academic_date).first()
    records: dict[UUID, AttendanceRecord] = {}
    if register is not None and page:
        records = {
            record.student_id: record
            for record in AttendanceRecord.objects.filter(
                register=register, student_id__in=[e.student_id for e in page]
            ).select_related("state")
        }
    rows: list[RegisterRow] = []
    for entry in page:
        record = records.get(entry.student_id)
        rows.append(
            RegisterRow(
                record_id=record.id if record is not None else None,
                student_id=entry.student_id,
                full_name=entry.full_name,
                admission_number=entry.admission_number,
                class_name=entry.class_name,
                arm_name=entry.arm_name,
                session_name=entry.session_name,
                state_code=record.state.code if record is not None else "unmarked",
                state_label=record.state.label if record is not None else "Unmarked",
                marked_at=record.marked_at if record is not None else None,
                source=record.source if record is not None else "",
                restricted=entry.restricted,
            )
        )
    summary = _summary_for(register, expected=total, class_id=class_id)
    return RegisterView(
        academic_date=academic_date,
        status=register.status if register is not None else _NOT_STARTED,
        total=total,
        offset=offset,
        limit=limit,
        rows=tuple(rows),
        summary=summary,
    )


def attendance_summary(
    principal: Principal, *, academic_date: date, now: datetime, class_id: UUID | None = None
) -> AttendanceSummary:
    school_id = _school()
    authorize_tenant(principal, SUMMARY, object_school_id=school_id, now=now)
    ensure_default_states()
    expected = enrollment_services.attendance_expected_count(class_id=class_id)
    register = AttendanceRegister.objects.filter(academic_date=academic_date).first()
    return _summary_for(register, expected=expected, class_id=class_id)


def correct_attendance(
    principal: Principal,
    *,
    record_id: UUID,
    state_code: str,
    reason: str,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> AttendanceRecord:
    """Correct one record, preserving the previous state and the actor (INT-023)."""
    school_id = _school()
    authorize_tenant(principal, EDIT, object_school_id=school_id, now=now)
    reason = _require_reason(reason)
    with transaction.atomic():
        record = (
            AttendanceRecord.objects.select_related("state", "register")
            .filter(id=record_id)
            .first()
        )
        if record is None:
            raise NotFoundError("not found")
        new_state = _state_by_code(state_code)
        if new_state.id == record.state_id:
            raise ConflictError("the record already holds that state")
        previous = record.state
        actor = _actor(principal)
        AttendanceCorrection.objects.create(
            school_id=school_id,
            record=record,
            previous_state=previous,
            new_state=new_state,
            actor_id=actor,
            corrected_at=now,
            reason=reason,
        )
        record.state = new_state
        record.last_corrected_at = now
        record.last_corrected_by = actor
        record.save(update_fields=["state", "last_corrected_at", "last_corrected_by"])
    _emit(
        events_sink,
        events.ATTENDANCE_CORRECTED,
        now=now,
        entity_id=record.id,
        principal=principal,
        reason=reason,
    )
    return cast(AttendanceRecord, record)


def owner_overview(principal: Principal, *, now: datetime) -> AttendanceSummary | None:
    """Today's authoritative counts for a summary surface, or ``None`` when the caller may not read them.

    Used by the Owner command centre. It authorizes through the same summary codename as
    ``attendance_summary`` and returns ``None`` rather than raising so one unavailable metric cannot fail
    a dashboard; the caller publishes only what is genuinely readable. The date is the school's local
    today, derived on the server, never supplied by the client.
    """
    try:
        return attendance_summary(
            principal, academic_date=school_local_date(now, _school()), now=now
        )
    except ForbiddenError:
        return None


def close_register(
    principal: Principal,
    *,
    academic_date: date,
    reason: str,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> tuple[AttendanceRegister, int]:
    """Finalize the day: record the absent state for unmarked students, then close.

    This is the only path that turns UNMARKED into ABSENT, it is step-up-gated, and it emits one
    register-closure event naming how many students were recorded absent rather than one event per row.
    """
    school_id = _school()
    authorize_tenant(principal, CLOSE, object_school_id=school_id, now=now)
    reason = _require_reason(reason)
    ensure_default_states()
    with transaction.atomic():
        register = _register_for(academic_date, now, school_id=school_id, lock=True)
        if register.status == _CLOSED:
            raise ConflictError("the register is already closed")
        absent = _absent_state()
        actor = _actor(principal)
        marked = set(
            AttendanceRecord.objects.filter(register=register).values_list("student_id", flat=True)
        )
        to_create = [
            AttendanceRecord(
                school_id=school_id,
                register=register,
                student_id=student_id,
                enrollment_id=enrollment_id,
                state=absent,
                source=AttendanceRecord.Source.CLOSURE,
                marked_at=now,
                marked_by=actor,
            )
            for student_id, enrollment_id in enrollment_services.attendance_current_placements()
            if student_id not in marked
        ]
        if to_create:
            AttendanceRecord.objects.bulk_create(to_create, ignore_conflicts=True)
        register.status = _CLOSED
        register.closed_at = now
        register.closed_by = actor
        register.closed_reason = reason
        register.save(update_fields=["status", "closed_at", "closed_by", "closed_reason"])
    _emit(
        events_sink,
        events.REGISTER_CLOSED,
        now=now,
        entity_id=register.id,
        principal=principal,
        reason=f"{reason} | absent_recorded={len(to_create)}",
    )
    return register, len(to_create)
