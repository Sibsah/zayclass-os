"""The minimum People and Enrollment foundation PROMPT 9 needs (ERD.md section 3).

This module is deliberately narrow. PROMPT 10 owns the Students, Guardians and Staff product surface
(admissions, parent portal, staff/HR management, documents, import/export). What is here is the
canonical persistence those modules build on, pulled forward only because PROMPT 9's Student Enrollment
and Teacher Assignment cannot be real, historically correct or security-testable without it:

* ``Student`` and ``Guardian``/``GuardianRelationship`` are canonical because parent-to-child isolation
  (PRM-019) and the "multiple guardians per student" relationship have to be modelled where the data
  lives, not faked inside ``academics``.
* ``StaffProfile`` is the canonical employment record a ``TeacherAssignment`` references. It is a
  *tenant* principal record: its ``user_id`` must resolve to a ``User`` holding a staff
  ``SchoolMembership`` in the same school, enforced by a composite database foreign key (PRM-068), and
  no column references a control-plane table (ADR-0016).
* ``Enrollment`` is the historical placement of a student in a session. It replaces any writable
  "current class" field: a promotion creates a new row and marks the old one, so history is never
  rewritten (ERD.md section 3, ACADEMIC DATA MODEL).
* ``PromotionRecord`` is the decision record the promotion workflow writes. The ERD does not yet declare
  it as a block; the TENANT_ISOLATION_TEST_REGISTER.md section 8 names "promotion record" as an
  ``enrollment`` resource, so it is implemented and the ERD omission is recorded for correction rather
  than left unimplemented.

``restriction_state`` is denormalized onto the three person entities, defaulting to ``active`` (ERD.md
section 3). The full ADR-0017 restriction/tombstone lifecycle is deliberately *not* implemented here;
see ``docs/architecture/13-CONTRADICTIONS-AND-ASSUMPTIONS.md`` and the PROMPT 9 report for the recorded
future obligation.
"""

from __future__ import annotations

from typing import Any, ClassVar

from django.db import models  # type: ignore[import-untyped]
from django.db.models import Q  # type: ignore[import-untyped]

from platform_core.tenancy.models import TenantOwnedModel


class RestrictionState(models.TextChoices):  # type: ignore[misc]
    """ERD.md sections 3 and 12. The lifecycle lives in ``SUBJECT_RESTRICTION`` when that lands."""

    ACTIVE = "active"
    RESTRICTED = "restricted"
    TOMBSTONED = "tombstoned"


class Student(TenantOwnedModel):
    """A student in one school. ERD.md section 3, ``STUDENT``.

    There is no authoritative "current class" column: current placement is the ``Enrollment`` row for
    the current session. ``admission_number`` is unique within a school, because it is the school's own
    identifier and two students with the same admission number is a data-integrity fault.
    """

    class Status(models.TextChoices):  # type: ignore[misc]
        ACTIVE = "active"
        INACTIVE = "inactive"

    admission_number = models.CharField(max_length=64)
    first_name = models.CharField(max_length=128)
    last_name = models.CharField(max_length=128)
    date_of_birth = models.DateField()
    status = models.CharField(max_length=32, choices=Status.choices, default=Status.ACTIVE)
    restriction_state = models.CharField(
        max_length=32, choices=RestrictionState.choices, default=RestrictionState.ACTIVE
    )

    class Meta:
        db_table = "student"
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(
                fields=["school", "admission_number"], name="student_school_admission_uniq"
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "id"], name="student_school_id_idx"),
            models.Index(
                fields=["school", "restriction_state"], name="student_school_restriction_idx"
            ),
            models.Index(
                fields=["school", "last_name", "first_name"], name="student_school_name_idx"
            ),
        ]


class Guardian(TenantOwnedModel):
    """A guardian in one school. ERD.md section 3, ``GUARDIAN``.

    ``user_id`` is a nullable tenant principal: a guardian may not yet have an account, and when one
    exists it is a tenant ``USER``, never a control-plane principal. Cross-school parent identity is
    future work (PROMPT 10); nothing here shares a guardian across schools.
    """

    user = models.ForeignKey(
        "identity.User", null=True, blank=True, on_delete=models.PROTECT, related_name="guardians"
    )
    full_name = models.CharField(max_length=255)
    restriction_state = models.CharField(
        max_length=32, choices=RestrictionState.choices, default=RestrictionState.ACTIVE
    )

    class Meta:
        db_table = "guardian"
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "id"], name="guardian_school_id_idx"),
            models.Index(fields=["school", "restriction_state"], name="guardian_restriction_idx"),
        ]


class GuardianRelationship(TenantOwnedModel):
    """The relationship between a student and a guardian. ERD.md section 3.

    The four flags are independent tenant data:
    ``relationship`` is free text the school defines (never an enumerated list),
    ``is_primary_contact`` designates the first contact, and ``may_receive_communication`` /
    ``may_authorize_pickup`` are separate consents. Reading a child through this table is the only path
    a guardian has, which is what PRM-019 asserts.

    ``is_active`` is the non-destructive end of a relationship (ADR-0017): a link that granted access
    stops granting it without the row being deleted, so the record of who was once related to a child
    survives. It is an addition beyond the columns ``ERD.md`` section 3 lists, recorded as such, and it
    is the reason the uniqueness constraints are partial on live links.
    """

    student = models.ForeignKey(
        Student, on_delete=models.PROTECT, related_name="guardian_relationships"
    )
    guardian = models.ForeignKey(
        Guardian, on_delete=models.PROTECT, related_name="guardian_relationships"
    )
    relationship = models.CharField(max_length=64)
    is_primary_contact = models.BooleanField(default=False)
    may_receive_communication = models.BooleanField(default=False)
    may_authorize_pickup = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "guardian_relationship"
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(
                fields=["school", "student", "guardian", "relationship"],
                condition=Q(is_active=True),
                name="guardian_relationship_uniq",
            ),
            models.UniqueConstraint(
                fields=["school", "student"],
                condition=Q(is_primary_contact=True, is_active=True),
                name="guardian_relationship_one_primary_per_student",
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "id"], name="guardian_rel_school_id_idx"),
            models.Index(fields=["school", "guardian"], name="guardian_rel_guardian_idx"),
            models.Index(fields=["school", "student"], name="guardian_rel_student_idx"),
        ]


class StaffProfile(TenantOwnedModel):
    """The employment-facing record of a staff member. ERD.md section 3, ``STAFF_PROFILE``.

    ``user`` is a **tenant** principal, never a control-plane one. PRM-068 requires it to resolve to a
    ``User`` that holds a staff ``SchoolMembership`` in the same ``school_id``; the migration adds the
    composite foreign key into ``school_membership(user_id, school_id, person_type)`` with
    ``person_type = 'staff'``, so a ``PLATFORM_PRINCIPAL.id`` cannot satisfy it. ``person_type`` exists
    only to carry that key; the check constraint pins it to ``staff``.

    No column here carries platform status and no write confers ``platform.*`` authority (PRM-066).
    """

    user = models.ForeignKey(
        "identity.User", on_delete=models.PROTECT, related_name="staff_profiles"
    )
    person_type = models.CharField(max_length=32, default="staff", editable=False)
    first_name = models.CharField(max_length=128)
    last_name = models.CharField(max_length=128)
    department = models.ForeignKey(
        "academics.Department",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="staff_profiles",
    )
    employment_status = models.CharField(max_length=32, default="active")
    restriction_state = models.CharField(
        max_length=32, choices=RestrictionState.choices, default=RestrictionState.ACTIVE
    )

    class Meta:
        db_table = "staff_profile"
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(
                fields=["school", "user"], name="staff_profile_school_user_uniq"
            ),
            # The target of the composite foreign key a teacher assignment uses to guarantee same-school
            # staff (ADR-0003). ``id`` is already unique on its own; the pair is what the key needs.
            models.UniqueConstraint(fields=["school", "id"], name="staff_profile_school_id_uniq"),
            models.CheckConstraint(
                condition=Q(person_type="staff"), name="staff_profile_person_type_staff"
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(
                fields=["school", "restriction_state"], name="staff_profile_restriction_idx"
            ),
            models.Index(fields=["school", "department"], name="staff_profile_school_dept_idx"),
        ]


class Enrollment(TenantOwnedModel):
    """A student's placement in a session. ERD.md section 3, ``ENROLLMENT``.

    The row is history: ``status`` records the outcome of the session (active, promoted, repeated,
    transferred, withdrawn, graduated) and a promotion writes a *new* enrollment for the next session
    while marking this one. Nothing rewrites ``session``, ``class`` or ``arm`` after the fact. At most
    one active enrollment exists per student per session (ERD.md section 15).
    """

    class Status(models.TextChoices):  # type: ignore[misc]
        ACTIVE = "active"
        PROMOTED = "promoted"
        REPEATED = "repeated"
        TRANSFERRED = "transferred"
        WITHDRAWN = "withdrawn"
        GRADUATED = "graduated"

    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="enrollments")
    session = models.ForeignKey(
        "academics.AcademicSession", on_delete=models.PROTECT, related_name="enrollments"
    )
    school_class = models.ForeignKey(
        "academics.SchoolClass",
        on_delete=models.PROTECT,
        related_name="enrollments",
        db_column="class_id",
    )
    arm = models.ForeignKey(
        "academics.ClassArm",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="enrollments",
    )
    campus = models.ForeignKey(
        "tenancy.Campus",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="enrollments",
    )
    status = models.CharField(max_length=32, choices=Status.choices, default=Status.ACTIVE)
    enrolled_on = models.DateField()

    class Meta:
        db_table = "enrollment"
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(
                fields=["student", "session"],
                condition=Q(status="active"),
                name="enrollment_one_active_per_student_session",
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "id"], name="enrollment_school_id_idx"),
            models.Index(fields=["school", "student"], name="enrollment_school_student_idx"),
            models.Index(
                fields=["school", "session", "status"], name="enrollment_session_status_idx"
            ),
            models.Index(
                fields=["school", "school_class", "session"], name="enrollment_class_session_idx"
            ),
        ]


class PromotionRecord(TenantOwnedModel):
    """The recorded outcome of one session's placement for one student.

    C-14 leaves the *authority* for promotion undecided; the interim position recorded in
    ``docs/architecture/13-CONTRADICTIONS-AND-ASSUMPTIONS.md`` is that an engine recommends and a human
    with authority confirms, and the confirmation is recorded as a decision with an actor. That is what
    ``decided_by``/``decided_at`` are. ``to_enrollment`` is nullable and means "no next placement in
    this school": graduating or leaving.

    The ERD does not yet declare a block for this entity; the TENANT_ISOLATION_TEST_REGISTER.md section
    8 requires the ``promotion record`` resource, so it is implemented here and the ERD gap is recorded.
    """

    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="promotions")
    from_enrollment = models.ForeignKey(
        Enrollment, on_delete=models.PROTECT, related_name="promotion_record"
    )
    to_enrollment = models.ForeignKey(
        Enrollment,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="promoted_from_record",
    )
    outcome = models.CharField(max_length=32, choices=Enrollment.Status.choices)
    decided_by = models.UUIDField(null=True, blank=True)
    decided_at = models.DateTimeField()
    note = models.TextField(blank=True, default="")

    class Meta:
        db_table = "promotion_record"
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(
                fields=["school", "from_enrollment"], name="promotion_record_from_enrollment_uniq"
            ),
            models.CheckConstraint(
                condition=Q(to_enrollment__isnull=True)
                | ~Q(from_enrollment=models.F("to_enrollment")),
                name="promotion_record_not_self",
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "id"], name="promotion_record_school_id_idx"),
            models.Index(fields=["school", "student"], name="promotion_record_student_idx"),
        ]
