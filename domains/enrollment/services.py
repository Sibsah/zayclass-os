"""Enrollment services: the People and Enrollment foundation for PROMPT 9 and PROMPT 10.

Every function authorizes first, through ``policies.authorize_tenant``, and reads the school from
``require_tenant()``. No function accepts a school id: the tenant is server-derived, so a body or query
field can never name another school (CRITICAL SECURITY PRINCIPLE, TEN-009). Rows are reached through the
tenant-scoped manager, so a foreign object resolves to nothing rather than to another school's data.

PROMPT 9 built the minimum foundation so ``academics.TeacherAssignment`` can reference a real
``StaffProfile``, so a student placement is a row in ``Enrollment`` rather than a writable class column,
and so parent-to-child isolation (PRM-019) is decided against real relationship data. PROMPT 10 adds the
production People surface on top of it: guardian profiles and contact data, the staff directory and
employment record, and student bulk import/export. Person documents live in ``documents.py``. The
Prompt-9 functions that exist only to serve the academic shell are retained unchanged and are explicitly
*not* the Prompt-10 surface.

Guardian profile authority and relationship authority are deliberately separate codenames: editing
ordinary profile fields never reassigns which guardian may reach a child. Staff ``job_title`` and
``category`` are descriptive and never authorize anything (PRM-066, ADR-0013).

Lifecycle rather than destruction (ADR-0017). A relationship ends by ``is_active = False``; a student is
withdrawn by recording the outcome on the enrollment; a promotion writes a *new* enrollment and marks the
old one. No function here deletes a row, and no function rewrites the session, class or arm a historical
enrollment names.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, TypeVar, cast
from uuid import UUID

from django.db import IntegrityError, transaction  # type: ignore[import-untyped]
from django.db.models import Exists, OuterRef, Q, QuerySet  # type: ignore[import-untyped]

from domains.academics import services as academics_services
from domains.enrollment import events
from domains.enrollment.events import SecurityEventSink
from domains.enrollment.models import (
    Enrollment,
    Guardian,
    GuardianRelationship,
    PromotionRecord,
    RestrictionState,
    StaffProfile,
    Student,
    StudentCard,
)
from domains.enrollment.policies import (
    authorize_tenant,
    require_guardian_access,
    require_staff_plane,
)
from platform_core.authorization.policies import Principal
from platform_core.common.errors import ConflictError, ForbiddenError, NotFoundError
from platform_core.identity.models import SchoolMembership, User
from platform_core.tenancy.context import require_tenant
from platform_core.tenancy.models import Campus

VIEW_LIST = "enrollment.view_student_list"
CREATE_STUDENT = "enrollment.create_student"
EDIT_STUDENT = "enrollment.edit_student"
MANAGE_RELATIONSHIP = "enrollment.manage_guardian_relationship"
WITHDRAW_STUDENT = "enrollment.withdraw_student"
PROMOTE_STUDENTS = "enrollment.promote_students"
VIEW_ALUMNI = "enrollment.view_alumni"
ASSIGN_TEACHER = "academics.assign_teacher"
MANAGE_GUARDIAN_PROFILE = "enrollment.manage_guardian_profile"
IMPORT_STUDENTS = "enrollment.import_students"
EXPORT_STUDENTS = "enrollment.export_students"
STAFF_VIEW_DIRECTORY = "staff.view_directory"
STAFF_MANAGE_PROFILE = "staff.manage_profile"
STAFF_VIEW_SENSITIVE = "staff.view_sensitive_profile"

# A page of a People list is capped so a caller cannot ask the server to materialise an entire school in
# one response. The cap is applied rather than trusted to the client.
_MAX_PAGE = 100
_DEFAULT_PAGE = 50

# A bulk export is bounded. Exceeding the cap is a refusal, not a silent truncation, so a caller cannot
# believe they exported a whole cohort when they exported an arbitrary prefix.
_MAX_EXPORT = 5000

# The fixed column order of a student export, and the leading characters a spreadsheet treats as a
# formula/control prefix. Both are export-serialisation concerns only; see ``_csv_cell``.
_EXPORT_COLUMNS = (
    "admission_number",
    "first_name",
    "middle_name",
    "last_name",
    "date_of_birth",
    "gender",
    "admission_date",
    "status",
)
_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

_TERMINAL = (
    Enrollment.Status.TRANSFERRED,
    Enrollment.Status.WITHDRAWN,
    Enrollment.Status.GRADUATED,
)
_PROMOTION_OUTCOMES = frozenset(
    {
        Enrollment.Status.PROMOTED,
        Enrollment.Status.REPEATED,
        Enrollment.Status.TRANSFERRED,
        Enrollment.Status.WITHDRAWN,
        Enrollment.Status.GRADUATED,
    }
)

_Model = TypeVar("_Model", bound=Any)


@dataclass(frozen=True, slots=True)
class PromotionDecision:
    """One student's confirmed placement outcome for a promotion run (WORKFLOWS.md section 12).

    The interim C-14 position is that an engine recommends and a human confirms. This carries the
    confirmation: ``to_session_id`` is required for a promotion or repeat, and ``to_class_id`` defaults
    to the school's own live ``ClassProgression`` edge rather than to any arithmetic on ``order_index``.
    """

    enrollment_id: UUID
    outcome: str
    to_session_id: UUID | None = None
    to_class_id: UUID | None = None
    to_arm_id: UUID | None = None
    note: str = ""


def _school() -> UUID:
    return cast("UUID", require_tenant().school_id)


def _actor(principal: Principal) -> UUID | None:
    return principal.user.id if principal.user is not None else None


def _find(model: type[_Model], entity_id: UUID) -> _Model:
    # Scope by the bound school at the application layer as well as through row-level security, so a
    # guessed id from another school is not-found here even if a future deployment drops a policy.
    queryset = model.objects.filter(id=entity_id, school_id=_school())
    obj = queryset.first()
    if obj is None:
        raise NotFoundError("not found")
    return cast("_Model", obj)


def _lock_student(student_id: UUID) -> None:
    """Serialize every placement transition for one student on the student row.

    A withdrawal or promotion locks the source enrollment and then the student, always in that order,
    so two transitions of *different* enrollments of the same student cannot both derive the student's
    status from a stale set of active placements. The lock is held for the caller's transaction.
    """
    Student.objects.select_for_update().filter(id=student_id).first()


def _sync_student_status(student_id: UUID) -> None:
    """Derive ``Student.status`` from whether any active placement remains (LOW-5).

    A student is ``INACTIVE`` only when no active ``Enrollment`` remains; withdrawing or terminally
    transitioning one placement while another active placement exists leaves the student active. No
    other enrollment history is rewritten.
    """
    has_active = Enrollment.objects.filter(
        student_id=student_id, status=Enrollment.Status.ACTIVE
    ).exists()
    Student.objects.filter(id=student_id).update(
        status=Student.Status.ACTIVE if has_active else Student.Status.INACTIVE
    )


def _require_reason(reason: str, message: str) -> str:
    reason = reason.strip()
    if not reason:
        raise ConflictError(message)
    return reason


def _require_user(user_id: UUID) -> None:
    if not User.objects.filter(id=user_id).exists():
        raise NotFoundError("not found")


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


# --------------------------------------------------------------------------------------------------
# Reads
# --------------------------------------------------------------------------------------------------


def list_students(
    principal: Principal,
    *,
    now: datetime,
    school_class_id: UUID | None = None,
    session_id: UUID | None = None,
) -> list[Student]:
    """List the school's students, optionally narrowed to a class and/or session.

    A tombstoned student is never listed. The class/session narrowing reads the enrollment history, so
    "the students of a class in a session" is answered from placement rows rather than from any current
    class column.
    """
    authorize_tenant(principal, VIEW_LIST, object_school_id=_school(), now=now)
    queryset = Student.objects.exclude(restriction_state=RestrictionState.TOMBSTONED)
    if school_class_id is not None:
        queryset = queryset.filter(enrollments__school_class_id=school_class_id)
    if session_id is not None:
        queryset = queryset.filter(enrollments__session_id=session_id)
    return list(queryset.distinct().order_by("last_name", "first_name"))


def get_student(principal: Principal, *, student_id: UUID, now: datetime) -> Student:
    """Read one student, enforcing the guardian/own-record object check (PRM-019, SEC-002)."""
    from domains.enrollment.policies import require_student_access

    require_student_access(principal, student_id=student_id, now=now)
    return _find(Student, student_id)


def list_alumni(principal: Principal, *, now: datetime) -> list[Student]:
    """Students whose history contains a terminal outcome and who have no active placement."""
    authorize_tenant(principal, VIEW_ALUMNI, object_school_id=_school(), now=now)
    terminal = Student.objects.filter(enrollments__status__in=_TERMINAL)
    active = Student.objects.filter(enrollments__status=Enrollment.Status.ACTIVE)
    return list(
        terminal.exclude(id__in=active.values("id")).distinct().order_by("last_name", "first_name")
    )


def list_staff(principal: Principal, *, now: datetime) -> list[StaffProfile]:
    """List the school's staff records, for the teacher-assignment picker PROMPT 9 owns."""
    authorize_tenant(principal, ASSIGN_TEACHER, object_school_id=_school(), now=now)
    require_staff_plane(principal)
    return list(
        StaffProfile.objects.exclude(restriction_state=RestrictionState.TOMBSTONED).order_by(
            "last_name", "first_name"
        )
    )


@dataclass(frozen=True, slots=True)
class DashboardCounts:
    """The People counts a principal may publish on a dashboard, or ``None`` where not permitted.

    A metric is present only when the caller holds the codename that authorizes reading that class of
    person record, so the dashboard never discloses a count the caller could not read directly. The
    counts are tenant-scoped by the same manager and row-level security as every other read.
    """

    students: int | None = None
    guardians: int | None = None
    staff: int | None = None


def dashboard_counts(principal: Principal, *, now: datetime) -> DashboardCounts:
    """Count the school's live people, gated per metric by the matching read codename.

    Each metric authorizes independently and is omitted rather than refused when the caller lacks the
    codename: a dashboard is a summary surface, and one unavailable metric must not fail the others.
    Nothing here trusts a role name; the codenames are the same ones the individual list services use.
    """
    school_id = _school()
    counts: dict[str, int] = {}
    try:
        authorize_tenant(principal, VIEW_LIST, object_school_id=school_id, now=now)
        counts["students"] = Student.objects.exclude(
            restriction_state=RestrictionState.TOMBSTONED
        ).count()
    except ForbiddenError:
        pass
    try:
        authorize_tenant(
            principal,
            "enrollment.view_guardian_profile",
            object_school_id=school_id,
            now=now,
        )
        require_staff_plane(principal)
        counts["guardians"] = Guardian.objects.exclude(
            restriction_state=RestrictionState.TOMBSTONED
        ).count()
    except ForbiddenError:
        pass
    try:
        authorize_tenant(principal, STAFF_VIEW_DIRECTORY, object_school_id=school_id, now=now)
        require_staff_plane(principal)
        counts["staff"] = StaffProfile.objects.exclude(
            restriction_state=RestrictionState.TOMBSTONED
        ).count()
    except ForbiddenError:
        pass
    return DashboardCounts(**counts)


def students_without_active_enrollment(
    principal: Principal, *, session_id: UUID, now: datetime
) -> int | None:
    """Count live students with no active placement in the given session, or ``None`` without access.

    This backs the Owner command centre's setup prompt. It is a *derived* read over the enrollment
    history rather than a stored flag, so it can never drift from the placements themselves. It is gated
    by the same student-list codename as the student count: a caller who cannot list students learns
    nothing from this. The session id is caller-supplied, but the placements are reached through the
    tenant-scoped manager, so a foreign or unknown session yields the full student count of the bound
    school and never another school's rows (TEN-009).
    """
    try:
        authorize_tenant(principal, VIEW_LIST, object_school_id=_school(), now=now)
    except ForbiddenError:
        return None
    placed = Enrollment.objects.filter(
        student_id=OuterRef("pk"),
        session_id=session_id,
        status=Enrollment.Status.ACTIVE,
    )
    return int(
        Student.objects.exclude(restriction_state=RestrictionState.TOMBSTONED)
        .annotate(zc_has_active=Exists(placed))
        .filter(zc_has_active=False)
        .count()
    )


def list_enrollments(
    principal: Principal,
    *,
    student_id: UUID | None,
    session_id: UUID | None,
    class_id: UUID | None,
    now: datetime,
) -> list[Enrollment]:
    """List placements, in stable order, narrowed by the given student, session and class.

    When a student is named the guardian/own-record object rule decides access (PRM-019, SEC-002);
    otherwise the ordinary list codename authorizes the read. ``class_id`` narrows on the model's
    ``school_class_id``, and a foreign school's placement never resolves through the scoped manager.
    """
    from domains.enrollment.policies import require_student_access

    if student_id is not None:
        require_student_access(principal, student_id=student_id, now=now)
    else:
        authorize_tenant(principal, VIEW_LIST, object_school_id=_school(), now=now)
    queryset = Enrollment.objects.all()
    if student_id is not None:
        queryset = queryset.filter(student_id=student_id)
    if session_id is not None:
        queryset = queryset.filter(session_id=session_id)
    if class_id is not None:
        queryset = queryset.filter(school_class_id=class_id)
    return list(queryset.order_by("enrolled_on", "id"))


# --------------------------------------------------------------------------------------------------
# Students
# --------------------------------------------------------------------------------------------------


def create_student(
    principal: Principal,
    *,
    admission_number: str,
    first_name: str,
    last_name: str,
    date_of_birth: date,
    now: datetime,
    middle_name: str = "",
    gender: str = "",
    admission_date: date | None = None,
    events_sink: SecurityEventSink | None = None,
) -> Student:
    """Create a student record. Placement is a separate ``enroll_student`` call."""
    authorize_tenant(principal, CREATE_STUDENT, object_school_id=_school(), now=now)
    with transaction.atomic():
        try:
            student: Student = Student.objects.create(
                school_id=_school(),
                admission_number=admission_number.strip(),
                first_name=first_name.strip(),
                middle_name=middle_name.strip(),
                last_name=last_name.strip(),
                date_of_birth=date_of_birth,
                gender=gender.strip(),
                admission_date=admission_date,
            )
        except IntegrityError as exc:
            raise ConflictError("a student with that admission number already exists") from exc
    _emit(events_sink, events.STUDENT_CREATED, now=now, entity_id=student.id, principal=principal)
    return student


def update_student(
    principal: Principal,
    *,
    student_id: UUID,
    now: datetime,
    first_name: str | None = None,
    middle_name: str | None = None,
    last_name: str | None = None,
    date_of_birth: date | None = None,
    gender: str | None = None,
    admission_date: date | None = None,
    events_sink: SecurityEventSink | None = None,
) -> Student:
    """Change a student's ordinary profile fields.

    ``Student.status`` is deliberately not writable here: it is derived from the student's Placement
    history by the enrollment lifecycle (``_sync_student_status``), and a generic profile edit must not
    be able to desynchronise it from that history.
    """
    authorize_tenant(principal, EDIT_STUDENT, object_school_id=_school(), now=now)
    with transaction.atomic():
        student = _find(Student, student_id)
        fields: list[str] = []
        if first_name is not None:
            student.first_name = first_name.strip()
            fields.append("first_name")
        if middle_name is not None:
            student.middle_name = middle_name.strip()
            fields.append("middle_name")
        if last_name is not None:
            student.last_name = last_name.strip()
            fields.append("last_name")
        if date_of_birth is not None:
            student.date_of_birth = date_of_birth
            fields.append("date_of_birth")
        if gender is not None:
            student.gender = gender.strip()
            fields.append("gender")
        if admission_date is not None:
            student.admission_date = admission_date
            fields.append("admission_date")
        if fields:
            student.save(update_fields=fields)
    _emit(events_sink, events.STUDENT_UPDATED, now=now, entity_id=student.id, principal=principal)
    return student


# --------------------------------------------------------------------------------------------------
# Guardians and their relationships to students
# --------------------------------------------------------------------------------------------------


def create_guardian(
    principal: Principal,
    *,
    full_name: str,
    reason: str,
    now: datetime,
    user_id: UUID | None = None,
    events_sink: SecurityEventSink | None = None,
) -> Guardian:
    """Create a guardian record. A guardian gains no access until a relationship links them."""
    authorize_tenant(principal, MANAGE_RELATIONSHIP, object_school_id=_school(), now=now)
    reason = _require_reason(reason, "a typed reason is required to create a guardian")
    if user_id is not None:
        _require_user(user_id)
    with transaction.atomic():
        guardian: Guardian = Guardian.objects.create(
            school_id=_school(), full_name=full_name.strip(), user_id=user_id
        )
    _emit(
        events_sink,
        events.GUARDIAN_CREATED,
        now=now,
        entity_id=guardian.id,
        principal=principal,
        reason=reason,
    )
    return guardian


def link_guardian(
    principal: Principal,
    *,
    student_id: UUID,
    guardian_id: UUID,
    relationship: str,
    reason: str,
    now: datetime,
    is_primary_contact: bool = False,
    is_emergency_contact: bool = False,
    may_receive_communication: bool = False,
    may_authorize_pickup: bool = False,
    events_sink: SecurityEventSink | None = None,
) -> GuardianRelationship:
    """Link a guardian to a student. This is the act that grants a parent access to a child."""
    authorize_tenant(principal, MANAGE_RELATIONSHIP, object_school_id=_school(), now=now)
    reason = _require_reason(reason, "a typed reason is required to link a guardian to a student")
    student = _find(Student, student_id)
    guardian = _find(Guardian, guardian_id)
    if student.restriction_state == RestrictionState.TOMBSTONED:
        raise ConflictError("the student is not active")
    if guardian.restriction_state == RestrictionState.TOMBSTONED:
        raise ConflictError("the guardian is not active")
    with transaction.atomic():
        try:
            link: GuardianRelationship = GuardianRelationship.objects.create(
                school_id=_school(),
                student=student,
                guardian=guardian,
                relationship=relationship.strip(),
                is_primary_contact=is_primary_contact,
                is_emergency_contact=is_emergency_contact,
                may_receive_communication=may_receive_communication,
                may_authorize_pickup=may_authorize_pickup,
            )
        except IntegrityError as exc:
            raise ConflictError(
                "that guardian relationship already exists or another primary contact is set"
            ) from exc
    _emit(
        events_sink,
        events.GUARDIAN_RELATIONSHIP_CREATED,
        now=now,
        entity_id=link.id,
        principal=principal,
        reason=reason,
    )
    return link


def update_guardian_relationship(
    principal: Principal,
    *,
    relationship_id: UUID,
    reason: str,
    now: datetime,
    relationship: str | None = None,
    is_primary_contact: bool | None = None,
    is_emergency_contact: bool | None = None,
    may_receive_communication: bool | None = None,
    may_authorize_pickup: bool | None = None,
    events_sink: SecurityEventSink | None = None,
) -> GuardianRelationship:
    """Change the terms of an existing relationship. The link is never silently widened."""
    authorize_tenant(principal, MANAGE_RELATIONSHIP, object_school_id=_school(), now=now)
    reason = _require_reason(reason, "a typed reason is required to change a guardian relationship")
    with transaction.atomic():
        link = _find(GuardianRelationship, relationship_id)
        if not link.is_active:
            raise ConflictError("the relationship has ended")
        fields: list[str] = []
        if relationship is not None:
            link.relationship = relationship.strip()
            fields.append("relationship")
        if is_primary_contact is not None:
            link.is_primary_contact = is_primary_contact
            fields.append("is_primary_contact")
        if is_emergency_contact is not None:
            link.is_emergency_contact = is_emergency_contact
            fields.append("is_emergency_contact")
        if may_receive_communication is not None:
            link.may_receive_communication = may_receive_communication
            fields.append("may_receive_communication")
        if may_authorize_pickup is not None:
            link.may_authorize_pickup = may_authorize_pickup
            fields.append("may_authorize_pickup")
        try:
            if fields:
                link.save(update_fields=fields)
        except IntegrityError as exc:
            raise ConflictError("another primary contact is already set for the student") from exc
    _emit(
        events_sink,
        events.GUARDIAN_RELATIONSHIP_UPDATED,
        now=now,
        entity_id=link.id,
        principal=principal,
        reason=reason,
    )
    return link


def end_guardian_relationship(
    principal: Principal,
    *,
    relationship_id: UUID,
    reason: str,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> GuardianRelationship:
    """End a relationship non-destructively: the link stops granting access, the record remains."""
    authorize_tenant(principal, MANAGE_RELATIONSHIP, object_school_id=_school(), now=now)
    reason = _require_reason(reason, "a typed reason is required to end a guardian relationship")
    with transaction.atomic():
        link = _find(GuardianRelationship, relationship_id)
        if link.is_active:
            link.is_active = False
            link.is_primary_contact = False
            link.is_emergency_contact = False
            link.save(update_fields=["is_active", "is_primary_contact", "is_emergency_contact"])
    _emit(
        events_sink,
        events.GUARDIAN_RELATIONSHIP_ENDED,
        now=now,
        entity_id=link.id,
        principal=principal,
        reason=reason,
    )
    return link


# --------------------------------------------------------------------------------------------------
# Staff records (the employment record TeacherAssignment references)
# --------------------------------------------------------------------------------------------------


def _require_staff_membership(user_id: UUID) -> None:
    """PRM-068: the user must hold an active staff membership in *this* school.

    The database composite foreign key into ``school_membership(user_id, school_id, person_type)`` is the
    structural guarantee; this check refuses earlier with an authorization error rather than letting an
    ineligible user produce a driver exception, and it is what makes the refusal a policy decision.
    """
    eligible = SchoolMembership.objects.filter(
        user_id=user_id,
        school_id=_school(),
        person_type=SchoolMembership.PersonType.STAFF,
        status=SchoolMembership.Status.ACTIVE,
    ).exists()
    if not eligible:
        raise ForbiddenError("Not permitted")


def create_staff_profile(
    principal: Principal,
    *,
    user_id: UUID,
    first_name: str,
    last_name: str,
    now: datetime,
    department_id: UUID | None = None,
    employment_status: str = "active",
    events_sink: SecurityEventSink | None = None,
) -> StaffProfile:
    """Create the minimal employment record a teacher assignment references.

    This is NOT the PROMPT 10 staff/HR surface. It exists so an administrator can make an existing staff
    member assignable to a subject, and no write here confers or implies ``platform.*`` authority
    (PRM-066, PRM-068).
    """
    authorize_tenant(principal, ASSIGN_TEACHER, object_school_id=_school(), now=now)
    require_staff_plane(principal)
    _require_user(user_id)
    _require_staff_membership(user_id)
    if department_id is not None:
        academics_services.require_live_department(department_id)
    with transaction.atomic():
        try:
            profile: StaffProfile = StaffProfile.objects.create(
                school_id=_school(),
                user_id=user_id,
                first_name=first_name.strip(),
                last_name=last_name.strip(),
                department_id=department_id,
                employment_status=employment_status.strip(),
            )
        except IntegrityError as exc:
            raise ConflictError("the user already has a staff profile in this school") from exc
    _emit(
        events_sink,
        events.STAFF_PROFILE_CREATED,
        now=now,
        entity_id=profile.id,
        principal=principal,
    )
    return profile


def update_staff_profile(
    principal: Principal,
    *,
    staff_profile_id: UUID,
    now: datetime,
    first_name: str | None = None,
    last_name: str | None = None,
    employment_status: str | None = None,
    department_id: UUID | None = None,
    clear_department: bool = False,
    events_sink: SecurityEventSink | None = None,
) -> StaffProfile:
    authorize_tenant(principal, ASSIGN_TEACHER, object_school_id=_school(), now=now)
    require_staff_plane(principal)
    with transaction.atomic():
        profile = _find(StaffProfile, staff_profile_id)
        fields: list[str] = []
        if first_name is not None:
            profile.first_name = first_name.strip()
            fields.append("first_name")
        if last_name is not None:
            profile.last_name = last_name.strip()
            fields.append("last_name")
        if employment_status is not None:
            profile.employment_status = employment_status.strip()
            fields.append("employment_status")
        if clear_department:
            profile.department = None
            fields.append("department")
        elif department_id is not None:
            academics_services.require_live_department(department_id)
            profile.department_id = department_id
            fields.append("department")
        if fields:
            profile.save(update_fields=fields)
    _emit(
        events_sink,
        events.STAFF_PROFILE_UPDATED,
        now=now,
        entity_id=profile.id,
        principal=principal,
    )
    return profile


# --------------------------------------------------------------------------------------------------
# Enrollment and promotion
# --------------------------------------------------------------------------------------------------


def enroll_student(
    principal: Principal,
    *,
    student_id: UUID,
    session_id: UUID,
    class_id: UUID,
    enrolled_on: date,
    now: datetime,
    arm_id: UUID | None = None,
    campus_id: UUID | None = None,
    events_sink: SecurityEventSink | None = None,
) -> Enrollment:
    """Place a student in a class for a session by creating an enrollment row."""
    authorize_tenant(principal, CREATE_STUDENT, object_school_id=_school(), now=now)
    academics_services.require_placement_targets(
        session_id=session_id, class_id=class_id, arm_id=arm_id
    )
    campus = None
    if campus_id is not None:
        campus = Campus.objects.filter(id=campus_id).first()
        if campus is None:
            raise NotFoundError("not found")
    with transaction.atomic():
        student = Student.objects.select_for_update().filter(id=student_id).first()
        if student is None:
            raise NotFoundError("not found")
        if student.restriction_state == RestrictionState.TOMBSTONED:
            raise ConflictError("the student is not active")
        try:
            enrollment: Enrollment = Enrollment.objects.create(
                school_id=_school(),
                student=student,
                session_id=session_id,
                school_class_id=class_id,
                arm_id=arm_id,
                campus=campus,
                status=Enrollment.Status.ACTIVE,
                enrolled_on=enrolled_on,
            )
        except IntegrityError as exc:
            raise ConflictError(
                "the student already has an active enrollment in that session"
            ) from exc
        _sync_student_status(student.id)
    _emit(
        events_sink,
        events.ENROLLMENT_CREATED,
        now=now,
        entity_id=enrollment.id,
        principal=principal,
    )
    return enrollment


def withdraw_student(
    principal: Principal,
    *,
    enrollment_id: UUID,
    reason: str,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> Enrollment:
    """Withdraw a student from the school, recording the outcome instead of destroying history.

    The source enrollment is locked before it is read, so a withdrawal and a promotion of the same
    placement serialize: whichever commits first decides the outcome and the other is refused rather
    than overwriting it. The student row is locked next so the derived status cannot be computed from
    a stale set of active placements.
    """
    authorize_tenant(principal, WITHDRAW_STUDENT, object_school_id=_school(), now=now)
    reason = _require_reason(reason, "a typed reason is required to withdraw a student")
    with transaction.atomic():
        enrollment: Enrollment | None = (
            Enrollment.objects.select_for_update().filter(id=enrollment_id).first()
        )
        if enrollment is None:
            raise NotFoundError("not found")
        if enrollment.status != Enrollment.Status.ACTIVE:
            raise ConflictError("only an active enrollment can be withdrawn")
        _lock_student(enrollment.student_id)
        enrollment.status = Enrollment.Status.WITHDRAWN
        enrollment.save(update_fields=["status"])
        _sync_student_status(enrollment.student_id)
    _emit(
        events_sink,
        events.ENROLLMENT_WITHDRAWN,
        now=now,
        entity_id=enrollment.id,
        principal=principal,
        reason=reason,
    )
    return enrollment


def promote_enrollments(
    principal: Principal,
    *,
    decisions: list[PromotionDecision],
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> list[PromotionRecord]:
    """Record one or more confirmed placement outcomes in a single transaction.

    A promotion or repeat creates a new active enrollment for the target session and marks the source
    enrollment with the outcome; a transfer, withdrawal or graduation creates no successor. The source
    row's student, session, class, arm and enrollment date are never touched, so the prior placement is
    byte-identical afterwards apart from its status, which is the outcome itself.

    A terminal outcome (transfer, withdrawal, graduation) ends the student's placement and therefore
    requires a typed note, the same reason-mandatory rule ``withdraw_student`` enforces (LOW-1). The
    whole run is one transaction: a refused decision rolls back every successor and record it wrote.
    """
    authorize_tenant(principal, PROMOTE_STUDENTS, object_school_id=_school(), now=now)
    require_staff_plane(principal)
    if not decisions:
        raise ConflictError("at least one promotion decision is required")
    records: list[PromotionRecord] = []
    with transaction.atomic():
        for decision in decisions:
            records.append(_apply_promotion(principal, decision, now=now))
    for record in records:
        _emit(
            events_sink,
            events.PROMOTION_RECORDED,
            now=now,
            entity_id=record.id,
            principal=principal,
            reason=record.outcome,
        )
    return records


def _apply_promotion(
    principal: Principal, decision: PromotionDecision, *, now: datetime
) -> PromotionRecord:
    if decision.outcome not in _PROMOTION_OUTCOMES:
        raise ConflictError("unknown promotion outcome")
    # The row lock is the serialization point: a concurrent withdrawal or promotion of this same
    # enrollment blocks until this transaction commits and then re-evaluates the ACTIVE predicate,
    # so the two cannot both write a contradictory outcome (MEDIUM-1).
    enrollment = (
        Enrollment.objects.select_for_update()
        .filter(id=decision.enrollment_id, status=Enrollment.Status.ACTIVE)
        .first()
    )
    if enrollment is None:
        raise NotFoundError("not found")
    if decision.outcome in _TERMINAL:
        _require_reason(
            decision.note,
            "a typed reason is required to record a terminal placement outcome",
        )
    _lock_student(enrollment.student_id)

    to_enrollment: Enrollment | None = None
    if decision.outcome in (Enrollment.Status.PROMOTED, Enrollment.Status.REPEATED):
        if decision.to_session_id is None:
            raise ConflictError("a target session is required to promote or repeat a student")
        if decision.to_session_id == enrollment.session_id:
            raise ConflictError("the target session is the current placement's session")
        to_class_id = _target_class_id(enrollment, decision)
        academics_services.require_placement_targets(
            session_id=decision.to_session_id,
            class_id=to_class_id,
            arm_id=decision.to_arm_id,
        )
        try:
            to_enrollment = Enrollment.objects.create(
                school_id=_school(),
                student_id=enrollment.student_id,
                session_id=decision.to_session_id,
                school_class_id=to_class_id,
                arm_id=decision.to_arm_id,
                campus_id=enrollment.campus_id,
                status=Enrollment.Status.ACTIVE,
                enrolled_on=now.date(),
            )
        except IntegrityError as exc:
            raise ConflictError(
                "the student already has an active enrollment in the target session"
            ) from exc

    enrollment.status = decision.outcome
    enrollment.save(update_fields=["status"])
    _sync_student_status(enrollment.student_id)
    try:
        record: PromotionRecord = PromotionRecord.objects.create(
            school_id=_school(),
            student=enrollment.student,
            from_enrollment=enrollment,
            to_enrollment=to_enrollment,
            outcome=decision.outcome,
            decided_by=_actor(principal),
            decided_at=now,
            note=decision.note.strip(),
        )
    except IntegrityError as exc:
        raise ConflictError("an outcome is already recorded for that enrollment") from exc
    return record


def _target_class_id(enrollment: Enrollment, decision: PromotionDecision) -> UUID:
    """Resolve the class a promoted/repeated student moves to, from the school's own edges."""
    if decision.to_class_id is not None:
        return decision.to_class_id
    if decision.outcome == Enrollment.Status.REPEATED:
        return cast(UUID, enrollment.school_class_id)
    target = academics_services.resolve_progression_target(from_class_id=enrollment.school_class_id)
    if target is None:
        raise ConflictError(
            "no live progression from the current class; supply a target class or record graduation"
        )
    return target


# --------------------------------------------------------------------------------------------------
# PROMPT 10 - People reads, guardian profiles, staff records and bulk import/export
# --------------------------------------------------------------------------------------------------


def _clamp_page(limit: int, offset: int) -> tuple[int, int]:
    if limit <= 0:
        limit = _DEFAULT_PAGE
    return min(limit, _MAX_PAGE), max(offset, 0)


def search_students(
    principal: Principal,
    *,
    now: datetime,
    query: str = "",
    limit: int = _DEFAULT_PAGE,
    offset: int = 0,
) -> tuple[list[Student], int]:
    """A bounded page of students, most-recent names first, with a total for the caller's pager.

    The search is by the school's own admission number and the person's name. It never reads a current
    class column: a caller that wants "the students of a class" uses ``list_students`` with a session,
    which answers from enrollment history.
    """
    authorize_tenant(principal, VIEW_LIST, object_school_id=_school(), now=now)
    limit, offset = _clamp_page(limit, offset)
    queryset = Student.objects.exclude(restriction_state=RestrictionState.TOMBSTONED)
    text = query.strip()
    if text:
        queryset = queryset.filter(
            Q(admission_number__icontains=text)
            | Q(first_name__icontains=text)
            | Q(middle_name__icontains=text)
            | Q(last_name__icontains=text)
        )
    total = queryset.count()
    page = list(queryset.order_by("last_name", "first_name", "id")[offset : offset + limit])
    return page, total


def list_guardians(
    principal: Principal,
    *,
    now: datetime,
    query: str = "",
    limit: int = _DEFAULT_PAGE,
    offset: int = 0,
) -> tuple[list[Guardian], int]:
    """A bounded page of guardian records for staff who may read guardian profiles.

    This is a staff directory operation, not a guardian self-service one: a guardian learns about other
    families only through the relationships that are disclosed to them, never by listing every guardian.
    """
    authorize_tenant(
        principal, "enrollment.view_guardian_profile", object_school_id=_school(), now=now
    )
    require_staff_plane(principal)
    limit, offset = _clamp_page(limit, offset)
    queryset = Guardian.objects.exclude(restriction_state=RestrictionState.TOMBSTONED)
    text = query.strip()
    if text:
        queryset = queryset.filter(
            Q(full_name__icontains=text) | Q(phone__icontains=text) | Q(email__icontains=text)
        )
    total = queryset.count()
    page = list(queryset.order_by("full_name", "id")[offset : offset + limit])
    return page, total


def get_guardian(principal: Principal, *, guardian_id: UUID, now: datetime) -> Guardian:
    """Read one guardian, enforcing the guardian-own-record object check."""
    require_guardian_access(principal, guardian_id=guardian_id, now=now)
    return _find(Guardian, guardian_id)


def list_children_of_guardian(
    principal: Principal, *, guardian_id: UUID, now: datetime
) -> list[Student]:
    """The students an *active* relationship links to this guardian.

    Access to the guardian record is checked first (own record or staff), so this cannot be used to
    enumerate another family's children. Only active links count: ending a relationship removes the
    child from this list without deleting any history.
    """
    require_guardian_access(principal, guardian_id=guardian_id, now=now)
    student_ids = GuardianRelationship.objects.filter(
        guardian_id=guardian_id, is_active=True
    ).values("student_id")
    return list(
        Student.objects.exclude(restriction_state=RestrictionState.TOMBSTONED)
        .filter(id__in=student_ids)
        .order_by("last_name", "first_name", "id")
    )


def list_staff_directory(
    principal: Principal,
    *,
    now: datetime,
    query: str = "",
    category: str | None = None,
    limit: int = _DEFAULT_PAGE,
    offset: int = 0,
) -> tuple[list[StaffProfile], int]:
    """A bounded page of the staff directory. Sensitive fields are not read by this codename."""
    authorize_tenant(principal, STAFF_VIEW_DIRECTORY, object_school_id=_school(), now=now)
    require_staff_plane(principal)
    limit, offset = _clamp_page(limit, offset)
    queryset = StaffProfile.objects.exclude(restriction_state=RestrictionState.TOMBSTONED)
    if category is not None:
        if category not in StaffProfile.Category.values:
            raise ConflictError("unknown staff category")
        queryset = queryset.filter(category=category)
    text = query.strip()
    if text:
        queryset = queryset.filter(
            Q(first_name__icontains=text)
            | Q(last_name__icontains=text)
            | Q(employee_number__icontains=text)
            | Q(job_title__icontains=text)
        )
    total = queryset.count()
    page = list(queryset.order_by("last_name", "first_name", "id")[offset : offset + limit])
    return page, total


def get_staff_record(
    principal: Principal, *, staff_profile_id: UUID, now: datetime
) -> StaffProfile:
    """Read one staff record. The sensitive subset is a separate codename, checked by the caller/API."""
    authorize_tenant(principal, STAFF_VIEW_DIRECTORY, object_school_id=_school(), now=now)
    require_staff_plane(principal)
    return _find(StaffProfile, staff_profile_id)


def _authorize_sensitive_staff(principal: Principal, *, now: datetime) -> None:
    authorize_tenant(principal, STAFF_VIEW_SENSITIVE, object_school_id=_school(), now=now)
    require_staff_plane(principal)


def require_sensitive_staff_read(principal: Principal, *, now: datetime) -> None:
    """The second, narrower check for reading the sensitive subset of a staff record."""
    _authorize_sensitive_staff(principal, now=now)


def require_sensitive_staff_write(principal: Principal, *, now: datetime) -> None:
    """The second, narrower check for *writing* the sensitive subset of a staff record.

    ``staff.view_sensitive_profile`` is the ratified codename that gates both visibility and mutation of
    the bounded Prompt-10 sensitive StaffProfile subset (``date_of_birth`` and ``personal_phone``). It
    confers no safeguarding, health, private HR case, query or platform access; those remain outside this
    module. This is a pragmatic reuse of the existing permission surface, not a new authority.
    """
    _authorize_sensitive_staff(principal, now=now)


def create_guardian_profile(
    principal: Principal,
    *,
    full_name: str,
    now: datetime,
    phone: str = "",
    email: str = "",
    address: str = "",
    user_id: UUID | None = None,
    events_sink: SecurityEventSink | None = None,
) -> Guardian:
    """Create a guardian with contact data. The profile authority, not the relationship authority."""
    authorize_tenant(principal, MANAGE_GUARDIAN_PROFILE, object_school_id=_school(), now=now)
    if user_id is not None:
        _require_user(user_id)
    name = full_name.strip()
    if not name:
        raise ConflictError("a guardian name is required")
    with transaction.atomic():
        try:
            guardian: Guardian = Guardian.objects.create(
                school_id=_school(),
                full_name=name,
                phone=phone.strip(),
                email=email.strip(),
                address=address.strip(),
                user_id=user_id,
            )
        except IntegrityError as exc:
            raise ConflictError("that user is already a guardian in this school") from exc
    _emit(
        events_sink,
        events.GUARDIAN_CREATED,
        now=now,
        entity_id=guardian.id,
        principal=principal,
    )
    return guardian


def update_guardian_profile(
    principal: Principal,
    *,
    guardian_id: UUID,
    now: datetime,
    full_name: str | None = None,
    phone: str | None = None,
    email: str | None = None,
    address: str | None = None,
    events_sink: SecurityEventSink | None = None,
) -> Guardian:
    """Change a guardian's profile fields. This never links or unlinks a child."""
    authorize_tenant(principal, MANAGE_GUARDIAN_PROFILE, object_school_id=_school(), now=now)
    with transaction.atomic():
        guardian = _find(Guardian, guardian_id)
        fields: list[str] = []
        if full_name is not None:
            name = full_name.strip()
            if not name:
                raise ConflictError("a guardian name is required")
            guardian.full_name = name
            fields.append("full_name")
        if phone is not None:
            guardian.phone = phone.strip()
            fields.append("phone")
        if email is not None:
            guardian.email = email.strip()
            fields.append("email")
        if address is not None:
            guardian.address = address.strip()
            fields.append("address")
        if fields:
            guardian.save(update_fields=fields)
    _emit(
        events_sink,
        events.GUARDIAN_UPDATED,
        now=now,
        entity_id=guardian.id,
        principal=principal,
    )
    return guardian


def create_staff_record(
    principal: Principal,
    *,
    user_id: UUID,
    first_name: str,
    last_name: str,
    now: datetime,
    job_title: str = "",
    category: str = StaffProfile.Category.ACADEMIC,
    employee_number: str = "",
    department_id: UUID | None = None,
    employment_status: str = "active",
    date_of_birth: date | None = None,
    personal_phone: str = "",
    events_sink: SecurityEventSink | None = None,
) -> StaffProfile:
    """Create a full staff employment record for an existing staff member of this school.

    ``job_title`` and ``category`` are descriptive only. Creating this row confers no ``platform.*``
    authority and no tenant permission: authority is the user's membership and role assignments
    (PRM-066, PRM-068, ADR-0013).
    """
    authorize_tenant(principal, STAFF_MANAGE_PROFILE, object_school_id=_school(), now=now)
    require_staff_plane(principal)
    if date_of_birth is not None or personal_phone.strip() != "":
        require_sensitive_staff_write(principal, now=now)
    _require_user(user_id)
    _require_staff_membership(user_id)
    if category not in StaffProfile.Category.values:
        raise ConflictError("unknown staff category")
    if department_id is not None:
        academics_services.require_live_department(department_id)
    with transaction.atomic():
        try:
            profile: StaffProfile = StaffProfile.objects.create(
                school_id=_school(),
                user_id=user_id,
                first_name=first_name.strip(),
                last_name=last_name.strip(),
                job_title=job_title.strip(),
                category=category,
                employee_number=employee_number.strip(),
                department_id=department_id,
                employment_status=employment_status.strip(),
                date_of_birth=date_of_birth,
                personal_phone=personal_phone.strip(),
            )
        except IntegrityError as exc:
            raise ConflictError(
                "the user already has a staff profile, or that employee number is taken"
            ) from exc
    _emit(
        events_sink,
        events.STAFF_PROFILE_CREATED,
        now=now,
        entity_id=profile.id,
        principal=principal,
    )
    return profile


def update_staff_record(
    principal: Principal,
    *,
    staff_profile_id: UUID,
    now: datetime,
    first_name: str | None = None,
    last_name: str | None = None,
    job_title: str | None = None,
    category: str | None = None,
    employee_number: str | None = None,
    employment_status: str | None = None,
    date_of_birth: date | None = None,
    personal_phone: str | None = None,
    department_id: UUID | None = None,
    clear_department: bool = False,
    events_sink: SecurityEventSink | None = None,
) -> StaffProfile:
    """Change a staff employment record. A job-title change changes no authority."""
    authorize_tenant(principal, STAFF_MANAGE_PROFILE, object_school_id=_school(), now=now)
    require_staff_plane(principal)
    if date_of_birth is not None or personal_phone is not None:
        require_sensitive_staff_write(principal, now=now)
    with transaction.atomic():
        profile = _find(StaffProfile, staff_profile_id)
        fields: list[str] = []
        if first_name is not None:
            profile.first_name = first_name.strip()
            fields.append("first_name")
        if last_name is not None:
            profile.last_name = last_name.strip()
            fields.append("last_name")
        if job_title is not None:
            profile.job_title = job_title.strip()
            fields.append("job_title")
        if category is not None:
            if category not in StaffProfile.Category.values:
                raise ConflictError("unknown staff category")
            profile.category = category
            fields.append("category")
        if employee_number is not None:
            profile.employee_number = employee_number.strip()
            fields.append("employee_number")
        if employment_status is not None:
            profile.employment_status = employment_status.strip()
            fields.append("employment_status")
        if date_of_birth is not None:
            profile.date_of_birth = date_of_birth
            fields.append("date_of_birth")
        if personal_phone is not None:
            profile.personal_phone = personal_phone.strip()
            fields.append("personal_phone")
        if clear_department:
            profile.department = None
            fields.append("department")
        elif department_id is not None:
            academics_services.require_live_department(department_id)
            profile.department_id = department_id
            fields.append("department")
        try:
            if fields:
                profile.save(update_fields=fields)
        except IntegrityError as exc:
            raise ConflictError("that employee number is already in use") from exc
    _emit(
        events_sink,
        events.STAFF_PROFILE_UPDATED,
        now=now,
        entity_id=profile.id,
        principal=principal,
    )
    return profile


# --------------------------------------------------------------------------------------------------
# PROMPT 10 - student bulk import and export
# --------------------------------------------------------------------------------------------------

_IMPORT_COLUMNS = ("admission_number", "first_name", "last_name", "date_of_birth")

# A single import is bounded, and exceeding the bound is a refusal rather than a partial import.
_MAX_IMPORT_ROWS = 5000


@dataclass(frozen=True, slots=True)
class ImportRowError:
    line: int
    message: str


@dataclass(frozen=True, slots=True)
class StudentImportPreview:
    """The result of validating a CSV without writing anything."""

    total: int
    valid: int
    errors: list[ImportRowError]
    rows: list[dict[str, str]]


def _parse_date(value: str) -> date:
    try:
        return date.fromisoformat(value.strip())
    except ValueError as exc:
        raise ConflictError("dates must be ISO-8601 (YYYY-MM-DD)") from exc


def _parse_student_csv(csv_text: str) -> tuple[list[dict[str, str]], list[ImportRowError]]:
    """Parse and validate a student CSV. Trusts no cell: every value is bounded and re-typed.

    Returns the valid rows (normalised) plus every error found, so a preview can report all problems at
    once. Nothing is written here, and a caller that writes must re-run this rather than reuse the rows.
    """
    errors: list[ImportRowError] = []
    rows: list[dict[str, str]] = []
    reader = csv.DictReader(io.StringIO(csv_text))
    header = [name.strip() for name in (reader.fieldnames or [])]
    missing = [name for name in _IMPORT_COLUMNS if name not in header]
    if missing:
        raise ConflictError(f"missing required columns: {', '.join(missing)}")
    seen: set[str] = set()
    for index, raw in enumerate(reader, start=2):
        values = {key: (value or "").strip() for key, value in raw.items() if key is not None}
        row_errors: list[str] = []
        admission_number = values.get("admission_number", "")
        first_name = values.get("first_name", "")
        last_name = values.get("last_name", "")
        if not admission_number:
            row_errors.append("admission_number is required")
        if not first_name:
            row_errors.append("first_name is required")
        if not last_name:
            row_errors.append("last_name is required")
        parsed: dict[str, str] = {}
        if admission_number:
            if admission_number in seen:
                row_errors.append("duplicate admission_number in file")
            seen.add(admission_number)
            parsed["admission_number"] = admission_number[:64]
        if first_name:
            parsed["first_name"] = first_name[:128]
        if last_name:
            parsed["last_name"] = last_name[:128]
        parsed["middle_name"] = values.get("middle_name", "")[:128]
        parsed["gender"] = values.get("gender", "")[:32]
        try:
            parsed["date_of_birth"] = _parse_date(values.get("date_of_birth", "")).isoformat()
        except ConflictError as exc:
            row_errors.append(str(exc))
        admission_date = values.get("admission_date", "")
        if admission_date:
            try:
                parsed["admission_date"] = _parse_date(admission_date).isoformat()
            except ConflictError as exc:
                row_errors.append(str(exc))
        if row_errors:
            errors.extend(ImportRowError(line=index, message=msg) for msg in row_errors)
        else:
            rows.append(parsed)
    if len(rows) + len(errors) > _MAX_IMPORT_ROWS:
        raise ConflictError("import exceeds the maximum number of rows")
    existing = set(
        Student.objects.filter(
            school_id=_school(),
            admission_number__in=[row["admission_number"] for row in rows],
        ).values_list("admission_number", flat=True)
    )
    for offset_index, row in enumerate(rows):
        if row["admission_number"] in existing:
            errors.append(
                ImportRowError(
                    line=offset_index + 2,
                    message="a student with that admission number already exists",
                )
            )
    return [row for row in rows if row["admission_number"] not in existing], errors


def preview_student_import(
    principal: Principal, *, csv_text: str, now: datetime
) -> StudentImportPreview:
    """Validate an upload and report every problem, without writing a single row."""
    authorize_tenant(principal, IMPORT_STUDENTS, object_school_id=_school(), now=now)
    rows, errors = _parse_student_csv(csv_text)
    return StudentImportPreview(
        total=len(rows) + len(errors), valid=len(rows), errors=errors, rows=rows
    )


def confirm_student_import(
    principal: Principal,
    *,
    csv_text: str,
    reason: str,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> int:
    """Import validated students in one transaction, or import nothing.

    The values are re-parsed and re-validated here rather than trusting the preview's rows, so a caller
    cannot present one file for validation and another for import. A typed reason is required, the whole
    batch commits or rolls back together, and the actor and count are emitted as import evidence.
    """
    authorize_tenant(principal, IMPORT_STUDENTS, object_school_id=_school(), now=now)
    reason = _require_reason(reason, "a typed reason is required to import students")
    rows, errors = _parse_student_csv(csv_text)
    if errors:
        raise ConflictError(f"{len(errors)} row(s) failed validation; nothing was imported")
    if not rows:
        raise ConflictError("no valid rows to import")
    with transaction.atomic():
        try:
            for row in rows:
                Student.objects.create(
                    school_id=_school(),
                    admission_number=row["admission_number"],
                    first_name=row["first_name"],
                    middle_name=row.get("middle_name", ""),
                    last_name=row["last_name"],
                    date_of_birth=date.fromisoformat(row["date_of_birth"]),
                    gender=row.get("gender", ""),
                    admission_date=(
                        date.fromisoformat(row["admission_date"])
                        if row.get("admission_date")
                        else None
                    ),
                )
        except IntegrityError as exc:
            raise ConflictError(
                "the import conflicted with existing records; nothing was imported"
            ) from exc
    _emit(
        events_sink,
        events.STUDENTS_IMPORTED,
        now=now,
        entity_id=None,
        principal=principal,
        reason=reason,
    )
    return len(rows)


def _csv_cell(value: str) -> str:
    """Neutralise one exported CSV cell against spreadsheet formula injection.

    A spreadsheet treats a cell whose first character is ``=``, ``+``, ``-``, ``@`` or a leading control
    character (tab/CR) as a formula, even when the field was quoted by ``csv.writer``. Prefixing a single
    apostrophe makes the cell inert text in Excel and LibreOffice. This is a serialisation-time
    transform only: the stored value is never mutated, and ordinary text is returned unchanged.
    """
    if value and value[0] in _CSV_FORMULA_PREFIXES:
        return "'" + value
    return value


def export_students_csv(
    principal: Principal,
    *,
    reason: str,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> str:
    """Export the school's students as CSV after step-up and a typed reason.

    The export is bounded and school-scoped. It returns ordinary student fields only: it never reaches
    across tenants, and a tombstoned student is excluded. A restricted-but-not-tombstoned student is
    still exported, because no accepted Prompt-10 decision excludes the ``RESTRICTED`` restriction state
    from an authorized export (ADR-0017 restriction blocks destruction, not authorized reads). The actor
    and count are emitted as security evidence because bulk export is how data leaves a building. Every
    cell passes through ``_csv_cell`` so a value that looks like a spreadsheet formula is neutralised.
    """
    authorize_tenant(principal, EXPORT_STUDENTS, object_school_id=_school(), now=now)
    reason = _require_reason(reason, "a typed reason is required to export students")
    queryset = Student.objects.exclude(restriction_state=RestrictionState.TOMBSTONED)
    if queryset.count() > _MAX_EXPORT:
        raise ConflictError("export is too large; narrow the selection before exporting")
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([_csv_cell(header) for header in _EXPORT_COLUMNS])
    for student in queryset.order_by("last_name", "first_name", "id"):
        writer.writerow(
            [
                _csv_cell(student.admission_number),
                _csv_cell(student.first_name),
                _csv_cell(student.middle_name),
                _csv_cell(student.last_name),
                _csv_cell(student.date_of_birth.isoformat()),
                _csv_cell(student.gender),
                _csv_cell(student.admission_date.isoformat() if student.admission_date else ""),
                _csv_cell(student.status),
            ]
        )
    _emit(
        events_sink,
        events.STUDENTS_EXPORTED,
        now=now,
        entity_id=None,
        principal=principal,
        reason=reason,
    )
    return buffer.getvalue()


# --- Attendance read contract (ARC-001 rule R2) --------------------------------------------------
#
# The attendance domain needs to know who is expected at school today - a roster, an active card's
# student, and the student behind a manual register line - but it may not reach into this domain's
# models (ARC-001 rule R2: a domain depends on another only through its services). These functions are
# that boundary. They return plain values, not model instances, so attendance never holds an enrollment
# row and cannot mutate one.
#
# They deliberately do not authorize. Authority for marking attendance is the attendance domain's own
# codenames, and the Secretary template the founder-directed slice ships holds the attendance
# operational codenames without ``enrollment.view_student_list``; a read here that demanded an
# enrollment codename would make the front-desk scanner unauthorized. The calling attendance service
# authorizes first and binds the school through ``require_tenant()``, and every query below runs through
# the tenant-scoped manager, so a foreign row still resolves to nothing. Do not call these from an
# interface layer: ARC-001 rule R5 keeps `api/` and `web/` off domain internals.


@dataclass(frozen=True, slots=True)
class AttendanceRosterEntry:
    """One expected student in the daily register, as the attendance domain needs to display them.

    ``restricted`` is a safe, reason-free indicator: a legitimately enrolled student whose
    ``restriction_state`` or ``status`` means ordinary marking must not proceed. The student stays in
    the roster because canonical active enrollment determines expected membership, but the attendance
    surface shows them as restricted rather than silently dropping them or leaking why.
    """

    student_id: UUID
    full_name: str
    admission_number: str
    class_name: str
    arm_name: str
    session_name: str
    restricted: bool


@dataclass(frozen=True, slots=True)
class AttendanceTarget:
    """A student resolved for marking, with the active enrollment the record will name."""

    student_id: UUID
    enrollment_id: UUID
    full_name: str
    class_name: str
    arm_name: str


def _full_name(student: Student) -> str:
    return " ".join(
        part for part in [student.first_name, student.middle_name, student.last_name] if part
    )


def _is_restricted(student: Student) -> bool:
    """Whether ordinary attendance marking is denied for this student by their restriction state.

    The single definition the attendance boundary uses for both the roster indicator and the marking
    refusal, so a student shown as restricted can never be marked by an ordinary operator, and vice
    versa. It carries no reason; the reason stays in the restriction lifecycle, not in attendance.
    """
    return bool(
        student.restriction_state != RestrictionState.ACTIVE
        or student.status != Student.Status.ACTIVE
    )


def _roster_entry(enrollment: Enrollment) -> AttendanceRosterEntry:
    arm = enrollment.arm
    student = enrollment.student
    return AttendanceRosterEntry(
        student_id=enrollment.student_id,
        full_name=_full_name(student),
        admission_number=student.admission_number,
        class_name=enrollment.school_class.name,
        arm_name=arm.name if arm is not None else "",
        session_name=enrollment.session.name,
        restricted=_is_restricted(student),
    )


def _current_enrollments(*, class_id: UUID | None = None) -> QuerySet[Enrollment]:
    """Active enrollments in the current session, tenant-scoped, ordered by student name.

    A tombstoned student is excluded: tombstoning is the platform's hard-delete substitute, and a
    tombstoned person must not appear on any roster. A merely ``restricted`` student stays, because
    canonical enrollment determines expected membership; their restriction surfaces as the
    ``restricted`` indicator and as a marking refusal, not as disappearance.
    """
    queryset = Enrollment.objects.filter(
        status=Enrollment.Status.ACTIVE, session__is_current=True
    ).select_related("student", "school_class", "arm", "session")
    queryset = queryset.exclude(student__restriction_state=RestrictionState.TOMBSTONED)
    if class_id is not None:
        queryset = queryset.filter(school_class_id=class_id)
    return queryset.order_by("student__last_name", "student__first_name", "student__id")


def attendance_roster(
    *, class_id: UUID | None = None, offset: int = 0, limit: int | None = None
) -> tuple[list[AttendanceRosterEntry], int]:
    """A bounded page of the expected roster, plus the total expected count.

    The caller has already authorized. ``total`` is the expected attendance denominator for the
    selected scope, so it is computed from the same queryset the page is taken from rather than from a
    second, differently-filtered query.
    """
    queryset = _current_enrollments(class_id=class_id)
    total = queryset.count()
    if limit is not None:
        queryset = queryset[offset : offset + limit]
    return [_roster_entry(enrollment) for enrollment in queryset], total


def attendance_expected_count(*, class_id: UUID | None = None) -> int:
    """How many students are expected, for the aggregate summary. The caller has authorized."""
    return int(_current_enrollments(class_id=class_id).count())


def attendance_current_placements() -> list[tuple[UUID, UUID]]:
    """``(student_id, enrollment_id)`` for every expected student, for register closure."""
    return list(_current_enrollments().values_list("student_id", "id"))


def _target_for(enrollment: Enrollment, student: Student) -> AttendanceTarget:
    arm = enrollment.arm
    return AttendanceTarget(
        student_id=student.id,
        enrollment_id=enrollment.id,
        full_name=_full_name(student),
        class_name=enrollment.school_class.name,
        arm_name=arm.name if arm is not None else "",
    )


def _active_enrollment_for(student_id: UUID) -> Enrollment | None:
    return cast(
        "Enrollment | None",
        Enrollment.objects.filter(
            student_id=student_id,
            status=Enrollment.Status.ACTIVE,
            session__is_current=True,
        )
        .select_related("student", "school_class", "arm")
        .first(),
    )


def attendance_target_for_card(card_public_id: str) -> AttendanceTarget:
    """Resolve an active card to its student and current placement inside the bound school.

    A malformed code, a card this school does not have, and a revoked card are all ``not-found``: the
    public id is opaque and a revoked card is not a valid credential. A card whose student is not
    active, or whose student carries a non-active restriction state, is ``forbidden`` rather than
    not-found, because the card exists but must not be used to mark that student present.
    """
    try:
        public_id = UUID(card_public_id)
    except (ValueError, TypeError, AttributeError):
        raise NotFoundError("not found") from None
    card = (
        StudentCard.objects.filter(public_id=public_id, status=StudentCard.Status.ACTIVE)
        .select_related("student")
        .first()
    )
    if card is None:
        raise NotFoundError("not found")
    student = card.student
    if _is_restricted(student):
        raise ForbiddenError("this student's card is not active")
    enrollment = _active_enrollment_for(student.id)
    if enrollment is None:
        raise ConflictError("this student has no active enrollment in the current session")
    return _target_for(enrollment, student)


def attendance_target_for_student(student_id: UUID) -> AttendanceTarget:
    """Resolve a manual register line to the student's current placement, or raise not-found.

    A restricted or inactive student is refused exactly as a restricted card is: a manual register
    line must not become a side channel around the restriction policy that the card path enforces.
    The refusal is ``forbidden`` rather than not-found because the student exists and is legitimately
    enrolled; the roster shows the safe ``restricted`` indicator instead of hiding them.
    """
    student = Student.objects.filter(id=student_id).first()
    if student is None:
        raise NotFoundError("not found")
    if _is_restricted(student):
        raise ForbiddenError("this student is restricted and cannot be marked here")
    enrollment = _active_enrollment_for(student.id)
    if enrollment is None:
        raise ConflictError("this student has no active enrollment in the current session")
    return _target_for(enrollment, student)
