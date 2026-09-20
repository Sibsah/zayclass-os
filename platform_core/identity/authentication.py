"""Authentication kernel: password verification, sessions, step-up, MFA, reset and throttling.

This module is the *policy* of authentication. It is deliberately database-light so the security
properties can be exercised without a database, and so every decision has one implementation:

* Password material is never reversible. ``hash_password`` delegates to Django's configured hasher,
  which is Argon2id in every non-test environment, and ``verify_credential`` performs the same work
  for an unknown account as for a known one, so timing does not disclose existence (SEC-015).
* A session is a server-side row. The bearer token is returned once and stored only as a digest, so a
  database read yields nothing replayable and revocation is a row write rather than a denylist
  (``docs/architecture/04-AUTHENTICATION.md`` section 5).
* Ordinary login, even with MFA, is not step-up. Only ``mark_step_up`` moves ``step_up_at``, and an
  operation declares its own maximum age.
* Each authentication surface has its own rate-limit namespace, and the account-wide key carries no
  tenant, so changing the school on a login form does not reset the counter (SEC-016, SEC-020,
  SEC-064).
* MFA recovery and password reset use single-use material stored as a keyed hash. A reset never
  disables MFA and never leaves other sessions live (SEC-017, SEC-062).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol, cast
from uuid import UUID, uuid4

from django.conf import settings  # type: ignore[import-untyped]
from django.contrib.auth.hashers import (  # type: ignore[import-untyped]
    check_password,
    identify_hasher,
    make_password,
)
from django.db import transaction  # type: ignore[import-untyped]

from platform_core.common.errors import (
    RateLimitedError,
    StepUpRequiredError,
    UnauthorizedError,
)
from platform_core.identity.models import (
    MfaFactor,
    PasswordResetToken,
    PlatformMfaFactor,
    PlatformPrincipal,
    PlatformSession,
    RecoveryCode,
    Session,
    User,
)
from platform_core.identity.rate_limits import LimitStatus, RateLimiter, RateLimitKey

UNIFORM_AUTH_FAILURE = "invalid_credentials"
STEP_UP_REQUIRED = "step_up_required"
MFA_REQUIRED = "mfa_required"

# A well-formed but unusable digest. Verifying against it costs the same as a real hash, so the
# unknown-account branch is not a fast path a remote caller can time (SEC-015).
_DUMMY_PASSWORD_HASH = (
    "argon2$argon2id$v=19$m=102400,t=2,p=8$"  # noqa: S105 - a fixed unusable digest
    "c29tZS1zdGF0aWMtc2FsdA$MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA"
)

_RECOVERY_ALPHABET = "".join(c for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567" if c not in "IO")


def utcnow() -> datetime:
    return datetime.now(UTC)


# --------------------------------------------------------------------------------------------------
# Password material (SEC-014, SEC-015)
# --------------------------------------------------------------------------------------------------


def hash_password(password: str) -> str:
    """Hash with the configured hasher (Argon2id outside tests). Never reversible."""
    return str(make_password(password))


def password_matches(password: str, encoded: str) -> bool:
    try:
        return bool(check_password(password, encoded))
    except (ValueError, TypeError):
        return False


def password_needs_rehash(encoded: str) -> bool:
    """True when the stored digest was not produced by Argon2id.

    The caller rehashes at next successful login, which keeps "rehash on parameter change at next
    login" true without forcing a rotation.
    """
    try:
        hasher = identify_hasher(encoded)
    except Exception:
        return True
    return bool(hasher.algorithm != "argon2")


def verify_credential(user: User | None, password: str) -> bool:
    """Return True only for an active account whose password matches.

    A suspended account still performs the hash comparison, so suspension is not distinguishable
    from a wrong password by timing. ``user is None`` also performs a comparison against a dummy.
    """
    encoded = user.password_hash if user is not None else _DUMMY_PASSWORD_HASH
    matched = password_matches(password, encoded)
    if user is None or not matched:
        return False
    return bool(user.status == User.Status.ACTIVE)


def verify_principal_credential(principal: PlatformPrincipal | None, password: str) -> bool:
    encoded = principal.password_hash if principal is not None else _DUMMY_PASSWORD_HASH
    matched = password_matches(password, encoded)
    if principal is None or not matched:
        return False
    return bool(principal.status == PlatformPrincipal.Status.ACTIVE)


def credential_error() -> UnauthorizedError:
    return UnauthorizedError(UNIFORM_AUTH_FAILURE)


# --------------------------------------------------------------------------------------------------
# Opaque tokens: high-entropy bearer material, stored as a digest only.
# --------------------------------------------------------------------------------------------------


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def issue_token() -> tuple[str, str]:
    """Return ``(raw_token, digest)``. Only the digest is persisted."""
    raw = secrets.token_urlsafe(32)
    return raw, token_digest(raw)


def token_matches(raw_token: str, stored_digest: str) -> bool:
    return hmac.compare_digest(token_digest(raw_token), stored_digest)


# --------------------------------------------------------------------------------------------------
# Session construction and validity (SEC-061, PRM-059)
# --------------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AuthPolicy:
    session_ttl: timedelta = timedelta(hours=12)
    platform_session_ttl: timedelta = timedelta(hours=4)
    idle_timeout: timedelta = timedelta(hours=2)
    step_up_max_age: timedelta = timedelta(minutes=5)
    totp_drift_windows: int = 1
    recovery_code_count: int = 10
    reset_ttl: timedelta = timedelta(minutes=30)
    login_window: timedelta = timedelta(minutes=15)
    account_login_limit: int = 10
    source_login_limit: int = 30
    reset_window: timedelta = timedelta(minutes=60)
    reset_limit: int = 5
    mfa_window: timedelta = timedelta(minutes=5)
    mfa_attempt_limit: int = 5


DEFAULT_POLICY = AuthPolicy()


def build_tenant_session(
    *,
    user: User,
    school_id: UUID | None,
    now: datetime,
    ttl: timedelta,
    device_label: str = "",
    mfa_satisfied: bool = False,
) -> tuple[Session, str]:
    """Create an unsaved session and its one-time bearer token.

    ``step_up_at`` stays ``None``: ordinary login, MFA or not, is not a step-up.
    """
    raw_token, digest = issue_token()
    session = Session(
        id=uuid4(),
        user=user,
        active_school_id=school_id,
        device_label=device_label,
        expires_at=now + ttl,
        created_at=now,
        last_seen_at=now,
        token_hash=digest,
        mfa_satisfied=mfa_satisfied,
    )
    return session, raw_token


def build_platform_session(
    *,
    principal: PlatformPrincipal,
    now: datetime,
    ttl: timedelta,
    device_label: str = "",
    mfa_satisfied: bool = True,
) -> tuple[PlatformSession, str]:
    raw_token, digest = issue_token()
    session = PlatformSession(
        id=uuid4(),
        platform_principal=principal,
        device_label=device_label,
        expires_at=now + ttl,
        created_at=now,
        last_seen_at=now,
        token_hash=digest,
        mfa_satisfied=mfa_satisfied,
    )
    return session, raw_token


def session_expired(
    session: Session | PlatformSession, *, now: datetime, idle_timeout: timedelta
) -> bool:
    if session.revoked_at is not None or session.expires_at <= now:
        return True
    return session.last_seen_at is not None and now - session.last_seen_at > idle_timeout


def revoke_session(session: Session | PlatformSession, *, now: datetime, reason: str) -> None:
    """Revoke one session. Revocation is a row write, so it is immediate and real."""
    session.revoked_at = now
    session.revoked_reason = reason


# --------------------------------------------------------------------------------------------------
# Step-up
# --------------------------------------------------------------------------------------------------


def mark_step_up(session: Session | PlatformSession, *, now: datetime) -> None:
    """Record a completed step-up. Only this moves ``step_up_at``."""
    session.step_up_at = now


def has_fresh_step_up(
    session: Session | PlatformSession, *, now: datetime, max_age: timedelta
) -> bool:
    if session.step_up_at is None:
        return False
    stamped = session.step_up_at
    if stamped.tzinfo is None:
        stamped = stamped.replace(tzinfo=UTC)
    return bool(now - stamped <= max_age)


def require_step_up(
    session: Session | PlatformSession, *, now: datetime, max_age: timedelta
) -> None:
    if not has_fresh_step_up(session, now=now, max_age=max_age):
        raise StepUpRequiredError(STEP_UP_REQUIRED)


# --------------------------------------------------------------------------------------------------
# Secret encryption port (TOTP secrets encrypted at rest, section 3)
# --------------------------------------------------------------------------------------------------


class SecretCipher(Protocol):
    def encrypt(self, plaintext: str) -> str: ...

    def decrypt(self, token: str) -> str: ...


_SECRET_CIPHER: SecretCipher | None = None


def default_secret_cipher() -> SecretCipher | None:
    """The process cipher the composition root installs at startup.

    This is the single seam a deployment adapter replaces, so the kernel can verify an enrolled TOTP
    factor without knowing how encryption is done. It is ``None`` until wired: a factor then fails
    closed rather than being trusted.
    """
    return _SECRET_CIPHER


def configure_secret_cipher(cipher: SecretCipher | None) -> None:
    """Install the deployment cipher. Called by a startup wiring point, never by the kernel."""
    global _SECRET_CIPHER
    _SECRET_CIPHER = cipher


# --------------------------------------------------------------------------------------------------
# TOTP, RFC 6238 (SEC-062, SEC-063)
# --------------------------------------------------------------------------------------------------


def generate_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _decode_secret(secret: str) -> bytes:
    padded = secret.upper() + "=" * (-len(secret) % 8)
    return base64.b32decode(padded, casefold=True)


def totp_code(secret: str, *, timestamp: float, digits: int = 6, period: int = 30) -> str:
    counter = int(timestamp // period)
    digest = hmac.new(_decode_secret(secret), struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    truncated = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(truncated % (10**digits)).zfill(digits)


def match_totp(
    secret: str,
    code: str,
    *,
    timestamp: float,
    digits: int = 6,
    period: int = 30,
    drift_windows: int = 1,
) -> int | None:
    """Return the RFC 6238 time step the code matches, or ``None``.

    Exposing the matched step lets a caller refuse a replay: a code whose step is not strictly newer
    than the factor's last accepted step is the same one-time value presented again.
    """
    if not code or not code.isdigit():
        return None
    for offset in range(-drift_windows, drift_windows + 1):
        counter = int((timestamp + offset * period) // period)
        if hmac.compare_digest(
            totp_code(secret, timestamp=timestamp + offset * period, digits=digits, period=period),
            code,
        ):
            return counter
    return None


def verify_totp(
    secret: str,
    code: str,
    *,
    timestamp: float,
    digits: int = 6,
    period: int = 30,
    drift_windows: int = 1,
) -> bool:
    return (
        match_totp(
            secret,
            code,
            timestamp=timestamp,
            digits=digits,
            period=period,
            drift_windows=drift_windows,
        )
        is not None
    )


def enroll_totp(
    factor: MfaFactor | PlatformMfaFactor, *, secret: str, cipher: SecretCipher
) -> None:
    """Confirm a TOTP factor, storing only the encrypted secret."""
    factor.type = MfaFactor.Type.TOTP
    factor.confirmed = True
    factor.secret_encrypted = cipher.encrypt(secret)
    factor.last_used_at = None


def verify_factor_totp(
    factor: MfaFactor | PlatformMfaFactor,
    code: str,
    *,
    cipher: SecretCipher,
    now: datetime,
    policy: AuthPolicy = DEFAULT_POLICY,
) -> bool:
    return verify_totp(
        cipher.decrypt(factor.secret_encrypted),
        code,
        timestamp=now.timestamp(),
        drift_windows=policy.totp_drift_windows,
    )


def verify_and_consume_factor_totp(
    factor: MfaFactor | PlatformMfaFactor,
    code: str,
    *,
    cipher: SecretCipher,
    now: datetime,
    policy: AuthPolicy = DEFAULT_POLICY,
) -> bool:
    """Verify a TOTP code and advance the factor's replay counter.

    The counter is compared in memory and persisted by the caller, so a code accepted once cannot be
    accepted again for the same factor even inside the drift window.
    """
    matched = match_totp(
        cipher.decrypt(factor.secret_encrypted),
        code,
        timestamp=now.timestamp(),
        drift_windows=policy.totp_drift_windows,
    )
    if matched is None:
        return False
    if factor.last_totp_counter is not None and matched <= factor.last_totp_counter:
        return False
    factor.last_totp_counter = matched
    factor.last_used_at = now
    return True


# --------------------------------------------------------------------------------------------------
# Recovery codes (SEC-062)
# --------------------------------------------------------------------------------------------------


def _recovery_key() -> bytes:
    return str(settings.SECRET_KEY).encode("utf-8")


def recovery_code_digest(code: str) -> str:
    """Keyed hash. Recovery codes are short, so a plain digest would be enumerable offline."""
    normalized = code.strip().upper().replace("-", "").replace(" ", "")
    return hmac.new(_recovery_key(), normalized.encode("ascii"), hashlib.sha256).hexdigest()


def generate_recovery_codes(count: int) -> list[str]:
    codes: list[str] = []
    for _ in range(count):
        raw = "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(12))
        codes.append("-".join(raw[i : i + 4] for i in range(0, 12, 4)))
    return codes


def build_recovery_codes(
    *,
    owner: User | PlatformPrincipal,
    count: int,
    is_platform: bool,
    now: datetime,
) -> tuple[list[RecoveryCode], list[str]]:
    """Create a fresh generation of codes. The raw codes are returned exactly once."""
    generation = uuid4()
    plain = generate_recovery_codes(count)
    rows = [
        RecoveryCode(
            id=uuid4(),
            user=None if is_platform else owner,
            platform_principal=owner if is_platform else None,
            code_hash=recovery_code_digest(code),
            generation=generation,
            created_at=now,
        )
        for code in plain
    ]
    return rows, plain


# --------------------------------------------------------------------------------------------------
# Rate limiting (SEC-016, SEC-020, SEC-064)
# --------------------------------------------------------------------------------------------------


def _assert_allowed(status: LimitStatus, *, surface: str) -> None:
    if not status.allowed:
        raise RateLimitedError(
            f"{surface} is temporarily unavailable", retry_after_seconds=status.retry_after_seconds
        )


def consume_login_attempt(
    limiter: RateLimiter,
    keys: RateLimitKey,
    *,
    account: str,
    now: datetime,
    policy: AuthPolicy,
) -> None:
    """Apply the account-wide limit. Keyed with no tenant, so a school change cannot evade it."""
    _assert_allowed(
        limiter.hit(
            keys.for_account(account=account),
            limit=policy.account_login_limit,
            window=policy.login_window,
            now=now,
        ),
        surface="login",
    )


def consume_source_attempt(
    limiter: RateLimiter,
    keys: RateLimitKey,
    *,
    address: str,
    now: datetime,
    policy: AuthPolicy,
) -> None:
    _assert_allowed(
        limiter.hit(
            keys.for_ip(address=address),
            limit=policy.source_login_limit,
            window=policy.login_window,
            now=now,
        ),
        surface="login",
    )


def consume_surface_attempt(
    limiter: RateLimiter,
    key: str,
    *,
    limit: int,
    window: timedelta,
    now: datetime,
    surface: str,
) -> None:
    _assert_allowed(limiter.hit(key, limit=limit, window=window, now=now), surface=surface)


def consume_mfa_attempt(
    limiter: RateLimiter,
    keys: RateLimitKey,
    *,
    account: str,
    now: datetime,
    policy: AuthPolicy,
) -> None:
    """Cap MFA verification attempts per account, independently of the password surface (SEC-064)."""
    consume_surface_attempt(
        limiter,
        keys.for_mfa(account=account),
        limit=policy.mfa_attempt_limit,
        window=policy.mfa_window,
        now=now,
        surface="mfa",
    )


def consume_recovery_attempt(
    limiter: RateLimiter,
    keys: RateLimitKey,
    *,
    account: str,
    now: datetime,
    policy: AuthPolicy,
) -> None:
    """Cap recovery-code attempts independently of TOTP verification (SEC-064)."""
    consume_surface_attempt(
        limiter,
        keys.for_recovery(account=account),
        limit=policy.mfa_attempt_limit,
        window=policy.mfa_window,
        now=now,
        surface="recovery",
    )


def clear_login_failures(limiter: RateLimiter, keys: RateLimitKey, *, account: str) -> None:
    limiter.reset(keys.for_account(account=account))


# --------------------------------------------------------------------------------------------------
# Persistence services. Thin, transactional, and the only functions that write.
# --------------------------------------------------------------------------------------------------


def tenant_login(
    *,
    email: str,
    password: str,
    school_id: UUID | None,
    now: datetime,
    limiter: RateLimiter,
    keys: RateLimitKey,
    policy: AuthPolicy = DEFAULT_POLICY,
    source_address: str = "",
    device_label: str = "",
    totp: str = "",
    recovery_code: str = "",
    cipher: SecretCipher | None = None,
) -> tuple[Session, str, User]:
    """Authenticate a tenant credential and issue a session.

    Every failure path raises the same error. The school is taken from the request body and
    validated against an active membership, so a tenant credential cannot authenticate against
    another school's membership.
    """
    account = (email or "").strip().lower()
    consume_login_attempt(limiter, keys, account=account, now=now, policy=policy)
    if source_address:
        consume_source_attempt(limiter, keys, address=source_address, now=now, policy=policy)
    if school_id is not None:
        consume_surface_attempt(
            limiter,
            keys.for_login(school_id=school_id, account=account),
            limit=policy.account_login_limit,
            window=policy.login_window,
            now=now,
            surface="login",
        )

    user = cast("User | None", User.objects.filter(email__iexact=account).first())
    if user is None or not verify_credential(user, password):
        raise credential_error()
    if school_id is None:
        raise credential_error()
    membership = user.memberships.filter(school_id=school_id, status="active").first()
    if membership is None:
        raise credential_error()

    mfa_satisfied = False
    factors = list(
        cast("list[MfaFactor]", user.mfa_factors.filter(confirmed=True, type=MfaFactor.Type.TOTP))
    )
    if factors:
        if not verify_second_factor(
            owner=user,
            is_platform=False,
            now=now,
            totp=totp,
            recovery_code=recovery_code,
            cipher=cipher,
            policy=policy,
        ):
            raise credential_error()
        mfa_satisfied = True

    session, raw_token = build_tenant_session(
        user=user,
        school_id=school_id,
        now=now,
        ttl=policy.session_ttl,
        device_label=device_label,
        mfa_satisfied=mfa_satisfied,
    )
    with transaction.atomic():
        session.save()
        User.objects.filter(pk=user.pk).update(last_login_at=now)
    clear_login_failures(limiter, keys, account=account)
    return session, raw_token, user


def platform_login(
    *,
    email: str,
    password: str,
    now: datetime,
    limiter: RateLimiter,
    keys: RateLimitKey,
    policy: AuthPolicy = DEFAULT_POLICY,
    source_address: str = "",
    device_label: str = "",
    totp: str = "",
    recovery_code: str = "",
    cipher: SecretCipher | None = None,
) -> tuple[PlatformSession, str, PlatformPrincipal]:
    """Authenticate a platform credential. Platform MFA is mandatory, with no exception path.

    A platform principal that holds no confirmed factor and no recovery code is refused: password
    alone never yields a session (``docs/architecture/04-AUTHENTICATION.md`` section 4, section 9).
    An unknown principal, a wrong password, an absent factor and a wrong code all raise the same
    uniform failure, so login is not an oracle for which factor was wrong.
    """
    account = (email or "").strip().lower()
    consume_login_attempt(limiter, keys, account=account, now=now, policy=policy)
    if source_address:
        consume_source_attempt(limiter, keys, address=source_address, now=now, policy=policy)

    principal = cast(
        "PlatformPrincipal | None",
        PlatformPrincipal.objects.filter(email__iexact=account).first(),
    )
    if principal is None or not verify_principal_credential(principal, password):
        raise credential_error()
    if not owner_has_second_factor(owner=principal, is_platform=True):
        raise credential_error()
    if not verify_second_factor(
        owner=principal,
        is_platform=True,
        now=now,
        totp=totp,
        recovery_code=recovery_code,
        cipher=cipher,
        policy=policy,
    ):
        raise credential_error()

    session, raw_token = build_platform_session(
        principal=principal,
        now=now,
        ttl=policy.platform_session_ttl,
        device_label=device_label,
        mfa_satisfied=True,
    )
    with transaction.atomic():
        session.save()
        PlatformPrincipal.objects.filter(pk=principal.pk).update(last_login_at=now)
    clear_login_failures(limiter, keys, account=account)
    return session, raw_token, principal


def resolve_tenant_session(
    raw_token: str, *, now: datetime, policy: AuthPolicy = DEFAULT_POLICY
) -> Session:
    """Resolve a bearer token to a live session, or raise the uniform failure."""
    digest = token_digest(raw_token)
    session = cast(
        "Session | None",
        Session.objects.filter(token_hash=digest).select_related("user").first(),
    )
    if session is None:
        raise credential_error()
    if session_expired(session, now=now, idle_timeout=policy.idle_timeout):
        raise credential_error()
    if session.user.status != User.Status.ACTIVE:
        raise credential_error()
    Session.objects.filter(pk=session.pk).update(last_seen_at=now)
    session.last_seen_at = now
    return session


def resolve_platform_session(
    raw_token: str, *, now: datetime, policy: AuthPolicy = DEFAULT_POLICY
) -> PlatformSession:
    digest = token_digest(raw_token)
    session = cast(
        "PlatformSession | None",
        PlatformSession.objects.filter(token_hash=digest)
        .select_related("platform_principal")
        .first(),
    )
    if session is None:
        raise credential_error()
    if session_expired(session, now=now, idle_timeout=policy.idle_timeout):
        raise credential_error()
    if session.platform_principal.status != PlatformPrincipal.Status.ACTIVE:
        raise credential_error()
    PlatformSession.objects.filter(pk=session.pk).update(last_seen_at=now)
    session.last_seen_at = now
    return session


def session_inventory(user: User) -> list[Session]:
    return list(cast("list[Session]", Session.objects.filter(user=user).order_by("-last_seen_at")))


def platform_session_inventory(principal: PlatformPrincipal) -> list[PlatformSession]:
    return list(
        cast(
            "list[PlatformSession]",
            PlatformSession.objects.filter(platform_principal=principal).order_by("-last_seen_at"),
        )
    )


def revoke_one_session(
    session: Session | PlatformSession, *, now: datetime, reason: str = "user_revoked"
) -> None:
    revoke_session(session, now=now, reason=reason)
    session.save(update_fields=["revoked_at", "revoked_reason"])


def revoke_other_sessions(
    *,
    user: User,
    keep_session_id: UUID | None,
    now: datetime,
    reason: str,
) -> int:
    """Revoke every live session for a user except optionally the one named.

    Used by credential change and MFA change: the current session survives only when the caller
    names it, so a stolen session cannot outlive the credential it was minted from.
    """
    queryset = Session.objects.filter(user=user, revoked_at__isnull=True)
    if keep_session_id is not None:
        queryset = queryset.exclude(pk=keep_session_id)
    return int(queryset.update(revoked_at=now, revoked_reason=reason))


def consume_recovery_code(
    *,
    code: str,
    owner: User | PlatformPrincipal,
    is_platform: bool,
    now: datetime,
) -> bool:
    """Consume one recovery code. Single-use is enforced by a conditional update, not by a read."""
    digest = recovery_code_digest(code)
    owner_filter = {"platform_principal": owner} if is_platform else {"user": owner}
    updated = RecoveryCode.objects.filter(
        code_hash=digest,
        consumed_at__isnull=True,
        invalidated_at__isnull=True,
        **owner_filter,
    ).update(consumed_at=now)
    return bool(updated == 1)


def invalidate_recovery_generation(
    *,
    owner: User | PlatformPrincipal,
    is_platform: bool,
    now: datetime,
) -> int:
    """Invalidate every outstanding recovery code, e.g. after an MFA reset."""
    owner_filter = {"platform_principal": owner} if is_platform else {"user": owner}
    return int(
        RecoveryCode.objects.filter(
            consumed_at__isnull=True, invalidated_at__isnull=True, **owner_filter
        ).update(invalidated_at=now)
    )


# --------------------------------------------------------------------------------------------------
# Second-factor verification shared by login and step-up
# --------------------------------------------------------------------------------------------------


def verify_second_factor(
    *,
    owner: User | PlatformPrincipal,
    is_platform: bool,
    now: datetime,
    totp: str = "",
    recovery_code: str = "",
    cipher: SecretCipher | None = None,
    policy: AuthPolicy = DEFAULT_POLICY,
) -> bool:
    """Verify a TOTP code or a recovery code for one owner on one plane.

    TOTP is attempted first and its replay counter is advanced on success; a recovery code is consumed
    exactly once. The owner and plane come from the resolved session, never from request input, so a
    factor enrolled on one plane can never satisfy the other. A missing code, a wrong code and a
    replayed code are all a plain ``False``, which the caller turns into the same uniform failure.
    """
    owner_filter: dict[str, Any] = {"platform_principal": owner} if is_platform else {"user": owner}
    if totp.strip():
        active_cipher = cipher if cipher is not None else default_secret_cipher()
        if active_cipher is not None:
            factors: list[MfaFactor | PlatformMfaFactor]
            if is_platform:
                factors = list(
                    PlatformMfaFactor.objects.filter(
                        confirmed=True, type=PlatformMfaFactor.Type.TOTP, **owner_filter
                    )
                )
            else:
                factors = list(
                    MfaFactor.objects.filter(
                        confirmed=True, type=MfaFactor.Type.TOTP, **owner_filter
                    )
                )
            for factor in factors:
                if verify_and_consume_factor_totp(
                    factor, totp.strip(), cipher=active_cipher, now=now, policy=policy
                ):
                    factor.save(update_fields=["last_totp_counter", "last_used_at"])
                    return True
    if recovery_code.strip():
        return consume_recovery_code(
            code=recovery_code, owner=owner, is_platform=is_platform, now=now
        )
    return False


def owner_has_second_factor(*, owner: User | PlatformPrincipal, is_platform: bool) -> bool:
    """True when the owner holds a confirmed TOTP factor or an unused recovery code."""
    owner_filter = {"platform_principal": owner} if is_platform else {"user": owner}
    if is_platform:
        if PlatformMfaFactor.objects.filter(
            confirmed=True, type=PlatformMfaFactor.Type.TOTP, **owner_filter
        ).exists():
            return True
    elif MfaFactor.objects.filter(
        confirmed=True, type=MfaFactor.Type.TOTP, **owner_filter
    ).exists():
        return True
    return bool(
        RecoveryCode.objects.filter(
            consumed_at__isnull=True, invalidated_at__isnull=True, **owner_filter
        ).exists()
    )


def request_password_reset(
    *,
    owner: User | PlatformPrincipal,
    is_platform: bool,
    now: datetime,
    ttl: timedelta,
    requested_ip: str | None = None,
) -> str:
    """Issue a reset token. The raw token is returned once and never stored."""
    raw_token, digest = issue_token()
    PasswordResetToken.objects.create(
        id=uuid4(),
        user=None if is_platform else owner,
        platform_principal=owner if is_platform else None,
        token_hash=digest,
        created_at=now,
        expires_at=now + ttl,
        requested_ip=requested_ip,
    )
    return raw_token


def consume_password_reset(*, raw_token: str, now: datetime) -> User | PlatformPrincipal | None:
    """Claim a reset token exactly once. Returns the owner, or ``None`` if unusable.

    The claim is a conditional update inside a transaction, so two concurrent requests cannot both
    succeed. A reset does not disable MFA and does not revoke sessions by itself; the caller does
    those steps explicitly so they are auditable.
    """
    digest = token_digest(raw_token)
    with transaction.atomic():
        row = cast(
            "PasswordResetToken | None",
            PasswordResetToken.objects.select_for_update()
            .filter(token_hash=digest, consumed_at__isnull=True)
            .first(),
        )
        if row is None:
            return None
        if row.expires_at <= now:
            return None
        PasswordResetToken.objects.filter(pk=row.pk, consumed_at__isnull=True).update(
            consumed_at=now
        )
        owner = cast("User | None", row.user) or cast(
            "PlatformPrincipal | None", row.platform_principal
        )
        return owner
