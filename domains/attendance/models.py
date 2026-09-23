"""Attendance persistence (ERD addition, ``docs/database/ERD.md`` section 3.1; the missing-table half of
``B-15`` in ``docs/product/WORKFLOWS.md`` section 14; append-only history per ADR-0017 and INT-023).

Daily student attendance answers one question: *did this student attend school on this school-local
academic day?* The model is deliberately narrow but historically correct:

* ``AttendanceState`` is the school's configurable vocabulary (WORKFLOWS.md section 13). Present, Late,
  Excused and Absent are *seeded defaults*, not code constants; a school may rename or extend them. No
  business logic matches a state by name - it reads ``counts_as_present`` and ``is_absent``.
* ``AttendanceRegister`` is one day for one school. Its lifecycle is ``open -> closed``; closure is an
  explicit, authorized, server-side workflow, never a side effect of navigation.
* ``AttendanceRecord`` is one student on one day, referencing the ``Enrollment`` that placed them so the
  class, arm and session at mark time survive a later promotion. There is one row per student per day,
  enforced by a unique constraint, so a concurrent or duplicate scan cannot create a second row.
* ``AttendanceCorrection`` is append-only history: a correction never overwrites the previous state
  silently, it records previous state, new state, actor, time and reason (INT-023).

``UNMARKED`` is the absence of a record, not a row whose state is "unmarked". Every student is unmarked
until something marks them; closure is what converts the remaining unmarked students to the school's
absent state, and it is an explicit operation.

No column is a writable "current class": placement comes from ``Enrollment`` and is copied onto the
record only to preserve what was true at mark time.
"""

from __future__ import annotations

from typing import Any, ClassVar

from django.db import models  # type: ignore[import-untyped]

from platform_core.tenancy.models import TenantOwnedModel


class AttendanceState(TenantOwnedModel):
    """A school-configurable attendance state. Seeded, not hard-coded."""

    code = models.CharField(max_length=64)
    label = models.CharField(max_length=128)
    order_index = models.PositiveIntegerField(default=0)
    # A state that counts the student as present in school. Present and Late default to true; this is how
    # the summary derives "present" without knowing the state's name.
    counts_as_present = models.BooleanField(default=False)
    # The state closure writes for students left unmarked, and the state a summary counts as absent.
    is_absent = models.BooleanField(default=False)
    is_archived = models.BooleanField(default=False)

    class Meta:
        db_table = "attendance_state"
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(
                fields=["school", "code"], name="attendance_state_school_code_uniq"
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "id"], name="attend_state_school_id_idx"),
            models.Index(fields=["school", "order_index"], name="attend_state_school_order_idx"),
        ]


class AttendanceRegister(TenantOwnedModel):
    """The daily register for one school-local academic date."""

    class Status(models.TextChoices):  # type: ignore[misc]
        OPEN = "open"
        CLOSED = "closed"

    academic_date = models.DateField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.OPEN)
    created_at = models.DateTimeField()
    closed_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.UUIDField(null=True, blank=True)
    closed_reason = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        db_table = "attendance_register"
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(
                fields=["school", "academic_date"], name="attendance_register_school_date_uniq"
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "id"], name="attend_reg_school_id_idx"),
            models.Index(fields=["school", "academic_date"], name="attend_reg_school_date_idx"),
        ]


class AttendanceRecord(TenantOwnedModel):
    """One student's attendance on one day. Uniqueness is the concurrency guarantee, not a client check."""

    class Source(models.TextChoices):  # type: ignore[misc]
        QR = "qr"
        MANUAL = "manual"
        CLOSURE = "closure"

    register = models.ForeignKey(
        AttendanceRegister, on_delete=models.PROTECT, related_name="records"
    )
    student = models.ForeignKey(
        "enrollment.Student", on_delete=models.PROTECT, related_name="attendance_records"
    )
    # The placement in force at mark time. Copied so a later promotion does not rewrite which class, arm
    # or session this record belonged to; it is not a "current class" shortcut.
    enrollment = models.ForeignKey(
        "enrollment.Enrollment", on_delete=models.PROTECT, related_name="attendance_records"
    )
    state = models.ForeignKey(AttendanceState, on_delete=models.PROTECT, related_name="records")
    source = models.CharField(max_length=16, choices=Source.choices)
    marked_at = models.DateTimeField()
    marked_by = models.UUIDField(null=True, blank=True)
    note = models.CharField(max_length=255, blank=True, default="")
    last_corrected_at = models.DateTimeField(null=True, blank=True)
    last_corrected_by = models.UUIDField(null=True, blank=True)

    class Meta:
        db_table = "attendance_record"
        constraints: ClassVar[list[Any]] = [
            # One row per student per register: a duplicate or concurrent scan cannot create a second.
            models.UniqueConstraint(
                fields=["school", "register", "student"],
                name="attendance_record_one_per_student_day",
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "id"], name="attend_rec_school_id_idx"),
            models.Index(
                fields=["school", "register", "student"], name="attend_rec_reg_student_idx"
            ),
            models.Index(
                fields=["school", "student", "marked_at"], name="attend_rec_student_time_idx"
            ),
        ]


class AttendanceCorrection(TenantOwnedModel):
    """Append-only history of a corrected attendance record (INT-023). Never updated or deleted."""

    record = models.ForeignKey(
        AttendanceRecord, on_delete=models.PROTECT, related_name="corrections"
    )
    previous_state = models.ForeignKey(AttendanceState, on_delete=models.PROTECT, related_name="+")
    new_state = models.ForeignKey(AttendanceState, on_delete=models.PROTECT, related_name="+")
    actor_id = models.UUIDField(null=True, blank=True)
    corrected_at = models.DateTimeField()
    reason = models.CharField(max_length=255)

    class Meta:
        db_table = "attendance_correction"
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "id"], name="attend_corr_school_id_idx"),
            models.Index(fields=["school", "record"], name="attend_corr_record_idx"),
        ]
