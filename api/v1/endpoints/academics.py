"""Tenant-plane academics endpoints: the school's own class, arm, subject, session, term structure.

Every handler is thin: it resolves the authenticated tenant session to a policy principal through the
kernel security-context builder, calls exactly one ``domains.academics.services`` function, and
serialises the result to JSON-safe primitives. No handler does an ORM query, opens a transaction,
decides a permission or reads a school id from the body (ARC-006; ADR-0013). The bound school comes
from the resolved tenant context, never from the request, so a caller cannot name another school's
data (CRITICAL SECURITY PRINCIPLE, TEN-009).

Lifecycle rather than destruction (ADR-0017): ``DELETE`` is archive (``is_archived``) for configuration
and revoke (``revoked_at``) for an assignment, never a hard delete. No hard-delete route is exposed.

Route classification: none of these routes is named in ``settings.TENANT_OPTIONAL_ROUTE_NAMES``, so all
are tenant-required by default and fail closed when no active school can be resolved.
"""

from __future__ import annotations

from datetime import date
from typing import Any, cast
from uuid import UUID

from django.http import HttpRequest  # type: ignore[import-untyped]
from ninja import Router, Schema

from domains.academics import services
from platform_core.authorization import security_context
from platform_core.common.errors import UnauthorizedError
from platform_core.identity.authentication import utcnow

router = Router(tags=["academics"])


class DepartmentIn(Schema):
    name: str


class SessionCreateIn(Schema):
    name: str
    starts_on: date
    ends_on: date
    is_current: bool = False


class SessionUpdateIn(Schema):
    name: str | None = None
    starts_on: date | None = None
    ends_on: date | None = None


class TermCreateIn(Schema):
    session_id: UUID
    name: str
    order_index: int
    starts_on: date
    ends_on: date


class TermUpdateIn(Schema):
    name: str | None = None
    order_index: int | None = None
    starts_on: date | None = None
    ends_on: date | None = None


class ClassCreateIn(Schema):
    name: str
    order_index: int
    department_id: UUID | None = None


class ClassUpdateIn(Schema):
    name: str | None = None
    order_index: int | None = None
    department_id: UUID | None = None
    clear_department: bool = False


class ArmIn(Schema):
    name: str


class ProgressionCreateIn(Schema):
    from_class_id: UUID
    to_class_id: UUID | None = None


class ProgressionUpdateIn(Schema):
    to_class_id: UUID | None = None
    clear_target: bool = False


class SubjectCreateIn(Schema):
    name: str
    code: str


class SubjectUpdateIn(Schema):
    name: str | None = None
    code: str | None = None


class OfferingCreateIn(Schema):
    subject_id: UUID
    class_id: UUID
    arm_id: UUID | None = None
    session_id: UUID


class TeacherAssignmentCreateIn(Schema):
    staff_id: UUID
    offering_id: UUID
    term_id: UUID | None = None


class RevokeIn(Schema):
    reason: str = ""


class ClassTeacherAssignmentCreateIn(Schema):
    staff_id: UUID
    class_id: UUID
    arm_id: UUID | None = None
    session_id: UUID


def _require_session(request: HttpRequest) -> Any:
    session = getattr(request, "auth_session", None)
    if session is None:
        raise UnauthorizedError("Authentication required")
    return session


def _bound_school_id(request: HttpRequest) -> UUID:
    """The bound school, read from the resolved tenant context and never from the request body."""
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


def _department_payload(department: Any) -> dict[str, Any]:
    return {
        "id": str(department.id),
        "name": department.name,
        "is_archived": department.is_archived,
    }


def _session_payload(session: Any) -> dict[str, Any]:
    return {
        "id": str(session.id),
        "name": session.name,
        "starts_on": session.starts_on.isoformat(),
        "ends_on": session.ends_on.isoformat(),
        "is_current": session.is_current,
        "is_archived": session.is_archived,
    }


def _term_payload(term: Any) -> dict[str, Any]:
    return {
        "id": str(term.id),
        "session_id": str(term.session_id),
        "name": term.name,
        "order_index": term.order_index,
        "starts_on": term.starts_on.isoformat(),
        "ends_on": term.ends_on.isoformat(),
        "is_archived": term.is_archived,
    }


def _class_payload(school_class: Any) -> dict[str, Any]:
    return {
        "id": str(school_class.id),
        "name": school_class.name,
        "order_index": school_class.order_index,
        "department_id": (
            str(school_class.department_id) if school_class.department_id is not None else None
        ),
        "is_archived": school_class.is_archived,
    }


def _arm_payload(arm: Any) -> dict[str, Any]:
    return {
        "id": str(arm.id),
        "class_id": str(arm.school_class_id),
        "name": arm.name,
        "is_archived": arm.is_archived,
    }


def _progression_payload(progression: Any) -> dict[str, Any]:
    return {
        "id": str(progression.id),
        "from_class_id": str(progression.from_class_id),
        "to_class_id": (
            str(progression.to_class_id) if progression.to_class_id is not None else None
        ),
        "is_archived": progression.is_archived,
    }


def _subject_payload(subject: Any) -> dict[str, Any]:
    return {
        "id": str(subject.id),
        "name": subject.name,
        "code": subject.code,
        "is_archived": subject.is_archived,
    }


def _offering_payload(offering: Any) -> dict[str, Any]:
    return {
        "id": str(offering.id),
        "subject_id": str(offering.subject_id),
        "class_id": str(offering.school_class_id),
        "arm_id": str(offering.arm_id) if offering.arm_id is not None else None,
        "session_id": str(offering.session_id),
        "is_archived": offering.is_archived,
    }


def _teacher_assignment_payload(assignment: Any) -> dict[str, Any]:
    return {
        "id": str(assignment.id),
        "staff_id": str(assignment.staff_id),
        "offering_id": str(assignment.subject_class_assignment_id),
        "term_id": str(assignment.term_id) if assignment.term_id is not None else None,
        "revoked_at": (
            assignment.revoked_at.isoformat() if assignment.revoked_at is not None else None
        ),
    }


def _class_teacher_assignment_payload(assignment: Any) -> dict[str, Any]:
    return {
        "id": str(assignment.id),
        "staff_id": str(assignment.staff_id),
        "class_id": str(assignment.school_class_id),
        "arm_id": str(assignment.arm_id) if assignment.arm_id is not None else None,
        "session_id": str(assignment.session_id),
        "revoked_at": (
            assignment.revoked_at.isoformat() if assignment.revoked_at is not None else None
        ),
    }


@router.get("/overview")
def overview(request: HttpRequest) -> dict[str, Any]:
    """The live structure the configuration screen renders, in one read."""
    view = services.overview(_principal(request), now=utcnow())
    return {
        "sessions": [_session_payload(item) for item in view.sessions],
        "departments": [_department_payload(item) for item in view.departments],
        "classes": [_class_payload(item) for item in view.classes],
        "arms": [_arm_payload(item) for item in view.arms],
        "subjects": [_subject_payload(item) for item in view.subjects],
        "progressions": [_progression_payload(item) for item in view.progressions],
    }


@router.post("/departments")
def create_department(request: HttpRequest, payload: DepartmentIn) -> dict[str, Any]:
    department = services.create_department(_principal(request), name=payload.name, now=utcnow())
    return _department_payload(department)


@router.patch("/departments/{department_id}")
def update_department(
    request: HttpRequest, department_id: UUID, payload: DepartmentIn
) -> dict[str, Any]:
    department = services.update_department(
        _principal(request), department_id=department_id, name=payload.name, now=utcnow()
    )
    return _department_payload(department)


@router.delete("/departments/{department_id}")
def archive_department(request: HttpRequest, department_id: UUID) -> dict[str, Any]:
    """Retire a department. The row remains; its name is freed for a later department."""
    department = services.archive_department(
        _principal(request), department_id=department_id, now=utcnow()
    )
    return _department_payload(department)


@router.post("/sessions")
def create_session(request: HttpRequest, payload: SessionCreateIn) -> dict[str, Any]:
    session = services.create_session(
        _principal(request),
        name=payload.name,
        starts_on=payload.starts_on,
        ends_on=payload.ends_on,
        is_current=payload.is_current,
        now=utcnow(),
    )
    return _session_payload(session)


@router.patch("/sessions/{session_id}")
def update_session(
    request: HttpRequest, session_id: UUID, payload: SessionUpdateIn
) -> dict[str, Any]:
    session = services.update_session(
        _principal(request),
        session_id=session_id,
        name=payload.name,
        starts_on=payload.starts_on,
        ends_on=payload.ends_on,
        now=utcnow(),
    )
    return _session_payload(session)


@router.delete("/sessions/{session_id}")
def archive_session(request: HttpRequest, session_id: UUID) -> dict[str, Any]:
    """Retire a session. A current session must have its marker cleared first."""
    session = services.archive_session(_principal(request), session_id=session_id, now=utcnow())
    return _session_payload(session)


@router.post("/sessions/{session_id}/set-current")
def set_current_session(request: HttpRequest, session_id: UUID) -> dict[str, Any]:
    """Make one live session current, clearing the previous one in the same transaction."""
    session = services.set_current_session(_principal(request), session_id=session_id, now=utcnow())
    return _session_payload(session)


@router.get("/sessions/{session_id}/terms")
def list_terms(request: HttpRequest, session_id: UUID) -> dict[str, Any]:
    terms = services.list_terms(_principal(request), session_id=session_id, now=utcnow())
    return {"terms": [_term_payload(term) for term in terms]}


@router.post("/terms")
def create_term(request: HttpRequest, payload: TermCreateIn) -> dict[str, Any]:
    term = services.create_term(
        _principal(request),
        session_id=payload.session_id,
        name=payload.name,
        order_index=payload.order_index,
        starts_on=payload.starts_on,
        ends_on=payload.ends_on,
        now=utcnow(),
    )
    return _term_payload(term)


@router.patch("/terms/{term_id}")
def update_term(request: HttpRequest, term_id: UUID, payload: TermUpdateIn) -> dict[str, Any]:
    term = services.update_term(
        _principal(request),
        term_id=term_id,
        name=payload.name,
        order_index=payload.order_index,
        starts_on=payload.starts_on,
        ends_on=payload.ends_on,
        now=utcnow(),
    )
    return _term_payload(term)


@router.delete("/terms/{term_id}")
def archive_term(request: HttpRequest, term_id: UUID) -> dict[str, Any]:
    term = services.archive_term(_principal(request), term_id=term_id, now=utcnow())
    return _term_payload(term)


@router.post("/classes")
def create_class(request: HttpRequest, payload: ClassCreateIn) -> dict[str, Any]:
    school_class = services.create_class(
        _principal(request),
        name=payload.name,
        order_index=payload.order_index,
        department_id=payload.department_id,
        now=utcnow(),
    )
    return _class_payload(school_class)


@router.patch("/classes/{class_id}")
def update_class(request: HttpRequest, class_id: UUID, payload: ClassUpdateIn) -> dict[str, Any]:
    school_class = services.update_class(
        _principal(request),
        class_id=class_id,
        name=payload.name,
        order_index=payload.order_index,
        department_id=payload.department_id,
        clear_department=payload.clear_department,
        now=utcnow(),
    )
    return _class_payload(school_class)


@router.delete("/classes/{class_id}")
def archive_class(request: HttpRequest, class_id: UUID) -> dict[str, Any]:
    school_class = services.archive_class(_principal(request), class_id=class_id, now=utcnow())
    return _class_payload(school_class)


@router.post("/classes/{class_id}/arms")
def create_arm(request: HttpRequest, class_id: UUID, payload: ArmIn) -> dict[str, Any]:
    arm = services.create_arm(
        _principal(request), class_id=class_id, name=payload.name, now=utcnow()
    )
    return _arm_payload(arm)


@router.patch("/arms/{arm_id}")
def update_arm(request: HttpRequest, arm_id: UUID, payload: ArmIn) -> dict[str, Any]:
    arm = services.update_arm(_principal(request), arm_id=arm_id, name=payload.name, now=utcnow())
    return _arm_payload(arm)


@router.delete("/arms/{arm_id}")
def archive_arm(request: HttpRequest, arm_id: UUID) -> dict[str, Any]:
    arm = services.archive_arm(_principal(request), arm_id=arm_id, now=utcnow())
    return _arm_payload(arm)


@router.post("/progressions")
def create_progression(request: HttpRequest, payload: ProgressionCreateIn) -> dict[str, Any]:
    """Create a progression edge. A null target means the class graduates."""
    progression = services.create_progression(
        _principal(request),
        from_class_id=payload.from_class_id,
        to_class_id=payload.to_class_id,
        now=utcnow(),
    )
    return _progression_payload(progression)


@router.patch("/progressions/{progression_id}")
def update_progression(
    request: HttpRequest, progression_id: UUID, payload: ProgressionUpdateIn
) -> dict[str, Any]:
    """Change a progression target, or clear it to record graduation."""
    progression = services.update_progression(
        _principal(request),
        progression_id=progression_id,
        to_class_id=payload.to_class_id,
        clear_target=payload.clear_target,
        now=utcnow(),
    )
    return _progression_payload(progression)


@router.delete("/progressions/{progression_id}")
def archive_progression(request: HttpRequest, progression_id: UUID) -> dict[str, Any]:
    progression = services.archive_progression(
        _principal(request), progression_id=progression_id, now=utcnow()
    )
    return _progression_payload(progression)


@router.post("/subjects")
def create_subject(request: HttpRequest, payload: SubjectCreateIn) -> dict[str, Any]:
    subject = services.create_subject(
        _principal(request), name=payload.name, code=payload.code, now=utcnow()
    )
    return _subject_payload(subject)


@router.patch("/subjects/{subject_id}")
def update_subject(
    request: HttpRequest, subject_id: UUID, payload: SubjectUpdateIn
) -> dict[str, Any]:
    subject = services.update_subject(
        _principal(request),
        subject_id=subject_id,
        name=payload.name,
        code=payload.code,
        now=utcnow(),
    )
    return _subject_payload(subject)


@router.delete("/subjects/{subject_id}")
def archive_subject(request: HttpRequest, subject_id: UUID) -> dict[str, Any]:
    subject = services.archive_subject(_principal(request), subject_id=subject_id, now=utcnow())
    return _subject_payload(subject)


@router.get("/offerings")
def list_offerings(request: HttpRequest, session_id: UUID | None = None) -> dict[str, Any]:
    offerings = services.list_offerings(_principal(request), session_id=session_id, now=utcnow())
    return {"offerings": [_offering_payload(offering) for offering in offerings]}


@router.post("/offerings")
def create_offering(request: HttpRequest, payload: OfferingCreateIn) -> dict[str, Any]:
    """Offer a subject to a class (optionally one arm) in a session."""
    offering = services.create_offering(
        _principal(request),
        subject_id=payload.subject_id,
        class_id=payload.class_id,
        arm_id=payload.arm_id,
        session_id=payload.session_id,
        now=utcnow(),
    )
    return _offering_payload(offering)


@router.delete("/offerings/{offering_id}")
def archive_offering(request: HttpRequest, offering_id: UUID) -> dict[str, Any]:
    offering = services.archive_offering(_principal(request), offering_id=offering_id, now=utcnow())
    return _offering_payload(offering)


@router.get("/teacher-assignments")
def list_teacher_assignments(
    request: HttpRequest, session_id: UUID | None = None
) -> dict[str, Any]:
    assignments = services.list_teacher_assignments(
        _principal(request), session_id=session_id, now=utcnow()
    )
    return {
        "teacher_assignments": [
            _teacher_assignment_payload(assignment) for assignment in assignments
        ]
    }


@router.post("/teacher-assignments")
def assign_teacher(request: HttpRequest, payload: TeacherAssignmentCreateIn) -> dict[str, Any]:
    assignment = services.assign_teacher(
        _principal(request),
        staff_id=payload.staff_id,
        offering_id=payload.offering_id,
        term_id=payload.term_id,
        now=utcnow(),
    )
    return _teacher_assignment_payload(assignment)


@router.delete("/teacher-assignments/{assignment_id}")
def revoke_teacher_assignment(
    request: HttpRequest, assignment_id: UUID, payload: RevokeIn
) -> dict[str, Any]:
    """End an assignment by recording when it ended; the row and its attribution remain."""
    assignment = services.revoke_teacher_assignment(
        _principal(request),
        assignment_id=assignment_id,
        reason=payload.reason,
        now=utcnow(),
    )
    return _teacher_assignment_payload(assignment)


@router.get("/class-teacher-assignments")
def list_class_teacher_assignments(
    request: HttpRequest, session_id: UUID | None = None
) -> dict[str, Any]:
    assignments = services.list_class_teacher_assignments(
        _principal(request), session_id=session_id, now=utcnow()
    )
    return {
        "class_teacher_assignments": [
            _class_teacher_assignment_payload(assignment) for assignment in assignments
        ]
    }


@router.post("/class-teacher-assignments")
def assign_class_teacher(
    request: HttpRequest, payload: ClassTeacherAssignmentCreateIn
) -> dict[str, Any]:
    assignment = services.assign_class_teacher(
        _principal(request),
        staff_id=payload.staff_id,
        class_id=payload.class_id,
        arm_id=payload.arm_id,
        session_id=payload.session_id,
        now=utcnow(),
    )
    return _class_teacher_assignment_payload(assignment)


@router.delete("/class-teacher-assignments/{assignment_id}")
def revoke_class_teacher_assignment(
    request: HttpRequest, assignment_id: UUID, payload: RevokeIn
) -> dict[str, Any]:
    assignment = services.revoke_class_teacher_assignment(
        _principal(request),
        assignment_id=assignment_id,
        reason=payload.reason,
        now=utcnow(),
    )
    return _class_teacher_assignment_payload(assignment)
