"""First-platform-principal bootstrap: the operator-only root of trust (ADR-0026).

This is the supported way the *first* ``PLATFORM_PRINCIPAL`` and its Platform Owner authority come to
exist. It is deliberately not reachable over HTTP: the trusted boundary is operator access to the
application host, exercised through the ``bootstrap_platform_owner`` management command. No public
registration, no browser session, no Django authentication-flag shortcut and no tenant-to-platform
escalation path exists here.

The one-time property is persisted, not inferred. ``PlatformBootstrapState`` is a singleton row whose
fixed primary key makes the database permit at most one, and it is written in the same transaction as
the principal. Success requires both that the marker was never written and that no platform principal
exists; deleting or deactivating the initial principal never removes the marker, so the ceremony cannot
be re-run. Two concurrent attempts are serialised by the singleton primary-key insert: one commits and
the other rolls back entirely.

The MFA ceremony keeps ADR-0016's mandatory platform factor intact. A secret is generated locally, the
operator proves possession with a current code that is verified by the existing kernel primitive, and
only then is the factor stored confirmed and encrypted by the deployment cipher. The secret and its
provisioning URI are never logged, persisted in plaintext or placed in an event payload.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import cast
from uuid import UUID

from django.contrib.auth import password_validation  # type: ignore[import-untyped]
from django.core.exceptions import ValidationError  # type: ignore[import-untyped]
from django.core.validators import validate_email  # type: ignore[import-untyped]
from django.db import IntegrityError, transaction  # type: ignore[import-untyped]

from platform_core.authorization.models import PlatformRole, PlatformRoleAssignment
from platform_core.authorization.roles import PLATFORM_OWNER_ROLE_ID
from platform_core.common.errors import KernelError
from platform_core.identity import authentication as auth
from platform_core.identity.mfa_services import EnrollmentMaterial, totp_otpauth_uri
from platform_core.identity.models import (
    PlatformBootstrapState,
    PlatformMfaFactor,
    PlatformPrincipal,
)

# The security-event emission points. The durable append-only audit sink (ADR-0007, SEC-065) is not
# installed, so this is an emission point and not a claim of durable storage (ADR-0026 section 7).
ESTABLISHED = "platform_bootstrap.established"
REFUSED = "platform_bootstrap.refused"


class BootstrapError(KernelError):
    """Base class for a refused bootstrap. The command turns it into a clear, non-secret message."""

    code = "bootstrap_error"


class BootstrapAlreadyEstablished(BootstrapError):
    """Initial authority was already established for this database; the ceremony is consumed."""

    code = "bootstrap_already_established"


class BootstrapControlPlaneNotInitial(BootstrapError):
    """A platform principal already exists, so the control plane is not in its initial state."""

    code = "bootstrap_control_plane_not_initial"


class BootstrapInputError(BootstrapError):
    """The operator supplied input that cannot establish authority."""

    code = "bootstrap_invalid_input"


class BootstrapPasswordError(BootstrapInputError):
    """The password does not satisfy the project password policy."""

    code = "bootstrap_invalid_password"


class BootstrapOtpError(BootstrapInputError):
    """The one-time code is not valid for the generated secret."""

    code = "bootstrap_invalid_otp"


class BootstrapUnavailable(BootstrapError):
    """The environment cannot run the ceremony (for example the secret cipher or role seed is absent)."""

    code = "bootstrap_unavailable"


@dataclass(frozen=True, slots=True)
class BootstrapEvent:
    """One non-secret security fact about the ceremony. No credential is ever a field."""

    action: str
    occurred_at: datetime
    principal_id: UUID | None
    reason: str = ""


BootstrapEventSink = Callable[[BootstrapEvent], None]


def _emit(
    sink: BootstrapEventSink | None,
    action: str,
    *,
    occurred_at: datetime,
    principal_id: UUID | None,
    reason: str = "",
) -> None:
    if sink is None:
        return
    sink(
        BootstrapEvent(
            action=action, occurred_at=occurred_at, principal_id=principal_id, reason=reason
        )
    )


def generate_enrollment_material(*, issuer: str, account: str) -> EnrollmentMaterial:
    """Generate a fresh TOTP secret and its provisioning URI for the one-time ceremony.

    The material is returned to the caller to display once at the trusted terminal and is never stored
    in plaintext. ``issuer`` comes from the branding layer, and ``account`` is the normalised operator
    email, so the URI matches the conventions browser enrollment already uses.
    """
    secret = auth.generate_totp_secret()
    return EnrollmentMaterial(
        secret=secret,
        otpauth_uri=totp_otpauth_uri(secret=secret, account=account, issuer=issuer),
    )


def normalise_email(value: str) -> str:
    """Lower-case and validate an email, raising the ceremony's input error rather than leaking a 500."""
    email = (value or "").strip().lower()
    try:
        validate_email(email)
    except ValidationError as exc:
        raise BootstrapInputError("a valid email address is required") from exc
    return email


def _validate_password(password: str, email: str) -> None:
    candidate = PlatformPrincipal(email=email)
    try:
        password_validation.validate_password(password, user=candidate)
    except ValidationError as exc:
        raise BootstrapPasswordError("password does not meet the password policy") from exc


def establish_initial_platform_owner(
    *,
    email: str,
    password: str,
    secret: str,
    totp: str,
    now: datetime,
    events_sink: BootstrapEventSink | None = None,
    cipher: auth.SecretCipher | None = None,
) -> PlatformPrincipal:
    """Establish the first platform principal, its confirmed factor and its Platform Owner role.

    All database writes happen in one transaction, after the password policy and the one-time code are
    checked, so a failure leaves no principal, no factor, no role assignment and no consumed marker. The
    caller owns the secret: it is verified here and stored only encrypted by ``enroll_totp``.
    """
    normalised = normalise_email(email)
    _validate_password(password, normalised)

    active_cipher = cipher if cipher is not None else auth.default_secret_cipher()
    if active_cipher is None:
        _emit(events_sink, REFUSED, occurred_at=now, principal_id=None, reason="mfa_unavailable")
        raise BootstrapUnavailable("the MFA secret cipher is not configured")

    matched = auth.match_totp(
        secret,
        totp,
        timestamp=now.timestamp(),
        drift_windows=auth.DEFAULT_POLICY.totp_drift_windows,
    )
    if matched is None:
        _emit(events_sink, REFUSED, occurred_at=now, principal_id=None, reason="invalid_otp")
        raise BootstrapOtpError("the one-time code is not valid")

    try:
        with transaction.atomic():
            # The singleton row is both the eligibility check and the serialisation point. A present row
            # means initial authority already exists; a missing row cannot be locked, so concurrency is
            # decided by the primary key on the insert below.
            if (
                PlatformBootstrapState.objects.select_for_update()
                .filter(pk=PlatformBootstrapState.INITIAL_AUTHORITY_KEY)
                .exists()
            ):
                _emit(
                    events_sink,
                    REFUSED,
                    occurred_at=now,
                    principal_id=None,
                    reason="already_established",
                )
                raise BootstrapAlreadyEstablished("initial platform authority already exists")

            if PlatformPrincipal.objects.exists():
                _emit(
                    events_sink,
                    REFUSED,
                    occurred_at=now,
                    principal_id=None,
                    reason="control_plane_not_initial",
                )
                raise BootstrapControlPlaneNotInitial(
                    "a platform principal already exists; use a clean database"
                )

            role = PlatformRole.objects.filter(id=PLATFORM_OWNER_ROLE_ID).first()
            if role is None:
                _emit(
                    events_sink,
                    REFUSED,
                    occurred_at=now,
                    principal_id=None,
                    reason="owner_role_missing",
                )
                raise BootstrapUnavailable("the Platform Owner role is not seeded")

            principal = cast(
                PlatformPrincipal,
                PlatformPrincipal.objects.create(
                    email=normalised,
                    password_hash=auth.hash_password(password),
                    status=PlatformPrincipal.Status.ACTIVE,
                ),
            )
            factor = PlatformMfaFactor(
                platform_principal=principal,
                type=PlatformMfaFactor.Type.TOTP,
                confirmed=False,
                secret_encrypted="",
            )
            auth.enroll_totp(factor, secret=secret, cipher=active_cipher)
            # The code that proved possession is spent: recording its step keeps the same one-time value
            # from being replayed at the first login inside its drift window.
            factor.last_totp_counter = matched
            factor.last_used_at = now
            factor.save()
            PlatformRoleAssignment.objects.create(platform_principal=principal, platform_role=role)
            PlatformBootstrapState.objects.create(
                key=PlatformBootstrapState.INITIAL_AUTHORITY_KEY,
                platform_principal=principal,
                established_at=now,
            )
    except IntegrityError as exc:
        # A concurrent ceremony won the singleton insert (or the unique email). This transaction rolled
        # back, so no partial authority survives.
        _emit(
            events_sink, REFUSED, occurred_at=now, principal_id=None, reason="concurrent_bootstrap"
        )
        raise BootstrapAlreadyEstablished("initial platform authority already exists") from exc

    _emit(events_sink, ESTABLISHED, occurred_at=now, principal_id=principal.id)
    return principal
