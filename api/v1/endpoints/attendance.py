"""Tenant-plane attendance endpoints: daily student attendance by card scan or register.

Every handler is thin: it resolves the authenticated tenant session to a policy principal through the
kernel security-context builder, calls exactly one ``domains.attendance.services`` function, and
serialises the result to JSON-safe primitives. No handler does an ORM query, opens a transaction, decides
a permission or reads a school id from the request (ARC-006; ADR-0013). The bound school comes from the
resolved tenant context, never from the body, so a caller cannot name another school's data (CRITICAL
SECURITY PRINCIPLE, TEN-009).

Attendance time is server-authoritative. A scan never accepts a timestamp: the recorded instant is the
server's ``utcnow`` and the academic date is that instant in the school's own timezone. Read endpoints
may name an academic *date*, which is a day to look at, not a time to record.

A scanned code is identification only. ``POST /attendance/scan`` resolves an active card inside the bound
school under the caller's ``mark`` authority; possession of a code replaces no authentication and no
permission check. The scanner response is deliberately minimal - the name, placement and resulting state
needed for an immediate authorized confirmation - and never returns a student's wider record.

Route classification: none of these routes is named in ``settings.TENANT_OPTIONAL_ROUTE_NAMES``, so all
are tenant-required by default and fail closed when no active school can be resolved.
"""

from __future__ import annotations

from datetime import date
from typing import Any, cast
from uuid import UUID

from django.http import HttpRequest  # type: ignore[import-untyped]
from ninja import Router, Schema

from domains.attendance import services
from domains.attendance.clock import school_local_date
from platform_core.authorization import security_context
from platform_core.common.errors import UnauthorizedError
from platform_core.identity.authentication import utcnow

router = Router(tags=["attendance"])


class ScanIn(Schema):
    card_public_id: str


class MarkIn(Schema):
    student_id: UUID
    state_code: str
    note: str = ""


class CorrectionIn(Schema):
    state_code: str
    reason: str


class CloseIn(Schema):
    reason: str
    academic_date: date | None = None


def _require_session(request: HttpRequest) -> Any:
    session = getattr(request, "auth_session", None)
    if session is None:
        raise UnauthorizedError("Authentication required")
    return session


def _bound_school_id(request: HttpRequest) -> UUID:
    """The bound school, read from the resolved tenant context and never from the request."""
    school_id = getattr(request, "active_school_id", None) or getattr(
        getattr(request, "tenant", None), "school_id", None
    )
    if school_id is None:
        raise UnauthorizedError("Authentication required")
    return cast(UUID, school_id)


def _principal(request: HttpRequest) -> Any:
    return security_context.tenant_principal_from_session(
        session=_require_session(request), school_id=_bound_school_id(request), now=utcnow()
    )


def _today(request: HttpRequest) -> date:
    return school_local_date(utcnow(), _bound_school_id(request))


def _scan_payload(result: services.ScanResult) -> dict[str, Any]:
    """The minimum needed for immediate confirmation. No student id, no wider record."""
    return {
        "full_name": result.full_name,
        "class_name": result.class_name,
        "arm_name": result.arm_name,
        "state_code": result.state_code,
        "state_label": result.state_label,
        "marked_at": result.marked_at_local.isoformat(),
        "source": result.source,
        "already_marked": result.already_marked,
        "message": result.message,
    }


def _summary_payload(summary: services.AttendanceSummary) -> dict[str, Any]:
    return {
        "expected": summary.expected,
        "marked": summary.marked,
        "present": summary.present,
        "absent": summary.absent,
        "unmarked": summary.unmarked,
        "counts": [
            {"code": code, "label": label, "value": value} for code, label, value in summary.counts
        ],
    }


def _row_payload(row: services.RegisterRow) -> dict[str, Any]:
    return {
        "record_id": str(row.record_id) if row.record_id is not None else None,
        "student_id": str(row.student_id),
        "full_name": row.full_name,
        "admission_number": row.admission_number,
        "class_name": row.class_name,
        "arm_name": row.arm_name,
        "session_name": row.session_name,
        "state_code": row.state_code,
        "state_label": row.state_label,
        "marked_at": row.marked_at.isoformat() if row.marked_at is not None else None,
        "source": row.source,
        "restricted": row.restricted,
    }


@router.get("/states")
def list_states(request: HttpRequest) -> dict[str, Any]:
    """The school's attendance vocabulary, seeded with defaults on first read."""
    states = services.list_states(_principal(request), now=utcnow())
    return {
        "states": [
            {
                "code": state.code,
                "label": state.label,
                "order_index": state.order_index,
                "counts_as_present": state.counts_as_present,
                "is_absent": state.is_absent,
            }
            for state in states
        ]
    }


@router.get("/register")
def register_view(
    request: HttpRequest,
    academic_date: date | None = None,
    class_id: UUID | None = None,
    offset: int = 0,
    limit: int = 100,
) -> dict[str, Any]:
    """A bounded page of one day's register plus the day's real counts."""
    view = services.register_view(
        _principal(request),
        academic_date=academic_date or _today(request),
        now=utcnow(),
        class_id=class_id,
        offset=offset,
        limit=limit,
    )
    return {
        "academic_date": view.academic_date.isoformat(),
        "status": view.status,
        "total": view.total,
        "offset": view.offset,
        "limit": view.limit,
        "rows": [_row_payload(row) for row in view.rows],
        "summary": _summary_payload(view.summary),
    }


@router.get("/summary")
def attendance_summary(
    request: HttpRequest, academic_date: date | None = None, class_id: UUID | None = None
) -> dict[str, Any]:
    summary = services.attendance_summary(
        _principal(request),
        academic_date=academic_date or _today(request),
        now=utcnow(),
        class_id=class_id,
    )
    return {
        "academic_date": (academic_date or _today(request)).isoformat(),
        "summary": _summary_payload(summary),
    }


@router.post("/scan")
def scan(request: HttpRequest, payload: ScanIn) -> dict[str, Any]:
    """Mark the card's student present, under the caller's authority. Idempotent per student per day."""
    result = services.scan_and_mark(
        _principal(request), card_public_id=payload.card_public_id, now=utcnow()
    )
    return _scan_payload(result)


@router.post("/mark")
def mark(request: HttpRequest, payload: MarkIn) -> dict[str, Any]:
    """Record a student's attendance from the manual register."""
    result = services.mark_manual(
        _principal(request),
        student_id=payload.student_id,
        state_code=payload.state_code,
        note=payload.note,
        now=utcnow(),
    )
    return _scan_payload(result)


@router.post("/records/{record_id}/correct")
def correct(request: HttpRequest, record_id: UUID, payload: CorrectionIn) -> dict[str, Any]:
    """Correct one record, preserving the previous state and the actor (INT-023)."""
    record = services.correct_attendance(
        _principal(request),
        record_id=record_id,
        state_code=payload.state_code,
        reason=payload.reason,
        now=utcnow(),
    )
    return {
        "record_id": str(record.id),
        "state_code": record.state.code,
        "state_label": record.state.label,
        "last_corrected_at": (
            record.last_corrected_at.isoformat() if record.last_corrected_at is not None else None
        ),
    }


@router.post("/register/close")
def close(request: HttpRequest, payload: CloseIn) -> dict[str, Any]:
    """Finalize a day's register: unmarked students become the school's absent state, then it closes."""
    register, absent_recorded = services.close_register(
        _principal(request),
        academic_date=payload.academic_date or _today(request),
        reason=payload.reason,
        now=utcnow(),
    )
    return {
        "register_id": str(register.id),
        "academic_date": register.academic_date.isoformat(),
        "status": register.status,
        "absent_recorded": absent_recorded,
        "closed_at": register.closed_at.isoformat() if register.closed_at is not None else None,
    }
