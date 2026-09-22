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

import uuid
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
    middle_name = models.CharField(max_length=128, blank=True, default="")
    last_name = models.CharField(max_length=128)
    date_of_birth = models.DateField()
    gender = models.CharField(max_length=32, blank=True, default="")
    admission_date = models.DateField(null=True, blank=True)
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
    exists it is a tenant ``USER``, never a control-plane principal. One person may hold a guardian
    record in more than one school, but each record is a separate tenant-owned row and there is no link
    between them, so cross-school parent identity is possible without School A ever seeing School B's
    link, contact data or children. ``phone``/``email``/
    ``address`` are the guardian's own contact data, classified CONFIDENTIAL (ASSUME-BREACH.md
    section 10): they are read and written only through the sensitive guardian-profile authority and
    never returned in a list.
    """

    user = models.ForeignKey(
        "identity.User", null=True, blank=True, on_delete=models.PROTECT, related_name="guardians"
    )
    full_name = models.CharField(max_length=255)
    phone = models.CharField(max_length=32, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    address = models.TextField(blank=True, default="")
    restriction_state = models.CharField(
        max_length=32, choices=RestrictionState.choices, default=RestrictionState.ACTIVE
    )

    class Meta:
        db_table = "guardian"
        constraints: ClassVar[list[Any]] = [
            # One guardian record per tenant user, so a parent with several children has one identity
            # in the school and several relationships, not several near-duplicate guardian rows.
            models.UniqueConstraint(
                fields=["school", "user"],
                condition=Q(user__isnull=False),
                name="guardian_school_user_uniq",
            ),
        ]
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

    ``is_emergency_contact`` is the "emergency contact" designation PROMPT 10 requires, held on the
    relationship rather than on the guardian so that the same person can be the emergency contact for
    one child and not another. It is a designation, not health data: the restricted health module owns
    medical emergency contact information (MASTER_PRODUCT_SPEC.md HEALTH) and is deliberately untouched.
    """

    student = models.ForeignKey(
        Student, on_delete=models.PROTECT, related_name="guardian_relationships"
    )
    guardian = models.ForeignKey(
        Guardian, on_delete=models.PROTECT, related_name="guardian_relationships"
    )
    relationship = models.CharField(max_length=64)
    is_primary_contact = models.BooleanField(default=False)
    is_emergency_contact = models.BooleanField(default=False)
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

    ``job_title`` and ``category`` are descriptive tenant data, never authorization: authority comes
    from the membership's role assignments (ADR-0013), so renaming a job title changes nothing a
    principal may do. ``category`` is the academic/non-academic split PROMPT 10 requires; it does not
    grant or remove a single permission. ``employee_number`` is the school's own staff identifier.

    ``date_of_birth`` and ``personal_phone`` are the sensitive subset PROMPT 10 gates behind
    ``staff.view_sensitive_profile`` (PERMISSION-MATRIX.md section 5.1). The ordinary directory codename
    does not read them. They are StaffProfile-owned identity data and carry no restricted health,
    safeguarding or HR meaning.
    """

    class Category(models.TextChoices):  # type: ignore[misc]
        ACADEMIC = "academic"
        NON_ACADEMIC = "non_academic"

    user = models.ForeignKey(
        "identity.User", on_delete=models.PROTECT, related_name="staff_profiles"
    )
    person_type = models.CharField(max_length=32, default="staff", editable=False)
    first_name = models.CharField(max_length=128)
    last_name = models.CharField(max_length=128)
    job_title = models.CharField(max_length=128, blank=True, default="")
    category = models.CharField(max_length=32, choices=Category.choices, default=Category.ACADEMIC)
    employee_number = models.CharField(max_length=64, blank=True, default="")
    date_of_birth = models.DateField(null=True, blank=True)
    personal_phone = models.CharField(max_length=32, blank=True, default="")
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
            # An employee number, when a school uses one, is unique within that school. The empty
            # string is "not set", so many staff without a number are allowed.
            models.UniqueConstraint(
                fields=["school", "employee_number"],
                condition=~Q(employee_number=""),
                name="staff_profile_school_employee_number_uniq",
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


class PersonDocument(TenantOwnedModel):
    """A document held against exactly one person, with its metadata and a private object key.

    PROMPT 10 owns People documents. The binary lives in private object storage; this row is the
    tenant-owned record of what was stored, by whom, and whether it has been revoked. The three
    nullable subject keys plus the check constraint keep a document attached to exactly one Student,
    Guardian or StaffProfile, so a document never silently spans people and every document inherits a
    tenant and an object authorization decision.

    Documents are ``SC-2`` CONFIDENTIAL (ASSUME-BREACH.md section 10): reached only through tenant +
    permission + object authorization and a short-lived server-signed reference, never a public URL.
    Revocation is non-destructive (ADR-0017): ``revoked_at``/``revoked_reason`` end access while the
    metadata record survives for audit. The ``object_key`` is server-generated and tenant-prefixed;
    a client never chooses it.
    """

    class Classification(models.TextChoices):  # type: ignore[misc]
        CONFIDENTIAL = "SC-2"

    student = models.ForeignKey(
        Student, null=True, blank=True, on_delete=models.PROTECT, related_name="documents"
    )
    guardian = models.ForeignKey(
        Guardian, null=True, blank=True, on_delete=models.PROTECT, related_name="documents"
    )
    staff_profile = models.ForeignKey(
        StaffProfile, null=True, blank=True, on_delete=models.PROTECT, related_name="documents"
    )
    title = models.CharField(max_length=255)
    category = models.CharField(max_length=64, blank=True, default="")
    object_key = models.CharField(max_length=512)
    content_type = models.CharField(max_length=255)
    size_bytes = models.PositiveBigIntegerField()
    classification = models.CharField(
        max_length=16, choices=Classification.choices, default=Classification.CONFIDENTIAL
    )
    uploaded_by = models.UUIDField(null=True, blank=True)
    uploaded_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_reason = models.TextField(blank=True, default="")

    class Meta:
        db_table = "person_document"
        constraints: ClassVar[list[Any]] = [
            models.CheckConstraint(
                condition=(
                    Q(student__isnull=False, guardian__isnull=True, staff_profile__isnull=True)
                    | Q(student__isnull=True, guardian__isnull=False, staff_profile__isnull=True)
                    | Q(student__isnull=True, guardian__isnull=True, staff_profile__isnull=False)
                ),
                name="person_document_one_subject",
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "id"], name="person_document_school_id_idx"),
            models.Index(fields=["school", "student"], name="person_document_student_idx"),
            models.Index(fields=["school", "guardian"], name="person_document_guardian_idx"),
            models.Index(fields=["school", "staff_profile"], name="person_document_staff_idx"),
        ]


class StudentPhoto(TenantOwnedModel):
    """A student's canonical portrait: one current row, older rows kept as history.

    A canonical portrait is not the same thing as an arbitrary ``PersonDocument``: it is the single
    image the profile and the ID card render, so it has its own lifecycle. A replacement supersedes the
    previous row rather than deleting it (ADR-0017), and a partial unique constraint keeps exactly one
    current photo per student. The bytes are ``SC-2`` CONFIDENTIAL and private: the object key is
    server-generated and tenant-prefixed, a client never chooses it, and the only path to the bytes is
    the authorized API read.

    There is deliberately no ``photo_url`` or public media path: a stable URL would be a bearer
    credential for a child's image.
    """

    class Classification(models.TextChoices):  # type: ignore[misc]
        CONFIDENTIAL = "SC-2"

    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="photos")
    object_key = models.CharField(max_length=512)
    content_type = models.CharField(max_length=255)
    size_bytes = models.PositiveBigIntegerField()
    width = models.PositiveIntegerField()
    height = models.PositiveIntegerField()
    classification = models.CharField(
        max_length=16, choices=Classification.choices, default=Classification.CONFIDENTIAL
    )
    uploaded_by = models.UUIDField(null=True, blank=True)
    uploaded_at = models.DateTimeField()
    superseded_at = models.DateTimeField(null=True, blank=True)
    superseded_by = models.UUIDField(null=True, blank=True)

    class Meta:
        db_table = "student_photo"
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(
                fields=["student"],
                condition=Q(superseded_at__isnull=True),
                name="student_photo_one_current",
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "id"], name="student_photo_school_id_idx"),
            models.Index(fields=["school", "student"], name="student_photo_student_idx"),
        ]


class StudentCard(TenantOwnedModel):
    """A school-bound student ID credential, identified by an opaque public id.

    The QR payload is the ``public_id`` and nothing else. It is a random UUID, not a database primary
    key and not the admission number, so a printed or photographed card reveals no internal identifier
    and no student data: scanning it identifies a *card*, and any read or write still needs an
    authenticated, authorized principal. Possession of the QR is not access.

    Revocation is non-destructive (ADR-0017): ``revoked_at``/``revoked_reason`` end the card's validity
    while the row survives for audit, and a reissue is a new row, so a lost card is invalidated without
    touching the student. At most one active card exists per student.
    """

    class Status(models.TextChoices):  # type: ignore[misc]
        ACTIVE = "active"
        REVOKED = "revoked"

    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="cards")
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)
    issued_by = models.UUIDField(null=True, blank=True)
    issued_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.UUIDField(null=True, blank=True)
    revoked_reason = models.TextField(blank=True, default="")

    class Meta:
        db_table = "student_card"
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(
                fields=["student"],
                condition=Q(status="active"),
                name="student_card_one_active",
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "id"], name="student_card_school_id_idx"),
            models.Index(fields=["school", "student"], name="student_card_student_idx"),
        ]


class StaffPhoto(TenantOwnedModel):
    """A staff member's canonical photograph: one current row, older rows kept as history (PD-068).

    PD-068 fixes one canonical Staff photograph, owned by the Staff person and consumed by reference by
    every authorized surface (profile, directory, a future Staff ID card). It is not a role- or
    assignment-scoped image, so there is exactly one photo per ``StaffProfile`` however many
    responsibilities that person holds. It mirrors the Student portrait: ``SC-2`` CONFIDENTIAL, a
    server-generated tenant-prefixed object key, no public or stable URL, and supersede-not-delete
    (ADR-0017) with a partial-unique constraint keeping exactly one current row.
    """

    class Classification(models.TextChoices):  # type: ignore[misc]
        CONFIDENTIAL = "SC-2"

    staff_profile = models.ForeignKey(StaffProfile, on_delete=models.PROTECT, related_name="photos")
    object_key = models.CharField(max_length=512)
    content_type = models.CharField(max_length=255)
    size_bytes = models.PositiveBigIntegerField()
    width = models.PositiveIntegerField()
    height = models.PositiveIntegerField()
    classification = models.CharField(
        max_length=16, choices=Classification.choices, default=Classification.CONFIDENTIAL
    )
    uploaded_by = models.UUIDField(null=True, blank=True)
    uploaded_at = models.DateTimeField()
    superseded_at = models.DateTimeField(null=True, blank=True)
    superseded_by = models.UUIDField(null=True, blank=True)

    class Meta:
        db_table = "staff_photo"
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(
                fields=["staff_profile"],
                condition=Q(superseded_at__isnull=True),
                name="staff_photo_one_current",
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "id"], name="staff_photo_school_id_idx"),
            models.Index(fields=["school", "staff_profile"], name="staff_photo_staff_profile_idx"),
        ]


class StaffInvitation(TenantOwnedModel):
    """A single-use invitation that establishes a staff identity and the staff member's authority.

    PD-064 records the missing workflow this model implements: a proprietor creating a staff member must
    not be asked for a raw ``User`` id. The Owner supplies the prospective person's details and the
    responsibilities to confer; the invitation binds the intended recipient email and the school,
    stores only a keyed digest of its secret, and confers no authority in any state. Acceptance
    (``accept_staff_invitation``) is what atomically creates or finds the ``User``, the staff
    ``SchoolMembership``, the ``StaffProfile`` and the ``RoleAssignment`` rows, and only then is the
    invitation's stored authority usable.

    ``staff_profile`` is set when the invitation targets an existing staff member who is being given
    responsibilities; it is empty for a new person, whose ``StaffProfile`` is created at acceptance.
    The flow follows the ratified owner-invitation pattern (ADR-0023 section 3): possession of the
    single-use token is proven by the keyed digest, the recipient is proven by the authenticated email
    matching ``recipient_email``, and every stale or mismatched state fails closed. The initial photo,
    when one was supplied, is stored provisionally here and transferred to the new ``StaffProfile`` at
    acceptance; it is removed if the invitation settles without acceptance.
    """

    class Status(models.TextChoices):  # type: ignore[misc]
        PENDING = "pending"
        ACCEPTED = "accepted"
        REVOKED = "revoked"
        SUPERSEDED = "superseded"

    class Category(models.TextChoices):  # type: ignore[misc]
        ACADEMIC = "academic"
        NON_ACADEMIC = "non_academic"

    recipient_email = models.EmailField()
    token_hash = models.CharField(max_length=64, unique=True)
    status = models.CharField(max_length=32, choices=Status.choices, default=Status.PENDING)
    first_name = models.CharField(max_length=128, blank=True, default="")
    last_name = models.CharField(max_length=128, blank=True, default="")
    job_title = models.CharField(max_length=128, blank=True, default="")
    category = models.CharField(max_length=32, choices=Category.choices, default=Category.ACADEMIC)
    employee_number = models.CharField(max_length=64, blank=True, default="")
    personal_phone = models.CharField(max_length=32, blank=True, default="")
    staff_profile = models.ForeignKey(
        StaffProfile,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="invitations",
    )
    initial_photo_key = models.CharField(max_length=512, blank=True, default="")
    initial_photo_content_type = models.CharField(max_length=255, blank=True, default="")
    initial_photo_size = models.PositiveBigIntegerField(null=True, blank=True)
    initial_photo_width = models.PositiveIntegerField(null=True, blank=True)
    initial_photo_height = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    issued_by = models.UUIDField()
    issued_reason = models.TextField(blank=True, default="")
    accepted_at = models.DateTimeField(null=True, blank=True)
    accepted_by = models.ForeignKey(
        "identity.User", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_reason = models.TextField(blank=True, default="")
    superseded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "staff_invitation"
        constraints: ClassVar[list[Any]] = [
            # At most one pending invitation per intended recipient in a school, so a reissue settles the
            # previous one rather than leaving two live secrets for one address. Historical
            # accepted/revoked/superseded rows are outside the condition, so invitation history survives.
            models.UniqueConstraint(
                fields=["school", "recipient_email"],
                condition=Q(status="pending"),
                name="staff_invitation_one_pending_per_recipient",
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "id"], name="staff_invitation_school_id_idx"),
            models.Index(fields=["school", "status"], name="staff_invitation_status_idx"),
        ]


class StaffInvitationResponsibility(TenantOwnedModel):
    """One role bundle an invitation will confer when it is accepted (ADR-0024 section 1).

    Storing the intended responsibilities on the invitation is what lets the ceiling be evaluated when
    they are chosen; at acceptance the bundle is re-checked against the grantor-independent invariants
    (not the Owner template, non-empty, every codename delegable), so a role edited after issuance
    cannot smuggle non-delegable authority through an old invitation. When the invitation is accepted
    each row becomes a ``RoleAssignment`` on the new membership. A role name is a presentation label;
    the row references a ``Role`` and the authority is the codenames that role carries (ADR-0013).
    """

    invitation = models.ForeignKey(
        StaffInvitation, on_delete=models.CASCADE, related_name="responsibilities"
    )
    role = models.ForeignKey("authorization.Role", on_delete=models.PROTECT, related_name="+")

    class Meta:
        db_table = "staff_invitation_responsibility"
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(
                fields=["invitation", "role"], name="staff_invitation_responsibility_uniq"
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "invitation"], name="staff_invite_resp_invite_idx"),
        ]


# The staff-claim flow's two domain-separated purposes. They are distinct from the owner-bootstrap
# purposes so a digest minted for one flow can never validate in the other, on top of the fact that the
# secrets live in different tables (``platform_core/identity/owner_bootstrap.py`` section on keyed
# digests). Defined here, beside the rows that store them, so the model default and the service agree.
STAFF_CLAIM_PURPOSE = "complete_staff_invitation"
STAFF_EMAIL_CHALLENGE_PURPOSE = "email_control_for_staff_invitation"


class StaffClaimSession(TenantOwnedModel):
    """The purpose-limited pre-membership context an invited staff member advances through.

    It follows the ratified owner-invitation pattern (ADR-0023 section 3, ADR-0025, PD-064) without
    being the owner's bootstrap: it is a distinct entity with a distinct cookie and distinct digests, it
    has no tenant's ``active_school``, and no permission resolves through it. It is created only from a
    valid pending :class:`StaffInvitation` and carries the recipient through the separate email-control
    challenge, existing-account authentication or new-credential establishment, the staff MFA policy,
    and the explicit acceptance that ``domains.enrollment.staff_claim`` commits atomically.

    ``assurance_state`` records how far the flow has progressed; ``authenticated_user`` records which
    account proved its credentials; ``mfa_satisfied``/``step_up_at`` record the assurance acceptance
    requires. The plaintext claim token is never stored: ``session_hash`` is its keyed digest.
    Consumption is recorded, never deleted (ADR-0017), so a consumed claim is refused rather than
    removed. A pending or advanced claim confers no authority in any state.
    """

    invitation = models.ForeignKey(
        StaffInvitation, on_delete=models.PROTECT, related_name="claim_sessions"
    )
    session_hash = models.CharField(max_length=128, unique=True)
    purpose = models.CharField(max_length=64, default=STAFF_CLAIM_PURPOSE)
    assurance_state = models.CharField(max_length=32, default="opened")
    authenticated_user = models.ForeignKey(
        "identity.User", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    mfa_satisfied = models.BooleanField(default=False)
    step_up_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField()
    last_seen_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField()
    consumed_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_reason = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        db_table = "staff_claim_session"
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "id"], name="staff_claim_school_id_idx"),
            models.Index(fields=["school", "invitation"], name="staff_claim_invite_idx"),
        ]


class StaffEmailVerification(TenantOwnedModel):
    """The separate, single-use email-control challenge for a staff claim (ADR-0025 section 4).

    It is a different row with a different keyed digest from the invitation and from the claim: an
    invitation token can never satisfy it, and a challenge minted for one claim cannot satisfy another.
    It is bound to the claim, the intended email and the flow. Consumption is recorded, not deleted.
    """

    claim = models.ForeignKey(
        StaffClaimSession, on_delete=models.PROTECT, related_name="challenges"
    )
    email = models.EmailField()
    challenge_hash = models.CharField(max_length=128, unique=True)
    purpose = models.CharField(max_length=64, default=STAFF_EMAIL_CHALLENGE_PURPOSE)
    created_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    consumed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "staff_email_verification"
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "claim"], name="staff_email_verif_claim_idx"),
        ]
