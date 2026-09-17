"""Academics services: the school's own class, arm, subject, session, term and assignment structure.

Every function authorizes first, through ``policies.authorize_tenant``, and reads the school from
``require_tenant()``. No function accepts a school id: the tenant is server-derived, so a body or query
field can never name another school (CRITICAL SECURITY PRINCIPLE, TEN-009). Rows are reached through the
tenant-scoped manager, so a foreign object resolves to nothing rather than to another school's data.

Lifecycle rather than destruction. Configuration a school can retire is archived (``is_archived``) and the
name-uniqueness constraints are partial on live rows, so archiving a class frees its name without erasing
the history that references it (ADR-0017). An assignment is ended by setting ``revoked_at``. Nothing in
this module deletes a row, and nothing rewrites a historical reference: the session and class an
enrollment or an assignment names are only ever changed by creating a new row.

Domain invariants are enforced in the database as well as here - the one-current-session partial index,
the term non-overlap exclusion constraint, the active-assignment unique index - so two concurrent calls
cannot both commit a state the invariant forbids. Where the database refuses, this module translates the
``IntegrityError`` into the domain error rather than leaking a driver exception.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, TypeVar, cast
from uuid import UUID

from django.db import IntegrityError, transaction  # type: ignore[import-untyped]

from domains.academics import events
from domains.academics.events import SecurityEventSink
from domains.academics.models import (
    AcademicSession,
    ClassArm,
    ClassProgression,
    ClassTeacherAssignment,
    Department,
    SchoolClass,
    Subject,
    SubjectClassAssignment,
    TeacherAssignment,
    Term,
)
from domains.academics.policies import authorize_tenant
from platform_core.authorization.policies import Principal
from platform_core.common.errors import ConflictError, NotFoundError
from platform_core.tenancy.context import require_tenant

VIEW = "academics.view_structure"
MANAGE_SESSION_AND_TERM = "academics.manage_session_and_term"
MANAGE_CLASS = "academics.manage_class"
MANAGE_SUBJECT = "academics.manage_subject"
MANAGE_DEPARTMENT = "academics.manage_department"
ASSIGN_TEACHER = "academics.assign_teacher"

_Model = TypeVar("_Model", bound=Any)


@dataclass(frozen=True, slots=True)
class StructureOverview:
    """The live structure the configuration screen renders, in one read."""

    sessions: list[AcademicSession]
    departments: list[Department]
    classes: list[SchoolClass]
    arms: list[ClassArm]
    subjects: list[Subject]
    progressions: list[ClassProgression]


def _school() -> UUID:
    return cast("UUID", require_tenant().school_id)


def _actor(principal: Principal) -> UUID | None:
    return principal.user.id if principal.user is not None else None


def _find(model: type[_Model], entity_id: UUID) -> _Model:
    obj = model.objects.filter(id=entity_id).first()
    if obj is None:
        raise NotFoundError("not found")
    return cast("_Model", obj)


def _live(model: type[_Model], entity_id: UUID) -> _Model:
    """A non-archived row, for a reference that must point at live configuration."""
    obj = model.objects.filter(id=entity_id, is_archived=False).first()
    if obj is None:
        raise NotFoundError("not found")
    return cast("_Model", obj)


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


def _ordered_dates(starts_on: date, ends_on: date) -> None:
    if ends_on < starts_on:
        raise ConflictError("end date precedes start date")


# --------------------------------------------------------------------------------------------------
# Reads
# --------------------------------------------------------------------------------------------------


def overview(principal: Principal, *, now: datetime) -> StructureOverview:
    """Read the school's live structure. Authorized by the ordinary read codename."""
    school_id = _school()
    authorize_tenant(principal, VIEW, object_school_id=school_id, now=now)
    return StructureOverview(
        sessions=list(AcademicSession.objects.filter(is_archived=False).order_by("starts_on")),
        departments=list(Department.objects.filter(is_archived=False).order_by("name")),
        classes=list(SchoolClass.objects.filter(is_archived=False).order_by("order_index", "name")),
        arms=list(ClassArm.objects.filter(is_archived=False).order_by("name")),
        subjects=list(Subject.objects.filter(is_archived=False).order_by("name")),
        progressions=list(
            ClassProgression.objects.filter(is_archived=False).select_related(
                "from_class", "to_class"
            )
        ),
    )


def list_terms(principal: Principal, *, session_id: UUID, now: datetime) -> list[Term]:
    authorize_tenant(principal, VIEW, object_school_id=_school(), now=now)
    _find(AcademicSession, session_id)
    return list(Term.objects.filter(session_id=session_id).order_by("order_index"))


def list_offerings(
    principal: Principal, *, session_id: UUID | None, now: datetime
) -> list[SubjectClassAssignment]:
    authorize_tenant(principal, VIEW, object_school_id=_school(), now=now)
    queryset = SubjectClassAssignment.objects.filter(is_archived=False)
    if session_id is not None:
        queryset = queryset.filter(session_id=session_id)
    return list(queryset.select_related("subject", "school_class", "arm", "session"))


def list_teacher_assignments(
    principal: Principal, *, session_id: UUID | None, now: datetime
) -> list[TeacherAssignment]:
    authorize_tenant(principal, VIEW, object_school_id=_school(), now=now)
    queryset = TeacherAssignment.objects.filter(revoked_at__isnull=True)
    if session_id is not None:
        queryset = queryset.filter(subject_class_assignment__session_id=session_id)
    return list(queryset.select_related("staff", "subject_class_assignment", "term"))


def list_class_teacher_assignments(
    principal: Principal, *, session_id: UUID | None, now: datetime
) -> list[ClassTeacherAssignment]:
    authorize_tenant(principal, VIEW, object_school_id=_school(), now=now)
    queryset = ClassTeacherAssignment.objects.filter(revoked_at__isnull=True)
    if session_id is not None:
        queryset = queryset.filter(session_id=session_id)
    return list(queryset.select_related("staff", "school_class", "arm", "session"))


# --------------------------------------------------------------------------------------------------
# Cross-domain integrity helpers
#
# `enrollment` holds foreign keys into this domain's tables (01-MODULE-BOUNDARIES.md section 12 makes
# both foundation domains), and rule R2 forbids it importing these models. These are the public service
# names it calls instead. They are not user-facing operations: the calling service has already
# authorized the actor and derived the tenant, and each reads through the tenant-scoped manager so it
# cannot resolve another school's row.
# --------------------------------------------------------------------------------------------------


def require_live_session(session_id: UUID) -> None:
    """Assert a session exists and is not archived."""
    _live(AcademicSession, session_id)


def require_live_department(department_id: UUID) -> None:
    """Assert a department exists and is not archived."""
    _live(Department, department_id)


def require_placement_targets(*, session_id: UUID, class_id: UUID, arm_id: UUID | None) -> None:
    """Assert a placement reference is live and internally consistent.

    The session and class must be live and the arm, when supplied, must belong to the class. A retired
    (archived) row is treated as absent, so new placements cannot name spent configuration.
    """
    _live(AcademicSession, session_id)
    school_class = _live(SchoolClass, class_id)
    if arm_id is not None:
        arm = _live(ClassArm, arm_id)
        if arm.school_class_id != school_class.id:
            raise ConflictError("the arm does not belong to the class")


def resolve_progression_target(*, from_class_id: UUID) -> UUID | None:
    """The target class id of a class's live progression edge, or None when it graduates.

    None means either that no live edge exists or that the edge's target is null; the caller decides
    whether that is "supply a target" or "record graduation".
    """
    progression: ClassProgression | None = ClassProgression.objects.filter(
        from_class_id=from_class_id, is_archived=False
    ).first()
    if progression is None:
        return None
    return cast("UUID | None", progression.to_class_id)


# --------------------------------------------------------------------------------------------------
# Departments
# --------------------------------------------------------------------------------------------------


def create_department(
    principal: Principal, *, name: str, now: datetime, events_sink: SecurityEventSink | None = None
) -> Department:
    authorize_tenant(principal, MANAGE_DEPARTMENT, object_school_id=_school(), now=now)
    with transaction.atomic():
        try:
            department: Department = Department.objects.create(
                school_id=_school(), name=name.strip()
            )
        except IntegrityError as exc:
            raise ConflictError("a department with that name already exists") from exc
    _emit(
        events_sink,
        events.DEPARTMENT_CREATED,
        now=now,
        entity_id=department.id,
        principal=principal,
    )
    return department


def update_department(
    principal: Principal,
    *,
    department_id: UUID,
    name: str,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> Department:
    authorize_tenant(principal, MANAGE_DEPARTMENT, object_school_id=_school(), now=now)
    with transaction.atomic():
        department = _find(Department, department_id)
        department.name = name.strip()
        try:
            department.save(update_fields=["name"])
        except IntegrityError as exc:
            raise ConflictError("a department with that name already exists") from exc
    _emit(
        events_sink,
        events.DEPARTMENT_UPDATED,
        now=now,
        entity_id=department.id,
        principal=principal,
    )
    return department


def archive_department(
    principal: Principal,
    *,
    department_id: UUID,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> Department:
    authorize_tenant(principal, MANAGE_DEPARTMENT, object_school_id=_school(), now=now)
    with transaction.atomic():
        department = _find(Department, department_id)
        department.is_archived = True
        department.save(update_fields=["is_archived"])
    _emit(
        events_sink,
        events.DEPARTMENT_ARCHIVED,
        now=now,
        entity_id=department.id,
        principal=principal,
    )
    return department


# --------------------------------------------------------------------------------------------------
# Sessions
# --------------------------------------------------------------------------------------------------


def create_session(
    principal: Principal,
    *,
    name: str,
    starts_on: date,
    ends_on: date,
    is_current: bool = False,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> AcademicSession:
    authorize_tenant(principal, MANAGE_SESSION_AND_TERM, object_school_id=_school(), now=now)
    _ordered_dates(starts_on, ends_on)
    with transaction.atomic():
        if is_current:
            AcademicSession.objects.select_for_update().filter(is_current=True).update(
                is_current=False
            )
        try:
            session: AcademicSession = AcademicSession.objects.create(
                school_id=_school(),
                name=name.strip(),
                starts_on=starts_on,
                ends_on=ends_on,
                is_current=is_current,
            )
        except IntegrityError as exc:
            raise ConflictError("the session conflicts with an existing session") from exc
    _emit(events_sink, events.SESSION_CREATED, now=now, entity_id=session.id, principal=principal)
    return session


def update_session(
    principal: Principal,
    *,
    session_id: UUID,
    name: str | None = None,
    starts_on: date | None = None,
    ends_on: date | None = None,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> AcademicSession:
    authorize_tenant(principal, MANAGE_SESSION_AND_TERM, object_school_id=_school(), now=now)
    with transaction.atomic():
        session = _find(AcademicSession, session_id)
        fields: list[str] = []
        if name is not None:
            session.name = name.strip()
            fields.append("name")
        if starts_on is not None:
            session.starts_on = starts_on
            fields.append("starts_on")
        if ends_on is not None:
            session.ends_on = ends_on
            fields.append("ends_on")
        _ordered_dates(session.starts_on, session.ends_on)
        try:
            session.save(update_fields=fields)
        except IntegrityError as exc:
            raise ConflictError("the session conflicts with an existing session") from exc
    _emit(events_sink, events.SESSION_UPDATED, now=now, entity_id=session.id, principal=principal)
    return session


def set_current_session(
    principal: Principal,
    *,
    session_id: UUID,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> AcademicSession:
    """Make one live session current, clearing the previous one in the same transaction.

    The partial unique index is the real guarantee: two concurrent calls cannot both commit a current
    session because the second violates the index. Clearing first keeps the common path from tripping it.
    """
    authorize_tenant(principal, MANAGE_SESSION_AND_TERM, object_school_id=_school(), now=now)
    with transaction.atomic():
        session = _find(AcademicSession, session_id)
        if session.is_archived:
            raise ConflictError("an archived session cannot be made current")
        AcademicSession.objects.select_for_update().filter(is_current=True).exclude(
            id=session.id
        ).update(is_current=False)
        session.is_current = True
        try:
            session.save(update_fields=["is_current"])
        except IntegrityError as exc:
            raise ConflictError("another session is already current") from exc
    _emit(
        events_sink,
        events.SESSION_CURRENT_CHANGED,
        now=now,
        entity_id=session.id,
        principal=principal,
    )
    return session


def archive_session(
    principal: Principal,
    *,
    session_id: UUID,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> AcademicSession:
    authorize_tenant(principal, MANAGE_SESSION_AND_TERM, object_school_id=_school(), now=now)
    with transaction.atomic():
        session = _find(AcademicSession, session_id)
        if session.is_current:
            raise ConflictError("clear the current marker before archiving a session")
        session.is_archived = True
        session.save(update_fields=["is_archived"])
    _emit(events_sink, events.SESSION_ARCHIVED, now=now, entity_id=session.id, principal=principal)
    return session


# --------------------------------------------------------------------------------------------------
# Terms
# --------------------------------------------------------------------------------------------------


def create_term(
    principal: Principal,
    *,
    session_id: UUID,
    name: str,
    order_index: int,
    starts_on: date,
    ends_on: date,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> Term:
    authorize_tenant(principal, MANAGE_SESSION_AND_TERM, object_school_id=_school(), now=now)
    _ordered_dates(starts_on, ends_on)
    session = _live(AcademicSession, session_id)
    with transaction.atomic():
        try:
            term: Term = Term.objects.create(
                school_id=_school(),
                session=session,
                name=name.strip(),
                order_index=order_index,
                starts_on=starts_on,
                ends_on=ends_on,
            )
        except IntegrityError as exc:
            raise ConflictError("the term overlaps another term or repeats an index") from exc
    _emit(events_sink, events.TERM_CREATED, now=now, entity_id=term.id, principal=principal)
    return term


def update_term(
    principal: Principal,
    *,
    term_id: UUID,
    name: str | None = None,
    order_index: int | None = None,
    starts_on: date | None = None,
    ends_on: date | None = None,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> Term:
    authorize_tenant(principal, MANAGE_SESSION_AND_TERM, object_school_id=_school(), now=now)
    with transaction.atomic():
        term = _find(Term, term_id)
        fields: list[str] = []
        if name is not None:
            term.name = name.strip()
            fields.append("name")
        if order_index is not None:
            term.order_index = order_index
            fields.append("order_index")
        if starts_on is not None:
            term.starts_on = starts_on
            fields.append("starts_on")
        if ends_on is not None:
            term.ends_on = ends_on
            fields.append("ends_on")
        _ordered_dates(term.starts_on, term.ends_on)
        try:
            term.save(update_fields=fields)
        except IntegrityError as exc:
            raise ConflictError("the term overlaps another term or repeats an index") from exc
    _emit(events_sink, events.TERM_UPDATED, now=now, entity_id=term.id, principal=principal)
    return term


def archive_term(
    principal: Principal,
    *,
    term_id: UUID,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> Term:
    authorize_tenant(principal, MANAGE_SESSION_AND_TERM, object_school_id=_school(), now=now)
    with transaction.atomic():
        term = _find(Term, term_id)
        term.is_archived = True
        term.save(update_fields=["is_archived"])
    _emit(events_sink, events.TERM_ARCHIVED, now=now, entity_id=term.id, principal=principal)
    return term


# --------------------------------------------------------------------------------------------------
# Classes, arms and progression
# --------------------------------------------------------------------------------------------------


def create_class(
    principal: Principal,
    *,
    name: str,
    order_index: int,
    department_id: UUID | None,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> SchoolClass:
    authorize_tenant(principal, MANAGE_CLASS, object_school_id=_school(), now=now)
    department = _live(Department, department_id) if department_id is not None else None
    with transaction.atomic():
        try:
            school_class: SchoolClass = SchoolClass.objects.create(
                school_id=_school(),
                name=name.strip(),
                order_index=order_index,
                department=department,
            )
        except IntegrityError as exc:
            raise ConflictError("a class with that name already exists") from exc
    _emit(
        events_sink, events.CLASS_CREATED, now=now, entity_id=school_class.id, principal=principal
    )
    return school_class


def update_class(
    principal: Principal,
    *,
    class_id: UUID,
    name: str | None = None,
    order_index: int | None = None,
    department_id: UUID | None = None,
    clear_department: bool = False,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> SchoolClass:
    authorize_tenant(principal, MANAGE_CLASS, object_school_id=_school(), now=now)
    with transaction.atomic():
        school_class = _find(SchoolClass, class_id)
        fields: list[str] = []
        if name is not None:
            school_class.name = name.strip()
            fields.append("name")
        if order_index is not None:
            school_class.order_index = order_index
            fields.append("order_index")
        if clear_department:
            school_class.department = None
            fields.append("department")
        elif department_id is not None:
            school_class.department = _live(Department, department_id)
            fields.append("department")
        try:
            school_class.save(update_fields=fields)
        except IntegrityError as exc:
            raise ConflictError("a class with that name already exists") from exc
    _emit(
        events_sink, events.CLASS_UPDATED, now=now, entity_id=school_class.id, principal=principal
    )
    return school_class


def archive_class(
    principal: Principal,
    *,
    class_id: UUID,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> SchoolClass:
    authorize_tenant(principal, MANAGE_CLASS, object_school_id=_school(), now=now)
    with transaction.atomic():
        school_class = _find(SchoolClass, class_id)
        school_class.is_archived = True
        school_class.save(update_fields=["is_archived"])
    _emit(
        events_sink, events.CLASS_ARCHIVED, now=now, entity_id=school_class.id, principal=principal
    )
    return school_class


def create_arm(
    principal: Principal,
    *,
    class_id: UUID,
    name: str,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> ClassArm:
    authorize_tenant(principal, MANAGE_CLASS, object_school_id=_school(), now=now)
    school_class = _live(SchoolClass, class_id)
    with transaction.atomic():
        try:
            arm: ClassArm = ClassArm.objects.create(
                school_id=_school(), school_class=school_class, name=name.strip()
            )
        except IntegrityError as exc:
            raise ConflictError("an arm with that name already exists for the class") from exc
    _emit(events_sink, events.ARM_CREATED, now=now, entity_id=arm.id, principal=principal)
    return arm


def update_arm(
    principal: Principal,
    *,
    arm_id: UUID,
    name: str,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> ClassArm:
    authorize_tenant(principal, MANAGE_CLASS, object_school_id=_school(), now=now)
    with transaction.atomic():
        arm = _find(ClassArm, arm_id)
        arm.name = name.strip()
        try:
            arm.save(update_fields=["name"])
        except IntegrityError as exc:
            raise ConflictError("an arm with that name already exists for the class") from exc
    _emit(events_sink, events.ARM_UPDATED, now=now, entity_id=arm.id, principal=principal)
    return arm


def archive_arm(
    principal: Principal,
    *,
    arm_id: UUID,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> ClassArm:
    authorize_tenant(principal, MANAGE_CLASS, object_school_id=_school(), now=now)
    with transaction.atomic():
        arm = _find(ClassArm, arm_id)
        arm.is_archived = True
        arm.save(update_fields=["is_archived"])
    _emit(events_sink, events.ARM_ARCHIVED, now=now, entity_id=arm.id, principal=principal)
    return arm


def create_progression(
    principal: Principal,
    *,
    from_class_id: UUID,
    to_class_id: UUID | None,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> ClassProgression:
    """Create a progression edge. A null target means the class graduates."""
    authorize_tenant(principal, MANAGE_CLASS, object_school_id=_school(), now=now)
    from_class = _live(SchoolClass, from_class_id)
    to_class = _live(SchoolClass, to_class_id) if to_class_id is not None else None
    if to_class is not None and to_class.id == from_class.id:
        raise ConflictError("a class cannot progress to itself")
    with transaction.atomic():
        try:
            progression: ClassProgression = ClassProgression.objects.create(
                school_id=_school(), from_class=from_class, to_class=to_class
            )
        except IntegrityError as exc:
            raise ConflictError("that class already has a progression") from exc
    _emit(
        events_sink,
        events.PROGRESSION_CREATED,
        now=now,
        entity_id=progression.id,
        principal=principal,
    )
    return progression


def update_progression(
    principal: Principal,
    *,
    progression_id: UUID,
    to_class_id: UUID | None,
    clear_target: bool = False,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> ClassProgression:
    authorize_tenant(principal, MANAGE_CLASS, object_school_id=_school(), now=now)
    with transaction.atomic():
        progression = _find(ClassProgression, progression_id)
        if clear_target:
            progression.to_class = None
        elif to_class_id is not None:
            target = _live(SchoolClass, to_class_id)
            if target.id == progression.from_class_id:
                raise ConflictError("a class cannot progress to itself")
            progression.to_class = target
        try:
            progression.save(update_fields=["to_class"])
        except IntegrityError as exc:
            raise ConflictError("that progression is invalid") from exc
    _emit(
        events_sink,
        events.PROGRESSION_UPDATED,
        now=now,
        entity_id=progression.id,
        principal=principal,
    )
    return progression


def archive_progression(
    principal: Principal,
    *,
    progression_id: UUID,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> ClassProgression:
    authorize_tenant(principal, MANAGE_CLASS, object_school_id=_school(), now=now)
    with transaction.atomic():
        progression = _find(ClassProgression, progression_id)
        progression.is_archived = True
        progression.save(update_fields=["is_archived"])
    _emit(
        events_sink,
        events.PROGRESSION_ARCHIVED,
        now=now,
        entity_id=progression.id,
        principal=principal,
    )
    return progression


# --------------------------------------------------------------------------------------------------
# Subjects and offerings
# --------------------------------------------------------------------------------------------------


def create_subject(
    principal: Principal,
    *,
    name: str,
    code: str,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> Subject:
    authorize_tenant(principal, MANAGE_SUBJECT, object_school_id=_school(), now=now)
    with transaction.atomic():
        try:
            subject: Subject = Subject.objects.create(
                school_id=_school(), name=name.strip(), code=code.strip()
            )
        except IntegrityError as exc:
            raise ConflictError("a subject with that name or code already exists") from exc
    _emit(events_sink, events.SUBJECT_CREATED, now=now, entity_id=subject.id, principal=principal)
    return subject


def update_subject(
    principal: Principal,
    *,
    subject_id: UUID,
    name: str | None = None,
    code: str | None = None,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> Subject:
    authorize_tenant(principal, MANAGE_SUBJECT, object_school_id=_school(), now=now)
    with transaction.atomic():
        subject = _find(Subject, subject_id)
        fields: list[str] = []
        if name is not None:
            subject.name = name.strip()
            fields.append("name")
        if code is not None:
            subject.code = code.strip()
            fields.append("code")
        try:
            subject.save(update_fields=fields)
        except IntegrityError as exc:
            raise ConflictError("a subject with that name or code already exists") from exc
    _emit(events_sink, events.SUBJECT_UPDATED, now=now, entity_id=subject.id, principal=principal)
    return subject


def archive_subject(
    principal: Principal,
    *,
    subject_id: UUID,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> Subject:
    authorize_tenant(principal, MANAGE_SUBJECT, object_school_id=_school(), now=now)
    with transaction.atomic():
        subject = _find(Subject, subject_id)
        subject.is_archived = True
        subject.save(update_fields=["is_archived"])
    _emit(events_sink, events.SUBJECT_ARCHIVED, now=now, entity_id=subject.id, principal=principal)
    return subject


def create_offering(
    principal: Principal,
    *,
    subject_id: UUID,
    class_id: UUID,
    arm_id: UUID | None,
    session_id: UUID,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> SubjectClassAssignment:
    """Offer a subject to a class (optionally one arm) in a session."""
    authorize_tenant(principal, MANAGE_SUBJECT, object_school_id=_school(), now=now)
    subject = _live(Subject, subject_id)
    school_class = _live(SchoolClass, class_id)
    session = _live(AcademicSession, session_id)
    arm = _live(ClassArm, arm_id) if arm_id is not None else None
    if arm is not None and arm.school_class_id != school_class.id:
        raise ConflictError("the arm does not belong to the class")
    with transaction.atomic():
        try:
            offering: SubjectClassAssignment = SubjectClassAssignment.objects.create(
                school_id=_school(),
                subject=subject,
                school_class=school_class,
                arm=arm,
                session=session,
            )
        except IntegrityError as exc:
            raise ConflictError("that offering already exists") from exc
    _emit(events_sink, events.OFFERING_CREATED, now=now, entity_id=offering.id, principal=principal)
    return offering


def archive_offering(
    principal: Principal,
    *,
    offering_id: UUID,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> SubjectClassAssignment:
    authorize_tenant(principal, MANAGE_SUBJECT, object_school_id=_school(), now=now)
    with transaction.atomic():
        offering = _find(SubjectClassAssignment, offering_id)
        offering.is_archived = True
        offering.save(update_fields=["is_archived"])
    _emit(
        events_sink, events.OFFERING_ARCHIVED, now=now, entity_id=offering.id, principal=principal
    )
    return offering


# --------------------------------------------------------------------------------------------------
# Teacher and class-teacher assignments
# --------------------------------------------------------------------------------------------------


def assign_teacher(
    principal: Principal,
    *,
    staff_id: UUID,
    offering_id: UUID,
    term_id: UUID | None,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> TeacherAssignment:
    """Assign a staff member to teach an offering, optionally within one term.

    The staff record belongs to ``enrollment``; this domain holds a foreign key to it and sets the id
    directly, because R2 forbids importing another domain's model. Same-school correctness is a database
    guarantee, not a convention: ``teacher_assignment_staff_tenant_fkey`` references
    ``staff_profile(school_id, id)``, so a staff id from another school cannot be assigned (ADR-0003).
    """
    authorize_tenant(principal, ASSIGN_TEACHER, object_school_id=_school(), now=now)
    offering = _find(SubjectClassAssignment, offering_id)
    if offering.is_archived:
        raise ConflictError("the offering is archived")
    term = _find(Term, term_id) if term_id is not None else None
    if term is not None and term.session_id != offering.session_id:
        raise ConflictError("the term does not belong to the offering's session")
    with transaction.atomic():
        try:
            assignment: TeacherAssignment = TeacherAssignment.objects.create(
                school_id=_school(),
                staff_id=staff_id,
                subject_class_assignment=offering,
                term=term,
            )
        except IntegrityError as exc:
            raise ConflictError(
                "the staff member is not assignable in this school or the assignment already exists"
            ) from exc
    _emit(
        events_sink, events.TEACHER_ASSIGNED, now=now, entity_id=assignment.id, principal=principal
    )
    return assignment


def revoke_teacher_assignment(
    principal: Principal,
    *,
    assignment_id: UUID,
    reason: str,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> TeacherAssignment:
    """End an assignment by recording when it ended; the row and its attribution remain."""
    authorize_tenant(principal, ASSIGN_TEACHER, object_school_id=_school(), now=now)
    with transaction.atomic():
        assignment = _find(TeacherAssignment, assignment_id)
        if assignment.revoked_at is None:
            assignment.revoked_at = now
            assignment.save(update_fields=["revoked_at"])
    _emit(
        events_sink,
        events.TEACHER_ASSIGNMENT_REVOKED,
        now=now,
        entity_id=assignment.id,
        principal=principal,
        reason=reason,
    )
    return assignment


def assign_class_teacher(
    principal: Principal,
    *,
    staff_id: UUID,
    class_id: UUID,
    arm_id: UUID | None,
    session_id: UUID,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> ClassTeacherAssignment:
    """Assign a staff member to supervise a class (optionally one arm) in a session.

    Like ``assign_teacher``, the staff id is set directly and same-school correctness is the composite
    foreign key's job (ADR-0003, R2).
    """
    authorize_tenant(principal, ASSIGN_TEACHER, object_school_id=_school(), now=now)
    school_class = _live(SchoolClass, class_id)
    session = _live(AcademicSession, session_id)
    arm = _live(ClassArm, arm_id) if arm_id is not None else None
    if arm is not None and arm.school_class_id != school_class.id:
        raise ConflictError("the arm does not belong to the class")
    with transaction.atomic():
        try:
            assignment: ClassTeacherAssignment = ClassTeacherAssignment.objects.create(
                school_id=_school(),
                staff_id=staff_id,
                school_class=school_class,
                arm=arm,
                session=session,
            )
        except IntegrityError as exc:
            raise ConflictError(
                "the staff member is not assignable in this school or that supervision already exists"
            ) from exc
    _emit(
        events_sink,
        events.CLASS_TEACHER_ASSIGNED,
        now=now,
        entity_id=assignment.id,
        principal=principal,
    )
    return assignment


def revoke_class_teacher_assignment(
    principal: Principal,
    *,
    assignment_id: UUID,
    reason: str,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> ClassTeacherAssignment:
    authorize_tenant(principal, ASSIGN_TEACHER, object_school_id=_school(), now=now)
    with transaction.atomic():
        assignment = _find(ClassTeacherAssignment, assignment_id)
        if assignment.revoked_at is None:
            assignment.revoked_at = now
            assignment.save(update_fields=["revoked_at"])
    _emit(
        events_sink,
        events.CLASS_TEACHER_ASSIGNMENT_REVOKED,
        now=now,
        entity_id=assignment.id,
        principal=principal,
        reason=reason,
    )
    return assignment
