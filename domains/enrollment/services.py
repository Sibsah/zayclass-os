"""Enrollment services: the minimum People and Enrollment foundation PROMPT 9 needs.

Every function authorizes first, through ``policies.authorize_tenant``, and reads the school from
``require_tenant()``. No function accepts a school id: the tenant is server-derived, so a body or query
field can never name another school (CRITICAL SECURITY PRINCIPLE, TEN-009). Rows are reached through the
tenant-scoped manager, so a foreign object resolves to nothing rather than to another school's data.

This module is deliberately the *foundation* rather than the PROMPT 10 product surface: it exists so
``academics.TeacherAssignment`` can reference a real ``StaffProfile``, so a student placement is a row in
``Enrollment`` rather than a writable class column, and so parent-to-child isolation (PRM-019) is decided
against real relationship data. Admissions, the parent portal, staff/HR management, health, safeguarding
and documents belong to their own modules and their codenames are not invented here.

Lifecycle rather than destruction (ADR-0017). A relationship ends by ``is_active = False``; a student is
withdrawn by recording the outcome on the enrollment; a promotion writes a *new* enrollment and marks the
old one. No function deletes a row, and no function rewrites the session, class or arm a historical
enrollment names.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, TypeVar, cast
from uuid import UUID

from django.db import IntegrityError, transaction  # type: ignore[import-untyped]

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
)
from domains.enrollment.policies import authorize_tenant, require_staff_plane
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
    obj = model.objects.filter(id=entity_id).first()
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
                last_name=last_name.strip(),
                date_of_birth=date_of_birth,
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
    last_name: str | None = None,
    date_of_birth: date | None = None,
    status: str | None = None,
    events_sink: SecurityEventSink | None = None,
) -> Student:
    authorize_tenant(principal, EDIT_STUDENT, object_school_id=_school(), now=now)
    with transaction.atomic():
        student = _find(Student, student_id)
        fields: list[str] = []
        if first_name is not None:
            student.first_name = first_name.strip()
            fields.append("first_name")
        if last_name is not None:
            student.last_name = last_name.strip()
            fields.append("last_name")
        if date_of_birth is not None:
            student.date_of_birth = date_of_birth
            fields.append("date_of_birth")
        if status is not None:
            if status not in Student.Status.values:
                raise ConflictError("unknown student status")
            student.status = status
            fields.append("status")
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
            link.save(update_fields=["is_active", "is_primary_contact"])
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
