"""Self-service MFA lifecycle and step-up.

The kernel owns the cryptographic decisions (``authentication.py``); this service owns the workflow
around them: who may change a factor, what proves the change is intentional, and what is shown once
and never again. It is deliberately thin and plane-aware: every entry point receives the owner and the
plane from the *resolved session*, never from request input, so a factor enrolled on one plane cannot
be used to change or satisfy the other.

Security properties:

* A factor is never active because a secret was generated. ``initiate_totp_enrollment`` writes an
  unconfirmed row; only ``verify_totp_enrollment`` with a correct current code sets ``confirmed``.
* The provisioning secret leaves the service exactly once, in the initiate response. It never appears
  in another response, in a log, or in an audit payload.
* Adding a factor to an account that already has one, regenerating recovery codes and removing MFA all
  require a *fresh step-up* on the current session, so a stolen ordinary session cannot change the
  authentication posture. A tenant user without MFA yet proves possession with the current password.
* MFA removal revokes the owner's other sessions (``docs/architecture/04-AUTHENTICATION.md`` section 5)
  and invalidates every outstanding recovery code, so no partial MFA state survives.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, cast
from urllib.parse import quote, urlencode

from django.db import transaction  # type: ignore[import-untyped]

from platform_core.common.errors import ConflictError, ForbiddenError, NotFoundError
from platform_core.identity.authentication import (
    DEFAULT_POLICY,
    STEP_UP_REQUIRED,
    AuthPolicy,
    SecretCipher,
    build_recovery_codes,
    consume_mfa_attempt,
    consume_recovery_attempt,
    default_secret_cipher,
    generate_totp_secret,
    invalidate_recovery_generation,
    mark_step_up,
    owner_has_second_factor,
    require_step_up,
    verify_and_consume_factor_totp,
    verify_credential,
    verify_second_factor,
)
from platform_core.identity.models import (
    MfaFactor,
    PlatformMfaFactor,
    PlatformPrincipal,
    PlatformSession,
    RecoveryCode,
    Session,
    User,
)
from platform_core.identity.rate_limits import RateLimiter, RateLimitKey

_TOTP_PERIOD = 30
_TOTP_DIGITS = 6


@dataclass(frozen=True, slots=True)
class EnrollmentMaterial:
    """The one-time provisioning material for a pending factor.

    ``secret`` and ``otpauth_uri`` are returned by the initiate call and by nothing else. The caller
    must render them once and must not persist them.
    """

    secret: str
    otpauth_uri: str


def _cipher_or_fail(cipher: SecretCipher | None) -> SecretCipher:
    active = cipher if cipher is not None else default_secret_cipher()
    if active is None:
        raise ConflictError("MFA is not available")
    return active


def _owner_plane(
    session: Session | PlatformSession,
) -> tuple[User | PlatformPrincipal, bool]:
    """Resolve the owner and plane from the session type, never from request input."""
    if isinstance(session, PlatformSession):
        return session.platform_principal, True
    return session.user, False


def _account_label(owner: User | PlatformPrincipal) -> str:
    return str(owner.email)


def totp_otpauth_uri(*, secret: str, account: str, issuer: str) -> str:
    """Build an RFC 6238 provisioning URI. ``issuer`` comes from branding, never a kernel literal.

    Public because the operator bootstrap ceremony (``platform_bootstrap.py``) renders the same URI
    before any session or owner record exists, and one URI builder is what keeps the two flows (browser
    enrollment and local ceremony) from drifting apart.
    """
    label = quote(f"{issuer}:{account}", safe="")
    params = urlencode(
        {
            "secret": secret,
            "issuer": issuer,
            "algorithm": "SHA1",
            "digits": _TOTP_DIGITS,
            "period": _TOTP_PERIOD,
        }
    )
    return f"otpauth://totp/{label}?{params}"


def initiate_totp_enrollment(
    *,
    owner: User | PlatformPrincipal,
    is_platform: bool,
    session: Session | PlatformSession,
    now: datetime,
    issuer: str,
    password: str = "",
    cipher: SecretCipher | None = None,
    policy: AuthPolicy = DEFAULT_POLICY,
) -> EnrollmentMaterial:
    """Start TOTP enrollment and return the provisioning material once.

    An owner that already holds a factor must present a fresh step-up; an owner without one (tenant
    users only, since platform MFA is mandatory at login) must re-enter the current password. The
    stored factor is unconfirmed, so a generated secret grants nothing until a code is verified.
    """
    active_cipher = _cipher_or_fail(cipher)
    if owner_has_second_factor(owner=owner, is_platform=is_platform):
        require_step_up(session, now=now, max_age=policy.step_up_max_age)
    elif is_platform:
        # A platform principal without a factor cannot have a session; fail closed rather than
        # accepting a password as sufficient to add one.
        raise ForbiddenError(STEP_UP_REQUIRED)
    else:
        if not verify_credential(cast("User", owner), password):
            raise ForbiddenError("reauth_required")

    secret = generate_totp_secret()
    with transaction.atomic():
        _pending_queryset(owner=owner, is_platform=is_platform).delete()
        _new_pending_factor(
            owner=owner, is_platform=is_platform, secret=secret, cipher=active_cipher
        ).save()
    return EnrollmentMaterial(
        secret=secret,
        otpauth_uri=totp_otpauth_uri(secret=secret, account=_account_label(owner), issuer=issuer),
    )


def verify_totp_enrollment(
    *,
    owner: User | PlatformPrincipal,
    is_platform: bool,
    code: str,
    now: datetime,
    limiter: RateLimiter,
    keys: RateLimitKey,
    cipher: SecretCipher | None = None,
    policy: AuthPolicy = DEFAULT_POLICY,
) -> None:
    """Activate a pending factor only when the owner proves possession with a current code."""
    pending = _pending_factor(owner=owner, is_platform=is_platform)
    if pending is None:
        raise NotFoundError("not found")
    consume_mfa_attempt(limiter, keys, account=_account_label(owner), now=now, policy=policy)
    active_cipher = _cipher_or_fail(cipher)
    if not verify_and_consume_factor_totp(
        pending, code, cipher=active_cipher, now=now, policy=policy
    ):
        raise ForbiddenError("mfa_verification_failed")
    pending.confirmed = True
    pending.save(update_fields=["confirmed", "last_totp_counter", "last_used_at"])


def regenerate_recovery_codes(
    *,
    owner: User | PlatformPrincipal,
    is_platform: bool,
    session: Session | PlatformSession,
    now: datetime,
    policy: AuthPolicy = DEFAULT_POLICY,
) -> list[str]:
    """Return a fresh generation of recovery codes and invalidate the previous ones.

    The plaintext codes are returned exactly once. They are stored only as keyed hashes and the
    previous generation is invalidated in the same transaction, so an old sheet stops working the
    moment a new one is issued.
    """
    require_step_up(session, now=now, max_age=policy.step_up_max_age)
    if not owner_has_second_factor(owner=owner, is_platform=is_platform):
        raise ConflictError("mfa_not_enrolled")
    rows, plain = build_recovery_codes(
        owner=owner, count=policy.recovery_code_count, is_platform=is_platform, now=now
    )
    with transaction.atomic():
        invalidate_recovery_generation(owner=owner, is_platform=is_platform, now=now)
        RecoveryCode.objects.bulk_create(rows)
    return plain


def disable_mfa(
    *,
    owner: User | PlatformPrincipal,
    is_platform: bool,
    session: Session | PlatformSession,
    now: datetime,
    policy: AuthPolicy = DEFAULT_POLICY,
) -> None:
    """Remove MFA for the owner. Requires fresh step-up and revokes the owner's other sessions."""
    require_step_up(session, now=now, max_age=policy.step_up_max_age)
    if not owner_has_second_factor(owner=owner, is_platform=is_platform):
        raise ConflictError("mfa_not_enrolled")
    with transaction.atomic():
        _own_factors(owner=owner, is_platform=is_platform).update(
            confirmed=False, secret_encrypted="", last_totp_counter=None, last_used_at=None
        )
        invalidate_recovery_generation(owner=owner, is_platform=is_platform, now=now)
        if is_platform:
            PlatformSession.objects.filter(
                platform_principal=owner, revoked_at__isnull=True
            ).exclude(pk=session.pk).update(revoked_at=now, revoked_reason="mfa_removed")
        else:
            Session.objects.filter(user=owner, revoked_at__isnull=True).exclude(
                pk=session.pk
            ).update(revoked_at=now, revoked_reason="mfa_removed")
    # The current session was minted with MFA. Its assurance must fall with the factor, or it would
    # keep satisfying sensitive permissions after the factor it was based on is gone.
    session.mfa_satisfied = False
    session.step_up_at = None
    session.save(update_fields=["mfa_satisfied", "step_up_at"])


def perform_step_up(
    *,
    session: Session | PlatformSession,
    now: datetime,
    totp: str = "",
    recovery_code: str = "",
    limiter: RateLimiter,
    keys: RateLimitKey,
    cipher: SecretCipher | None = None,
    policy: AuthPolicy = DEFAULT_POLICY,
) -> datetime:
    """Satisfy a step-up challenge with a fresh proof of the owner's strongest factor.

    The owner and plane are read from the session. A wrong, missing or replayed code, or a factor that
    does not belong to this session's owner, is refused with the same step-up-required signal, so the
    endpoint does not disclose which factor was wrong. A session that already has fresh step-up may
    refresh it; this does not widen permissions.
    """
    owner, is_platform = _owner_plane(session)
    account = _account_label(owner)
    consume_mfa_attempt(limiter, keys, account=account, now=now, policy=policy)
    if recovery_code.strip():
        consume_recovery_attempt(limiter, keys, account=account, now=now, policy=policy)
    if not owner_has_second_factor(
        owner=owner, is_platform=is_platform
    ) or not verify_second_factor(
        owner=owner,
        is_platform=is_platform,
        now=now,
        totp=totp,
        recovery_code=recovery_code,
        cipher=cipher,
        policy=policy,
    ):
        raise ForbiddenError(STEP_UP_REQUIRED)
    mark_step_up(session, now=now)
    session.mfa_satisfied = True
    session.save(update_fields=["step_up_at", "mfa_satisfied"])
    return now


# --------------------------------------------------------------------------------------------------
# Small model-shape helpers. Branching keeps the two planes' tables explicit rather than untyped.
# --------------------------------------------------------------------------------------------------


def _pending_queryset(*, owner: User | PlatformPrincipal, is_platform: bool) -> Any:
    if is_platform:
        return PlatformMfaFactor.objects.filter(
            platform_principal=owner, confirmed=False, type=PlatformMfaFactor.Type.TOTP
        )
    return MfaFactor.objects.filter(user=owner, confirmed=False, type=MfaFactor.Type.TOTP)


def _pending_factor(
    *, owner: User | PlatformPrincipal, is_platform: bool
) -> MfaFactor | PlatformMfaFactor | None:
    if is_platform:
        return cast(
            "PlatformMfaFactor | None",
            PlatformMfaFactor.objects.filter(
                platform_principal=owner, confirmed=False, type=PlatformMfaFactor.Type.TOTP
            ).first(),
        )
    return cast(
        "MfaFactor | None",
        MfaFactor.objects.filter(user=owner, confirmed=False, type=MfaFactor.Type.TOTP).first(),
    )


def _own_factors(*, owner: User | PlatformPrincipal, is_platform: bool) -> Any:
    if is_platform:
        return PlatformMfaFactor.objects.filter(platform_principal=owner)
    return MfaFactor.objects.filter(user=owner)


def _new_pending_factor(
    *,
    owner: User | PlatformPrincipal,
    is_platform: bool,
    secret: str,
    cipher: SecretCipher,
) -> MfaFactor | PlatformMfaFactor:
    if is_platform:
        return PlatformMfaFactor(
            platform_principal=cast("PlatformPrincipal", owner),
            type=PlatformMfaFactor.Type.TOTP,
            confirmed=False,
            secret_encrypted=cipher.encrypt(secret),
        )
    return MfaFactor(
        user=cast("User", owner),
        type=MfaFactor.Type.TOTP,
        confirmed=False,
        secret_encrypted=cipher.encrypt(secret),
    )
