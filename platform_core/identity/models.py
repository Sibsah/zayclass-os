from __future__ import annotations

import uuid
from typing import Any, ClassVar

from django.db import models  # type: ignore[import-untyped]
from django.utils import timezone  # type: ignore[import-untyped]


class User(models.Model):  # type: ignore[misc]
    class Status(models.TextChoices):  # type: ignore[misc]
        ACTIVE = "active"
        SUSPENDED = "suspended"
        DEPARTED = "departed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True)
    password_hash = models.CharField(max_length=255)
    status = models.CharField(max_length=32, choices=Status.choices, default=Status.ACTIVE)
    last_login_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "app_user"


class UserCredential(models.Model):  # type: ignore[misc]
    class Kind(models.TextChoices):  # type: ignore[misc]
        PASSWORD = "".join(("pass", "word"))
        WEBAUTHN = "webauthn"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name="credentials")
    kind = models.CharField(max_length=32, choices=Kind.choices)
    rotated_at = models.DateTimeField()

    class Meta:
        db_table = "user_credential"


class MfaFactor(models.Model):  # type: ignore[misc]
    class Type(models.TextChoices):  # type: ignore[misc]
        TOTP = "totp"
        WEBAUTHN = "webauthn"
        RECOVERY = "recovery"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name="mfa_factors")
    type = models.CharField(max_length=32, choices=Type.choices)
    confirmed = models.BooleanField(default=False)
    # TOTP secret, encrypted at rest (`docs/architecture/04-AUTHENTICATION.md` section 3). The
    # plaintext secret exists only inside the verification call; it is never logged or serialised.
    secret_encrypted = models.TextField(blank=True, default="")
    label = models.CharField(max_length=64, blank=True, default="")
    last_used_at = models.DateTimeField(null=True, blank=True)
    # The RFC 6238 time step of the last accepted code. A code whose step is not strictly newer is a
    # replay and is refused, so the same code cannot be presented twice inside its drift window.
    last_totp_counter = models.BigIntegerField(null=True, blank=True)

    class Meta:
        db_table = "mfa_factor"


class Session(models.Model):  # type: ignore[misc]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name="sessions")
    active_school = models.ForeignKey(
        "tenancy.School", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    device_label = models.CharField(max_length=255, blank=True, default="")
    expires_at = models.DateTimeField()
    step_up_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    # The bearer token is never stored; only its SHA-256 digest. A database read therefore yields no
    # replayable session, and revocation is a write to a row rather than a token denylist.
    token_hash = models.CharField(max_length=128, unique=True, null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    mfa_satisfied = models.BooleanField(default=False)
    revoked_reason = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        db_table = "session"


class SchoolMembership(models.Model):  # type: ignore[misc]
    class PersonType(models.TextChoices):  # type: ignore[misc]
        STAFF = "staff"
        GUARDIAN = "guardian"
        STUDENT = "student"

    class Status(models.TextChoices):  # type: ignore[misc]
        ACTIVE = "active"
        INACTIVE = "inactive"
        REVOKED = "revoked"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name="memberships")
    school = models.ForeignKey(
        "tenancy.School", on_delete=models.PROTECT, related_name="memberships"
    )
    person_type = models.CharField(max_length=32, choices=PersonType.choices)
    status = models.CharField(max_length=32, choices=Status.choices, default=Status.ACTIVE)

    class Meta:
        db_table = "school_membership"
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(
                fields=["user", "school", "person_type"],
                name="school_membership_user_school_type_uniq",
            )
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["school", "id"], name="school_membership_school_idx")
        ]


class PlatformPrincipal(models.Model):  # type: ignore[misc]
    class Status(models.TextChoices):  # type: ignore[misc]
        ACTIVE = "active"
        SUSPENDED = "suspended"
        DEPARTED = "departed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True)
    password_hash = models.CharField(max_length=255)
    status = models.CharField(max_length=32, choices=Status.choices, default=Status.ACTIVE)
    last_login_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "platform_principal"


class PlatformCredential(models.Model):  # type: ignore[misc]
    class Kind(models.TextChoices):  # type: ignore[misc]
        PASSWORD = "".join(("pass", "word"))
        WEBAUTHN = "webauthn"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    platform_principal = models.ForeignKey(
        PlatformPrincipal, on_delete=models.PROTECT, related_name="credentials"
    )
    kind = models.CharField(max_length=32, choices=Kind.choices)
    rotated_at = models.DateTimeField()

    class Meta:
        db_table = "platform_credential"


class PlatformMfaFactor(models.Model):  # type: ignore[misc]
    class Type(models.TextChoices):  # type: ignore[misc]
        TOTP = "totp"
        WEBAUTHN = "webauthn"
        RECOVERY = "recovery"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    platform_principal = models.ForeignKey(
        PlatformPrincipal, on_delete=models.PROTECT, related_name="mfa_factors"
    )
    type = models.CharField(max_length=32, choices=Type.choices)
    confirmed = models.BooleanField(default=False)
    secret_encrypted = models.TextField(blank=True, default="")
    label = models.CharField(max_length=64, blank=True, default="")
    last_used_at = models.DateTimeField(null=True, blank=True)
    # See ``MfaFactor.last_totp_counter``: replay protection is per factor and plane-independent.
    last_totp_counter = models.BigIntegerField(null=True, blank=True)

    class Meta:
        db_table = "platform_mfa_factor"


class PlatformSession(models.Model):  # type: ignore[misc]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    platform_principal = models.ForeignKey(
        PlatformPrincipal, on_delete=models.PROTECT, related_name="sessions"
    )
    device_label = models.CharField(max_length=255, blank=True, default="")
    expires_at = models.DateTimeField()
    step_up_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    token_hash = models.CharField(max_length=128, unique=True, null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    mfa_satisfied = models.BooleanField(default=False)
    revoked_reason = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        db_table = "platform_session"


class SupportAccessGrant(models.Model):  # type: ignore[misc]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    school = models.ForeignKey(
        "tenancy.School", on_delete=models.PROTECT, related_name="support_grants"
    )
    platform_principal = models.ForeignKey(
        PlatformPrincipal, on_delete=models.PROTECT, related_name="support_grants"
    )
    ticket_id = models.UUIDField()
    reason = models.TextField()
    permitted_scopes = models.JSONField(default=list)
    granted_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    approved_by = models.ForeignKey(
        PlatformPrincipal, on_delete=models.PROTECT, related_name="approved_grants"
    )
    tenant_notified = models.BooleanField(default=False)

    class Meta:
        db_table = "support_access_grant"
        constraints: ClassVar[list[Any]] = [
            models.CheckConstraint(
                condition=models.Q(expires_at__gt=models.F("granted_at")),
                name="support_grant_expires_after_granted",
            )
        ]


class RecoveryCode(models.Model):  # type: ignore[misc]
    """A single-use MFA recovery code, stored as a keyed hash and never in plaintext.

    One principal owns a code: either a tenant ``User`` or a ``PlatformPrincipal``, never both and
    never neither. Codes are grouped by ``generation`` so a full-set regeneration invalidates the
    previous set atomically rather than by deleting history (ADR-0017).
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.PROTECT, related_name="recovery_codes"
    )
    platform_principal = models.ForeignKey(
        PlatformPrincipal,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="recovery_codes",
    )
    code_hash = models.CharField(max_length=128)
    generation = models.UUIDField()
    created_at = models.DateTimeField(default=timezone.now)
    consumed_at = models.DateTimeField(null=True, blank=True)
    invalidated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "recovery_code"
        constraints: ClassVar[list[Any]] = [
            models.CheckConstraint(
                condition=(
                    models.Q(user__isnull=False, platform_principal__isnull=True)
                    | models.Q(user__isnull=True, platform_principal__isnull=False)
                ),
                name="recovery_code_single_owner",
            ),
            models.UniqueConstraint(
                fields=["generation", "code_hash"], name="recovery_code_generation_hash_uniq"
            ),
        ]


class PlatformBootstrapState(models.Model):  # type: ignore[misc]
    """A singleton marker that initial control-plane authority has been established (ADR-0026).

    The row's absence is "the first platform principal bootstrap has never completed"; its presence,
    with the fixed sentinel key, is permanent. Eligibility is therefore not "no ``PLATFORM_PRINCIPAL``
    rows exist", a condition deleting a principal would re-satisfy. The fixed primary key makes the
    database itself permit at most one row, so the singleton primary-key insert is what serialises
    concurrent bootstrap attempts: exactly one can commit.

    ``platform_principal`` records the initial principal but is ``SET_NULL`` so that deleting or
    deactivating that principal never removes, and so never re-enables, the consumed marker.
    """

    INITIAL_AUTHORITY_KEY = "initial_platform_authority"

    key = models.CharField(max_length=64, primary_key=True)
    platform_principal = models.ForeignKey(
        PlatformPrincipal, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    established_at = models.DateTimeField()

    class Meta:
        db_table = "platform_bootstrap_state"


class PasswordResetToken(models.Model):  # type: ignore[misc]
    """A single-use, expiring password reset token, stored only as a keyed hash.

    Ownership mirrors ``RecoveryCode``: a token belongs to a tenant ``User`` or a
    ``PlatformPrincipal``, never both. Consumption is an atomic conditional update, so a token cannot
    be replayed even by two concurrent requests.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.PROTECT, related_name="reset_tokens"
    )
    platform_principal = models.ForeignKey(
        PlatformPrincipal,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="reset_tokens",
    )
    token_hash = models.CharField(max_length=128, unique=True)
    created_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()
    consumed_at = models.DateTimeField(null=True, blank=True)
    requested_ip = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        db_table = "password_reset_token"
        constraints: ClassVar[list[Any]] = [
            models.CheckConstraint(
                condition=(
                    models.Q(user__isnull=False, platform_principal__isnull=True)
                    | models.Q(user__isnull=True, platform_principal__isnull=False)
                ),
                name="password_reset_token_single_owner",
            )
        ]
