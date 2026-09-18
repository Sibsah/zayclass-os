"""Tenant-plane enrollment endpoints: the minimum People and Enrollment foundation academics needs.

Every handler is thin: it resolves the authenticated tenant session to a policy principal through the
kernel security-context builder, calls exactly one ``domains.enrollment.services`` function, and
serialises the result to JSON-safe primitives. No handler does an ORM query, opens a transaction,
decides a permission or reads a school id from the body (ARC-006; ADR-0013). The bound school comes
from the resolved tenant context, never from the request, so a caller cannot name another school's
data (CRITICAL SECURITY PRINCIPLE, TEN-009).

Lifecycle rather than destruction (ADR-0017): a guardian relationship is ended with ``is_active`` set
false, a student is withdrawn by recording the outcome on the enrollment, and a promotion writes a
*new* enrollment rather than rewriting history. No hard-delete route is exposed.

Route classification: none of these routes is named in ``settings.TENANT_OPTIONAL_ROUTE_NAMES``, so all
are tenant-required by default and fail closed when no active school can be resolved.
"""

from __future__ import annotations

from datetime import date
from typing import Any, cast
from uuid import UUID

from django.http import HttpRequest  # type: ignore[import-untyped]
from ninja import Router, Schema

from domains.enrollment import services
from platform_core.authorization import security_context
from platform_core.common.errors import UnauthorizedError
from platform_core.identity.authentication import utcnow

router = Router(tags=["enrollment"])


class StudentCreateIn(Schema):
    admission_number: str
    first_name: str
    last_name: str
    date_of_birth: date
    middle_name: str = ""
    gender: str = ""
    admission_date: date | None = None


class StudentUpdateIn(Schema):
    first_name: str | None = None
    middle_name: str | None = None
    last_name: str | None = None
    date_of_birth: date | None = None
    gender: str | None = None
    admission_date: date | None = None
    status: str | None = None


class StaffCreateIn(Schema):
    user_id: UUID
    first_name: str
    last_name: str
    department_id: UUID | None = None
    employment_status: str = "active"


class StaffUpdateIn(Schema):
    first_name: str | None = None
    last_name: str | None = None
    employment_status: str | None = None
    department_id: UUID | None = None
    clear_department: bool = False


class GuardianCreateIn(Schema):
    full_name: str
    reason: str
    user_id: UUID | None = None


class GuardianRelationshipCreateIn(Schema):
    student_id: UUID
    guardian_id: UUID
    relationship: str
    reason: str
    is_primary_contact: bool = False
    is_emergency_contact: bool = False
    may_receive_communication: bool = False
    may_authorize_pickup: bool = False


class GuardianRelationshipUpdateIn(Schema):
    reason: str
    relationship: str | None = None
    is_primary_contact: bool | None = None
    is_emergency_contact: bool | None = None
    may_receive_communication: bool | None = None
    may_authorize_pickup: bool | None = None


class GuardianRelationshipEndIn(Schema):
    reason: str


class EnrollmentCreateIn(Schema):
    student_id: UUID
    session_id: UUID
    class_id: UUID
    enrolled_on: date
    arm_id: UUID | None = None
    campus_id: UUID | None = None


class WithdrawIn(Schema):
    reason: str


class PromotionDecisionIn(Schema):
    enrollment_id: UUID
    outcome: str
    to_session_id: UUID | None = None
    to_class_id: UUID | None = None
    to_arm_id: UUID | None = None
    note: str = ""


class PromotionsIn(Schema):
    decisions: list[PromotionDecisionIn]


class GuardianProfileCreateIn(Schema):
    full_name: str
    phone: str = ""
    email: str = ""
    address: str = ""
    user_id: UUID | None = None


class GuardianProfileUpdateIn(Schema):
    full_name: str | None = None
    phone: str | None = None
    email: str | None = None
    address: str | None = None


class StaffRecordCreateIn(Schema):
    user_id: UUID
    first_name: str
    last_name: str
    job_title: str = ""
    category: str = "academic"
    employee_number: str = ""
    department_id: UUID | None = None
    employment_status: str = "active"
    date_of_birth: date | None = None
    personal_phone: str = ""


class StaffRecordUpdateIn(Schema):
    first_name: str | None = None
    last_name: str | None = None
    job_title: str | None = None
    category: str | None = None
    employee_number: str | None = None
    employment_status: str | None = None
    date_of_birth: date | None = None
    personal_phone: str | None = None
    department_id: UUID | None = None
    clear_department: bool = False


class StudentImportIn(Schema):
    csv_text: str


class StudentImportConfirmIn(Schema):
    csv_text: str
    reason: str


class StudentExportIn(Schema):
    reason: str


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


def _student_payload(student: Any) -> dict[str, Any]:
    return {
        "id": str(student.id),
        "admission_number": student.admission_number,
        "first_name": student.first_name,
        "middle_name": student.middle_name,
        "last_name": student.last_name,
        "date_of_birth": student.date_of_birth.isoformat(),
        "gender": student.gender,
        "admission_date": (student.admission_date.isoformat() if student.admission_date else None),
        "status": student.status,
        "restriction_state": student.restriction_state,
    }


def _staff_payload(profile: Any) -> dict[str, Any]:
    return {
        "id": str(profile.id),
        "user_id": str(profile.user_id),
        "first_name": profile.first_name,
        "last_name": profile.last_name,
        "job_title": profile.job_title,
        "category": profile.category,
        "employee_number": profile.employee_number,
        "department_id": str(profile.department_id) if profile.department_id else None,
        "employment_status": profile.employment_status,
        "restriction_state": profile.restriction_state,
    }


def _guardian_payload(guardian: Any) -> dict[str, Any]:
    return {
        "id": str(guardian.id),
        "full_name": guardian.full_name,
        "user_id": str(guardian.user_id) if guardian.user_id is not None else None,
        "restriction_state": guardian.restriction_state,
    }


def _guardian_profile_payload(guardian: Any) -> dict[str, Any]:
    """The profile payload: contact data is included only because the codename gates this read."""
    return {
        "id": str(guardian.id),
        "full_name": guardian.full_name,
        "phone": guardian.phone,
        "email": guardian.email,
        "address": guardian.address,
        "user_id": str(guardian.user_id) if guardian.user_id is not None else None,
        "restriction_state": guardian.restriction_state,
    }


def _relationship_payload(relationship: Any) -> dict[str, Any]:
    return {
        "id": str(relationship.id),
        "student_id": str(relationship.student_id),
        "guardian_id": str(relationship.guardian_id),
        "relationship": relationship.relationship,
        "is_primary_contact": relationship.is_primary_contact,
        "is_emergency_contact": relationship.is_emergency_contact,
        "may_receive_communication": relationship.may_receive_communication,
        "may_authorize_pickup": relationship.may_authorize_pickup,
        "is_active": relationship.is_active,
    }


def _enrollment_payload(enrollment: Any) -> dict[str, Any]:
    return {
        "id": str(enrollment.id),
        "student_id": str(enrollment.student_id),
        "session_id": str(enrollment.session_id),
        "class_id": str(enrollment.school_class_id),
        "arm_id": str(enrollment.arm_id) if enrollment.arm_id is not None else None,
        "campus_id": str(enrollment.campus_id) if enrollment.campus_id is not None else None,
        "status": enrollment.status,
        "enrolled_on": enrollment.enrolled_on.isoformat(),
    }


def _promotion_payload(record: Any) -> dict[str, Any]:
    return {
        "id": str(record.id),
        "student_id": str(record.student_id),
        "from_enrollment_id": str(record.from_enrollment_id),
        "to_enrollment_id": (
            str(record.to_enrollment_id) if record.to_enrollment_id is not None else None
        ),
        "outcome": record.outcome,
        "decided_by": str(record.decided_by) if record.decided_by is not None else None,
        "decided_at": record.decided_at.isoformat(),
        "note": record.note,
    }


@router.get("/students")
def list_students(
    request: HttpRequest,
    school_class_id: UUID | None = None,
    session_id: UUID | None = None,
) -> dict[str, Any]:
    """List the school's students, optionally narrowed to a class and/or session."""
    students = services.list_students(
        _principal(request),
        now=utcnow(),
        school_class_id=school_class_id,
        session_id=session_id,
    )
    return {"students": [_student_payload(student) for student in students]}


@router.get("/students/{student_id}")
def get_student(request: HttpRequest, student_id: UUID) -> dict[str, Any]:
    student = services.get_student(_principal(request), student_id=student_id, now=utcnow())
    return _student_payload(student)


@router.post("/students")
def create_student(request: HttpRequest, payload: StudentCreateIn) -> dict[str, Any]:
    """Create a student record. Placement is a separate ``enroll_student`` call."""
    student = services.create_student(
        _principal(request),
        admission_number=payload.admission_number,
        first_name=payload.first_name,
        middle_name=payload.middle_name,
        last_name=payload.last_name,
        date_of_birth=payload.date_of_birth,
        gender=payload.gender,
        admission_date=payload.admission_date,
        now=utcnow(),
    )
    return _student_payload(student)


@router.patch("/students/{student_id}")
def update_student(
    request: HttpRequest, student_id: UUID, payload: StudentUpdateIn
) -> dict[str, Any]:
    student = services.update_student(
        _principal(request),
        student_id=student_id,
        first_name=payload.first_name,
        middle_name=payload.middle_name,
        last_name=payload.last_name,
        date_of_birth=payload.date_of_birth,
        gender=payload.gender,
        admission_date=payload.admission_date,
        status=payload.status,
        now=utcnow(),
    )
    return _student_payload(student)


@router.get("/alumni")
def list_alumni(request: HttpRequest) -> dict[str, Any]:
    """Students whose history contains a terminal outcome and who have no active placement."""
    students = services.list_alumni(_principal(request), now=utcnow())
    return {"alumni": [_student_payload(student) for student in students]}


@router.get("/staff")
def list_staff(request: HttpRequest) -> dict[str, Any]:
    """List the school's staff records, for the teacher-assignment picker."""
    profiles = services.list_staff(_principal(request), now=utcnow())
    return {"staff": [_staff_payload(profile) for profile in profiles]}


@router.post("/staff")
def create_staff_profile(request: HttpRequest, payload: StaffCreateIn) -> dict[str, Any]:
    """Create the minimal employment record a teacher assignment references."""
    profile = services.create_staff_profile(
        _principal(request),
        user_id=payload.user_id,
        first_name=payload.first_name,
        last_name=payload.last_name,
        department_id=payload.department_id,
        employment_status=payload.employment_status,
        now=utcnow(),
    )
    return _staff_payload(profile)


@router.patch("/staff/{staff_profile_id}")
def update_staff_profile(
    request: HttpRequest, staff_profile_id: UUID, payload: StaffUpdateIn
) -> dict[str, Any]:
    profile = services.update_staff_profile(
        _principal(request),
        staff_profile_id=staff_profile_id,
        first_name=payload.first_name,
        last_name=payload.last_name,
        employment_status=payload.employment_status,
        department_id=payload.department_id,
        clear_department=payload.clear_department,
        now=utcnow(),
    )
    return _staff_payload(profile)


@router.post("/guardians")
def create_guardian(request: HttpRequest, payload: GuardianCreateIn) -> dict[str, Any]:
    """Create a guardian record. A guardian gains no access until a relationship links them."""
    guardian = services.create_guardian(
        _principal(request),
        full_name=payload.full_name,
        reason=payload.reason,
        user_id=payload.user_id,
        now=utcnow(),
    )
    return _guardian_payload(guardian)


@router.post("/guardian-relationships")
def link_guardian(request: HttpRequest, payload: GuardianRelationshipCreateIn) -> dict[str, Any]:
    """Link a guardian to a student. This is the act that grants a parent access to a child."""
    relationship = services.link_guardian(
        _principal(request),
        student_id=payload.student_id,
        guardian_id=payload.guardian_id,
        relationship=payload.relationship,
        reason=payload.reason,
        is_primary_contact=payload.is_primary_contact,
        is_emergency_contact=payload.is_emergency_contact,
        may_receive_communication=payload.may_receive_communication,
        may_authorize_pickup=payload.may_authorize_pickup,
        now=utcnow(),
    )
    return _relationship_payload(relationship)


@router.patch("/guardian-relationships/{relationship_id}")
def update_guardian_relationship(
    request: HttpRequest, relationship_id: UUID, payload: GuardianRelationshipUpdateIn
) -> dict[str, Any]:
    """Change the terms of an existing relationship. The link is never silently widened."""
    relationship = services.update_guardian_relationship(
        _principal(request),
        relationship_id=relationship_id,
        reason=payload.reason,
        relationship=payload.relationship,
        is_primary_contact=payload.is_primary_contact,
        is_emergency_contact=payload.is_emergency_contact,
        may_receive_communication=payload.may_receive_communication,
        may_authorize_pickup=payload.may_authorize_pickup,
        now=utcnow(),
    )
    return _relationship_payload(relationship)


@router.delete("/guardian-relationships/{relationship_id}")
def end_guardian_relationship(
    request: HttpRequest, relationship_id: UUID, payload: GuardianRelationshipEndIn
) -> dict[str, Any]:
    """End a relationship non-destructively: the link stops granting access, the record remains."""
    relationship = services.end_guardian_relationship(
        _principal(request),
        relationship_id=relationship_id,
        reason=payload.reason,
        now=utcnow(),
    )
    return _relationship_payload(relationship)


@router.get("/enrollments")
def list_enrollments(
    request: HttpRequest,
    student_id: UUID | None = None,
    session_id: UUID | None = None,
    class_id: UUID | None = None,
) -> dict[str, Any]:
    enrollments = services.list_enrollments(
        _principal(request),
        student_id=student_id,
        session_id=session_id,
        class_id=class_id,
        now=utcnow(),
    )
    return {"enrollments": [_enrollment_payload(enrollment) for enrollment in enrollments]}


@router.post("/enrollments")
def enroll_student(request: HttpRequest, payload: EnrollmentCreateIn) -> dict[str, Any]:
    """Place a student in a class for a session by creating an enrollment row."""
    enrollment = services.enroll_student(
        _principal(request),
        student_id=payload.student_id,
        session_id=payload.session_id,
        class_id=payload.class_id,
        enrolled_on=payload.enrolled_on,
        arm_id=payload.arm_id,
        campus_id=payload.campus_id,
        now=utcnow(),
    )
    return _enrollment_payload(enrollment)


@router.post("/enrollments/{enrollment_id}/withdraw")
def withdraw_student(
    request: HttpRequest, enrollment_id: UUID, payload: WithdrawIn
) -> dict[str, Any]:
    """Withdraw a student, recording the outcome instead of destroying history."""
    enrollment = services.withdraw_student(
        _principal(request),
        enrollment_id=enrollment_id,
        reason=payload.reason,
        now=utcnow(),
    )
    return _enrollment_payload(enrollment)


@router.post("/promotions")
def promote_enrollments(request: HttpRequest, payload: PromotionsIn) -> dict[str, Any]:
    """Record one or more confirmed placement outcomes in a single transaction.

    The engine recommends and a human confirms (interim C-14 position); the handler carries the
    confirmation by building a ``PromotionDecision`` per item and nothing else.
    """
    decisions = [
        services.PromotionDecision(
            enrollment_id=item.enrollment_id,
            outcome=item.outcome,
            to_session_id=item.to_session_id,
            to_class_id=item.to_class_id,
            to_arm_id=item.to_arm_id,
            note=item.note,
        )
        for item in payload.decisions
    ]
    records = services.promote_enrollments(_principal(request), decisions=decisions, now=utcnow())
    return {"records": [_promotion_payload(record) for record in records]}


# --------------------------------------------------------------------------------------------------
# PROMPT 10 - People management: guardian profiles, staff directory and bulk import/export
# --------------------------------------------------------------------------------------------------


@router.get("/guardians")
def list_guardians(
    request: HttpRequest, query: str = "", limit: int = 50, offset: int = 0
) -> dict[str, Any]:
    """A bounded page of guardian records for staff who may read guardian profiles."""
    guardians, total = services.list_guardians(
        _principal(request), now=utcnow(), query=query, limit=limit, offset=offset
    )
    return {
        "guardians": [_guardian_profile_payload(guardian) for guardian in guardians],
        "total": total,
    }


@router.get("/guardians/{guardian_id}")
def get_guardian(request: HttpRequest, guardian_id: UUID) -> dict[str, Any]:
    """Read one guardian profile. The object rule limits a guardian to their own record."""
    guardian = services.get_guardian(_principal(request), guardian_id=guardian_id, now=utcnow())
    return _guardian_profile_payload(guardian)


@router.post("/guardians/profiles")
def create_guardian_profile(
    request: HttpRequest, payload: GuardianProfileCreateIn
) -> dict[str, Any]:
    """Create a guardian with contact data. This grants no access to any child."""
    guardian = services.create_guardian_profile(
        _principal(request),
        full_name=payload.full_name,
        phone=payload.phone,
        email=payload.email,
        address=payload.address,
        user_id=payload.user_id,
        now=utcnow(),
    )
    return _guardian_profile_payload(guardian)


@router.patch("/guardians/{guardian_id}")
def update_guardian_profile(
    request: HttpRequest, guardian_id: UUID, payload: GuardianProfileUpdateIn
) -> dict[str, Any]:
    """Change a guardian's profile fields. This never links or unlinks a child."""
    guardian = services.update_guardian_profile(
        _principal(request),
        guardian_id=guardian_id,
        full_name=payload.full_name,
        phone=payload.phone,
        email=payload.email,
        address=payload.address,
        now=utcnow(),
    )
    return _guardian_profile_payload(guardian)


@router.get("/guardians/{guardian_id}/children")
def list_guardian_children(request: HttpRequest, guardian_id: UUID) -> dict[str, Any]:
    """The students an active relationship links to this guardian."""
    students = services.list_children_of_guardian(
        _principal(request), guardian_id=guardian_id, now=utcnow()
    )
    return {"students": [_student_payload(student) for student in students]}


@router.get("/staff-directory")
def list_staff_directory(
    request: HttpRequest,
    query: str = "",
    category: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """A bounded page of the staff directory. The sensitive subset needs its own codename."""
    profiles, total = services.list_staff_directory(
        _principal(request),
        now=utcnow(),
        query=query,
        category=category,
        limit=limit,
        offset=offset,
    )
    return {"staff": [_staff_payload(profile) for profile in profiles], "total": total}


@router.get("/staff-directory/{staff_profile_id}")
def get_staff_directory_record(request: HttpRequest, staff_profile_id: UUID) -> dict[str, Any]:
    """Read one staff employment record, without its sensitive subset."""
    profile = services.get_staff_record(
        _principal(request), staff_profile_id=staff_profile_id, now=utcnow()
    )
    return _staff_payload(profile)


@router.get("/staff-directory/{staff_profile_id}/sensitive")
def get_staff_sensitive_record(request: HttpRequest, staff_profile_id: UUID) -> dict[str, Any]:
    """Read the sensitive subset of a staff record under its own codename, and nothing else."""
    principal = _principal(request)
    services.require_sensitive_staff_read(principal, now=utcnow())
    profile = services.get_staff_record(principal, staff_profile_id=staff_profile_id, now=utcnow())
    return {
        "id": str(profile.id),
        "date_of_birth": (profile.date_of_birth.isoformat() if profile.date_of_birth else None),
        "personal_phone": profile.personal_phone,
    }


@router.post("/staff-directory")
def create_staff_record(request: HttpRequest, payload: StaffRecordCreateIn) -> dict[str, Any]:
    """Create a full staff employment record. A job title or category confers no authority."""
    profile = services.create_staff_record(
        _principal(request),
        user_id=payload.user_id,
        first_name=payload.first_name,
        last_name=payload.last_name,
        job_title=payload.job_title,
        category=payload.category,
        employee_number=payload.employee_number,
        department_id=payload.department_id,
        employment_status=payload.employment_status,
        date_of_birth=payload.date_of_birth,
        personal_phone=payload.personal_phone,
        now=utcnow(),
    )
    return _staff_payload(profile)


@router.patch("/staff-directory/{staff_profile_id}")
def update_staff_record(
    request: HttpRequest, staff_profile_id: UUID, payload: StaffRecordUpdateIn
) -> dict[str, Any]:
    """Change a staff employment record. A job-title change changes no authority."""
    profile = services.update_staff_record(
        _principal(request),
        staff_profile_id=staff_profile_id,
        first_name=payload.first_name,
        last_name=payload.last_name,
        job_title=payload.job_title,
        category=payload.category,
        employee_number=payload.employee_number,
        employment_status=payload.employment_status,
        date_of_birth=payload.date_of_birth,
        personal_phone=payload.personal_phone,
        department_id=payload.department_id,
        clear_department=payload.clear_department,
        now=utcnow(),
    )
    return _staff_payload(profile)


@router.post("/students/import/preview")
def preview_student_import(request: HttpRequest, payload: StudentImportIn) -> dict[str, Any]:
    """Validate an import and report every problem, without writing a single row."""
    preview = services.preview_student_import(
        _principal(request), csv_text=payload.csv_text, now=utcnow()
    )
    return {
        "total": preview.total,
        "valid": preview.valid,
        "errors": [{"line": error.line, "message": error.message} for error in preview.errors],
        "rows": preview.rows,
    }


@router.post("/students/import/confirm")
def confirm_student_import(request: HttpRequest, payload: StudentImportConfirmIn) -> dict[str, Any]:
    """Import validated students in one transaction, or import nothing."""
    imported = services.confirm_student_import(
        _principal(request),
        csv_text=payload.csv_text,
        reason=payload.reason,
        now=utcnow(),
    )
    return {"imported": imported}


@router.post("/students/export")
def export_students(request: HttpRequest, payload: StudentExportIn) -> dict[str, Any]:
    """Export the school's students as CSV after step-up and a typed reason."""
    csv_text = services.export_students_csv(
        _principal(request), reason=payload.reason, now=utcnow()
    )
    return {"csv": csv_text}
