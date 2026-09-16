"""Organization-domain persistence: school branding and the pending initial-owner invitation.

The canonical ``SCHOOL``, ``CAMPUS`` and ``ORGANIZATION`` entities remain owned by the tenancy kernel
(``platform_core.tenancy``). This domain owns the Prompt-8 business surface over them and the two
persistent resources below:

* ``SchoolBrand`` -- presentation branding (ERD.md section 1): logo, motto and the two canonical
  ``#rrggbb`` colours. Branding does not carry institutional contact data; that lives on ``SCHOOL``.
* ``OwnerInvitation`` -- the bounded ADR-0023 trust-bootstrap object. It binds exactly one school and
  one intended recipient, stores only a keyed token digest, and confers no authority in any state.

Both are tenant-owned: each row carries ``school_id`` and is scoped by ``TenantScopedManager`` in the
application layer and by row-level security in the database (``migrations/0002``).
"""

from __future__ import annotations

import uuid
from typing import Any, ClassVar

from django.db import models  # type: ignore[import-untyped]
from django.db.models import Q  # type: ignore[import-untyped]

from domains.organization.colours import validate_colour
from platform_core.identity.owner_bootstrap import (
    BOOTSTRAP_PURPOSE,
    EMAIL_CHALLENGE_PURPOSE,
    BootstrapAssurance,
)
from platform_core.tenancy.models import School, TenantScopedManager

_ASSURANCE_CHOICES: list[Any] = [(state.value, state.name.title()) for state in BootstrapAssurance]


class SchoolBrand(models.Model):  # type: ignore[misc]
    """Presentation branding for one school (ERD.md section 1, SCHOOL_BRAND).

    ``primary_colour`` and ``secondary_colour`` are independent tenant values; neither defaults from
    the other, and both are stored only in canonical ``#rrggbb`` form. Absent components use the empty
    string, matching the kernel's ``School.custom_domain`` convention.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="brands")
    logo_key = models.CharField(max_length=255, blank=True, default="")
    motto = models.CharField(max_length=255, blank=True, default="")
    primary_colour = models.CharField(
        max_length=7, blank=True, default="", validators=[validate_colour]
    )
    secondary_colour = models.CharField(
        max_length=7, blank=True, default="", validators=[validate_colour]
    )

    objects = TenantScopedManager()

    class Meta:
        db_table = "school_brand"
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(fields=["school"], name="school_brand_school_uniq"),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "id"], name="school_brand_school_id_idx"),
        ]


class OwnerInvitation(models.Model):  # type: ignore[misc]
    """A pending invitation for a school's first owner (ADR-0023 section 3).

    Every field exists for a stated property: ``school`` is the single-school binding, ``recipient_email``
    is the intended-recipient binding, ``token_hash`` is the keyed digest that is the only stored form of
    the secret, ``expires_at`` is expiry, ``status`` plus ``accepted_at``/``revoked_at``/``superseded_at``
    are single use and revocation and reissue, and ``issued_by``/``issued_reason`` are the provisioning
    actor and the typed reason. The reason is stored on the row because the append-only audit kernel is
    not installed yet, following the precedent in ``control_plane/subscriptions/services.py``.

    A pending, accepted, revoked or superseded row authorizes no tenant operation: it is never consulted
    by the policy layer, and owner authority is established only by an active ``SchoolMembership`` and a
    ``RoleAssignment`` (ADR-0023 section 4).
    """

    class Status(models.TextChoices):  # type: ignore[misc]
        PENDING = "pending"
        ACCEPTED = "accepted"
        REVOKED = "revoked"
        SUPERSEDED = "superseded"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="owner_invitations")
    recipient_email = models.EmailField()
    token_hash = models.CharField(max_length=64, unique=True)
    status = models.CharField(max_length=32, choices=Status.choices, default=Status.PENDING)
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

    objects = TenantScopedManager()

    class Meta:
        db_table = "owner_invitation"
        constraints: ClassVar[list[Any]] = [
            # ADR-0023 section 1: provisioning binds "at most a pending intended-owner invitation". The
            # invariant is enforced by the database, not by the lock the service takes: concurrent
            # reissues that find no pending row to lock would otherwise each insert one. Historical
            # accepted/revoked/superseded rows are outside the condition, so invitation history is never
            # lost and a new pending invitation may follow a settled one.
            models.UniqueConstraint(
                fields=["school"],
                condition=Q(status="pending"),
                name="owner_invitation_one_pending_per_school",
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "id"], name="owner_invitation_school_id_idx"),
            models.Index(fields=["school", "status"], name="owner_invite_school_status_idx"),
        ]


class OwnerBootstrapSession(models.Model):  # type: ignore[misc]
    """The purpose-limited pre-membership context an invited owner advances through (ADR-0025).

    It is a distinct entity with a distinct cookie, *not* a ``Session``: it has no tenant's
    ``active_school`` and no permission resolves through it. It is created only from a valid pending
    invitation and exists only to carry the recipient through email verification, authentication, MFA
    and the explicit acceptance. ``assurance_state`` records how far the flow has progressed;
    ``authenticated_user`` records which account proved its credentials (nullable until it does);
    ``mfa_satisfied``/``step_up_at`` record the owner-sensitivity assurance the acceptance requires.

    The plaintext bootstrap token is never stored: ``session_hash`` is its keyed digest. Consumption is
    recorded, never deleted (ADR-0017), so a consumed bootstrap is refused rather than removed.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="owner_bootstraps")
    invitation = models.ForeignKey(
        OwnerInvitation, on_delete=models.PROTECT, related_name="bootstraps"
    )
    session_hash = models.CharField(max_length=128, unique=True)
    purpose = models.CharField(max_length=64, default=BOOTSTRAP_PURPOSE)
    assurance_state = models.CharField(
        max_length=32, choices=_ASSURANCE_CHOICES, default=BootstrapAssurance.OPENED.value
    )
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

    objects = TenantScopedManager()

    class Meta:
        db_table = "owner_bootstrap_session"
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "id"], name="owner_bootstrap_school_id_idx"),
            models.Index(fields=["school", "invitation"], name="owner_bootstrap_invite_idx"),
        ]


class OwnerEmailVerification(models.Model):  # type: ignore[misc]
    """The separate, single-use email-control challenge (ADR-0025 section 4).

    It is a different row with a different keyed digest from the invitation: an invitation token can
    never satisfy it. It is bound to the bootstrap, the intended email and the flow, so a challenge
    minted for one bootstrap cannot satisfy another. Consumption is recorded, not deleted.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    school = models.ForeignKey(
        School, on_delete=models.PROTECT, related_name="owner_email_verifications"
    )
    bootstrap = models.ForeignKey(
        OwnerBootstrapSession, on_delete=models.PROTECT, related_name="challenges"
    )
    email = models.EmailField()
    challenge_hash = models.CharField(max_length=128, unique=True)
    purpose = models.CharField(max_length=64, default=EMAIL_CHALLENGE_PURPOSE)
    created_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    consumed_at = models.DateTimeField(null=True, blank=True)

    objects = TenantScopedManager()

    class Meta:
        db_table = "owner_email_verification"
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "bootstrap"], name="owner_email_challenge_boot_idx"),
        ]
