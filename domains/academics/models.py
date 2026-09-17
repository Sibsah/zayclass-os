"""Canonical academic structure (ERD.md section 2, PROMPT 9).

The platform defines capabilities; the school defines its structure (CORE PRODUCT PRINCIPLE). Nothing
here names a class, phase, stream or subject: ``SchoolClass.name``, ``ClassArm.name``, ``Subject.name``,
``Subject.code`` and ``Department.name`` are tenant data a school writes for itself. There is no
enumerated class list and no progression rule stronger than the explicit ``ClassProgression`` edge,
because progression is not always ``order_index + 1``.

Historical correctness:

* ``SchoolClass`` deliberately has no authoritative "current class" column. A student's placement is the
  ``Enrollment`` row for a session (``domains.enrollment``), so changing a class never rewrites a past
  placement.
* ``SubjectClassAssignment`` is session-aware: a subject is offered to a class *in a session*, so the
  offering a historical enrollment refers to is never silently reinterpreted.
* ``TeacherAssignment`` and ``ClassTeacherAssignment`` are session-aware and are ended by setting
  ``revoked_at`` rather than by deleting the row, so past attribution survives.
* Configurable structure is never deleted. ``is_archived`` is the retire operation ADR-0017 requires in
  place of destruction, and the name-uniqueness constraints are partial on ``is_archived = false`` so a
  school may archive a structure and later introduce a new one with the same name.

``is_archived`` is an addition beyond the columns ERD.md section 2 lists. It is recorded as such: ERD.md
section 2 names the identity and relationship columns of each block, and ADR-0017's prohibition on
destruction requires a non-destructive lifecycle for configuration a school can retire. The field is the
smallest expression of that and is reported to the founder rather than treated as having been in the ERD.

Rows are tenant-owned: every table carries ``school_id`` (including ``Term`` and ``ClassArm``, whose
tenant key is denormalized rather than reached through their parent, matching ERD.md section 15) and is
row-level-secured by ``migrations.0002``.
"""

from __future__ import annotations

from typing import Any, ClassVar

from django.db import models  # type: ignore[import-untyped]
from django.db.models import Q  # type: ignore[import-untyped]

from platform_core.tenancy.models import TenantOwnedModel

# The partial condition shared by every name-uniqueness constraint on a retire-able structure: an
# archived row stays in the table as history and no longer reserves its name.
_LIVE = Q(is_archived=False)


class Department(TenantOwnedModel):
    """A school-defined academic department. ERD.md section 2, ``DEPARTMENT``."""

    name = models.CharField(max_length=255)
    is_archived = models.BooleanField(default=False)

    class Meta:
        db_table = "department"
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(
                fields=["school", "name"], condition=_LIVE, name="department_school_name_uniq"
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "id"], name="department_school_id_idx"),
        ]


class AcademicSession(TenantOwnedModel):
    """A school-defined academic session. Exactly one *live* session is current per school.

    ``is_current`` is a partial-unique property of the database (ERD.md section 15), so two concurrent
    "make current" operations cannot both win; the service also clears the previous current row inside
    the same transaction, but the index is what makes the invariant hold under concurrency.
    """

    name = models.CharField(max_length=255)
    starts_on = models.DateField()
    ends_on = models.DateField()
    is_current = models.BooleanField(default=False)
    is_archived = models.BooleanField(default=False)

    class Meta:
        db_table = "academic_session"
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(
                fields=["school", "name"],
                condition=_LIVE,
                name="academic_session_school_name_uniq",
            ),
            models.UniqueConstraint(
                fields=["school"],
                condition=Q(is_current=True, is_archived=False),
                name="academic_session_one_current_per_school",
            ),
            models.CheckConstraint(
                condition=Q(ends_on__gte=models.F("starts_on")),
                name="academic_session_dates_ordered",
            ),
            models.CheckConstraint(
                condition=~Q(is_current=True, is_archived=True),
                name="academic_session_current_is_not_archived",
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "id"], name="academic_session_school_id_idx"),
            models.Index(fields=["school", "is_current"], name="academic_session_current_idx"),
        ]


class Term(TenantOwnedModel):
    """A period within a session. Date ranges are non-overlapping inside a session.

    Non-overlap is enforced by a PostgreSQL exclusion constraint added in ``migrations.0005`` (ERD.md
    section 15); this model cannot express it through Django ``Meta`` because it needs a range operator
    and the ``btree_gist`` extension.
    """

    session = models.ForeignKey(AcademicSession, on_delete=models.PROTECT, related_name="terms")
    name = models.CharField(max_length=255)
    order_index = models.PositiveSmallIntegerField()
    starts_on = models.DateField()
    ends_on = models.DateField()
    is_archived = models.BooleanField(default=False)

    class Meta:
        db_table = "term"
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(
                fields=["school", "session", "name"],
                condition=_LIVE,
                name="term_school_session_name_uniq",
            ),
            models.UniqueConstraint(
                fields=["school", "session", "order_index"],
                condition=_LIVE,
                name="term_school_session_order_uniq",
            ),
            models.CheckConstraint(
                condition=Q(ends_on__gte=models.F("starts_on")), name="term_dates_ordered"
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "id"], name="term_school_id_idx"),
            models.Index(fields=["school", "session"], name="term_school_session_idx"),
        ]


class SchoolClass(TenantOwnedModel):
    """A configurable class a school defines for itself. ERD.md section 2, ``SCHOOL_CLASS``."""

    name = models.CharField(max_length=255)
    order_index = models.PositiveSmallIntegerField()
    department = models.ForeignKey(
        Department, null=True, blank=True, on_delete=models.PROTECT, related_name="classes"
    )
    is_archived = models.BooleanField(default=False)

    class Meta:
        db_table = "school_class"
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(
                fields=["school", "name"], condition=_LIVE, name="school_class_school_name_uniq"
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "id"], name="school_class_school_id_idx"),
            models.Index(fields=["school", "order_index"], name="school_class_school_order_idx"),
        ]


class ClassArm(TenantOwnedModel):
    """A stream/split of a class. ERD.md section 2, ``CLASS_ARM``."""

    school_class = models.ForeignKey(
        SchoolClass, on_delete=models.PROTECT, related_name="arms", db_column="class_id"
    )
    name = models.CharField(max_length=255)
    is_archived = models.BooleanField(default=False)

    class Meta:
        db_table = "class_arm"
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(
                fields=["school", "school_class", "name"],
                condition=_LIVE,
                name="class_arm_school_class_name_uniq",
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "id"], name="class_arm_school_id_idx"),
        ]


class ClassProgression(TenantOwnedModel):
    """An explicit progression edge from one class to the next. ERD.md section 2.

    ``to_class`` is nullable and means "graduating": a progression whose target is NULL ends the
    school's internal progression for that class rather than pointing at an invented terminal class.
    """

    from_class = models.ForeignKey(
        SchoolClass,
        on_delete=models.PROTECT,
        related_name="progressions",
        db_column="from_class_id",
    )
    to_class = models.ForeignKey(
        SchoolClass,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="incoming_progressions",
        db_column="to_class_id",
    )
    is_archived = models.BooleanField(default=False)

    class Meta:
        db_table = "class_progression"
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(
                fields=["school", "from_class"],
                condition=_LIVE,
                name="class_progression_school_from_uniq",
            ),
            models.CheckConstraint(
                condition=~Q(from_class=models.F("to_class")),
                name="class_progression_not_self",
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "id"], name="class_progression_school_idx"),
        ]


class Subject(TenantOwnedModel):
    """A school-defined subject. ERD.md section 2, ``SUBJECT``."""

    name = models.CharField(max_length=255)
    code = models.CharField(max_length=64)
    is_archived = models.BooleanField(default=False)

    class Meta:
        db_table = "subject"
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(
                fields=["school", "name"], condition=_LIVE, name="subject_school_name_uniq"
            ),
            models.UniqueConstraint(
                fields=["school", "code"], condition=_LIVE, name="subject_school_code_uniq"
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "id"], name="subject_school_id_idx"),
        ]


class SubjectClassAssignment(TenantOwnedModel):
    """A subject offered to a class (optionally a specific arm) in a session.

    ERD.md section 2 names ``assessment_scheme_version_id`` here. It is deliberately absent: an
    assessment scheme belongs to ``domains.assessment`` (PROMPT 11), and adding a nullable placeholder
    foreign key now would be an unimplemented module's column smuggled into this one. The column lands
    with the module that owns it, and this offering is the natural join point.

    ``arm`` may be NULL for "the whole class"; the uniqueness uses ``nulls_distinct=False`` so the
    whole-class offering is unique too (PostgreSQL would otherwise treat each NULL as distinct).
    """

    subject = models.ForeignKey(Subject, on_delete=models.PROTECT, related_name="class_assignments")
    school_class = models.ForeignKey(
        SchoolClass,
        on_delete=models.PROTECT,
        related_name="subject_assignments",
        db_column="class_id",
    )
    arm = models.ForeignKey(
        ClassArm,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="subject_assignments",
    )
    session = models.ForeignKey(
        AcademicSession, on_delete=models.PROTECT, related_name="subject_class_assignments"
    )
    is_archived = models.BooleanField(default=False)

    class Meta:
        db_table = "subject_class_assignment"
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(
                fields=["school", "subject", "school_class", "arm", "session"],
                condition=_LIVE,
                nulls_distinct=False,
                name="subject_class_assignment_uniq",
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "id"], name="sca_school_id_idx"),
            models.Index(fields=["school", "session"], name="sca_school_session_idx"),
            models.Index(
                fields=["school", "school_class", "session"], name="sca_school_class_session_idx"
            ),
        ]


class TeacherAssignment(TenantOwnedModel):
    """A staff member assigned to teach a subject offering, optionally in a term.

    ``revoked_at`` is the lifecycle: a revocation records when the assignment ended rather than deleting
    the row, so a past score entry keeps its attribution (ERD.md section 2). At most one *active*
    assignment exists per ``(staff, offering, term)``; a revoked assignment does not block a later one.

    ``staff`` references ``domains.enrollment.StaffProfile``. This is the foundation the teacher
    assignment needs and is not a Prompt-10 staff product surface.
    """

    staff = models.ForeignKey(
        "enrollment.StaffProfile", on_delete=models.PROTECT, related_name="teaching_assignments"
    )
    subject_class_assignment = models.ForeignKey(
        SubjectClassAssignment, on_delete=models.PROTECT, related_name="teacher_assignments"
    )
    term = models.ForeignKey(
        Term, null=True, blank=True, on_delete=models.PROTECT, related_name="teacher_assignments"
    )
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "teacher_assignment"
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(
                fields=["school", "staff", "subject_class_assignment", "term"],
                condition=Q(revoked_at__isnull=True),
                nulls_distinct=False,
                name="teacher_assignment_active_uniq",
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "id"], name="teacher_assignment_school_idx"),
            models.Index(fields=["school", "staff", "term"], name="teacher_assignment_staff_idx"),
            models.Index(
                fields=["school", "subject_class_assignment"],
                name="teacher_assign_offering_idx",
            ),
        ]


class ClassTeacherAssignment(TenantOwnedModel):
    """A staff member who supervises a class (optionally a specific arm) in a session.

    ERD.md section 2, ``CLASS_TEACHER_ASSIGNMENT``. This is deliberately separate from
    ``TeacherAssignment``: supervising a class is not teaching a subject, and conflating them would make
    "class teacher" imply subject authority it does not carry. Like a teaching assignment it is ended by
    ``revoked_at`` rather than deleted.
    """

    staff = models.ForeignKey(
        "enrollment.StaffProfile", on_delete=models.PROTECT, related_name="class_supervisions"
    )
    school_class = models.ForeignKey(
        SchoolClass,
        on_delete=models.PROTECT,
        related_name="class_teacher_assignments",
        db_column="class_id",
    )
    arm = models.ForeignKey(
        ClassArm,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="class_teacher_assignments",
    )
    session = models.ForeignKey(
        AcademicSession, on_delete=models.PROTECT, related_name="class_teacher_assignments"
    )
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "class_teacher_assignment"
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(
                fields=["school", "staff", "school_class", "arm", "session"],
                condition=Q(revoked_at__isnull=True),
                nulls_distinct=False,
                name="class_teacher_assignment_active_uniq",
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "id"], name="cta_school_id_idx"),
            models.Index(
                fields=["school", "school_class", "session"], name="cta_school_class_session_idx"
            ),
        ]
