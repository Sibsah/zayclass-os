"""Owner-invitation bootstrap workflow (ADR-0025).

This module implements the pre-membership context an invited first owner is carried through before any
``SCHOOL_MEMBERSHIP`` exists. It owns the whole flow: opening the bootstrap from the invitation secret,
the separate email-control challenge, existing-user authentication, new-user account establishment,
MFA/fresh step-up, and the one atomic acceptance transaction that establishes ordinary owner authority.

It never constructs a permission-bearing principal. ``OwnerInvitationBootstrapContext`` (in
``platform_core.identity.owner_bootstrap``) is not a ``TenantPrincipal``, a ``PLATFORM_PRINCIPAL``, a
membership or a normal session, and the policy engine never resolves it. The bootstrap is bound to the
host-resolved school, exactly as tenant login is, so a token issued for one school cannot advance on
another school's origin and the tenant boundary — never a request body — decides the school (TEN-038).

Every failure on the flow raises the same non-disclosing ``NotFoundError``. A refusal is also a security
event. The plaintext bootstrap, challenge and invitation secrets never appear in a log, an event payload
or an error message.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import cast
from urllib.parse import urlencode, urlsplit, urlunsplit
from uuid import UUID

from django.conf import settings  # type: ignore[import-untyped]
from django.contrib.auth.password_validation import (  # type: ignore[import-untyped]
    validate_password,
)
from django.core.exceptions import ValidationError  # type: ignore[import-untyped]
from django.db import IntegrityError, transaction  # type: ignore[import-untyped]

from domains.organization import events
from domains.organization.events import SecurityEventSink
from domains.organization.models import (
    OwnerBootstrapSession,
    OwnerEmailVerification,
    OwnerInvitation,
)
from domains.organization.roles import OWNER_ROLE_TEMPLATE_ID
from domains.organization.tokens import (
    InvitationTokenError,
    invitation_token_digest,
)
from platform_core.authorization.models import Role, RoleAssignment
from platform_core.branding import platform_brand
from platform_core.common.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    RateLimitedError,
)
from platform_core.identity.authentication import (
    DEFAULT_POLICY,
    consume_mfa_attempt,
    consume_recovery_attempt,
    hash_password,
    owner_has_second_factor,
    verify_credential,
    verify_second_factor,
)
from platform_core.identity.mfa_services import (
    EnrollmentMaterial,
    initiate_totp_enrollment,
    verify_totp_enrollment,
)
from platform_core.identity.models import SchoolMembership, Session, User
from platform_core.identity.owner_bootstrap import (
    BOOTSTRAP_PURPOSE,
    DEFAULT_BOOTSTRAP_IDLE,
    DEFAULT_BOOTSTRAP_TTL,
    DEFAULT_CHALLENGE_TTL,
    EMAIL_CHALLENGE_PURPOSE,
    BootstrapAssurance,
    OwnerInvitationBootstrapContext,
    digests_match,
    generate_secret,
    keyed_digest,
)
from platform_core.identity.rate_limits import RateLimiter, RateLimitKey
from platform_core.identity.security_email import (
    DeliveryState,
    SecurityEmailProvider,
    SecurityMessage,
    SecurityPurpose,
    deliver,
)
from platform_core.tenancy.context import TenantContext, bound_tenant
from platform_core.tenancy.models import School
from platform_core.tenancy.resolution import resolve_school_from_host
from platform_core.tenancy.rls import apply_rls, clear_rls

# One generic message for every bootstrap failure, matching the invitation path (ADR-0025 section 4).
_INVALID = "owner bootstrap is invalid"

_STEP_UP_MAX_AGE = timedelta(minutes=5)

DEFAULT_OPEN_ATTEMPT_LIMIT = 10
DEFAULT_OPEN_ATTEMPT_WINDOW = timedelta(minutes=15)
DEFAULT_CHALLENGE_ATTEMPT_LIMIT = 5
DEFAULT_CHALLENGE_ATTEMPT_WINDOW = timedelta(minutes=15)

_ORDER: dict[str, int] = {
    BootstrapAssurance.OPENED.value: 0,
    BootstrapAssurance.EMAIL_VERIFIED.value: 1,
    BootstrapAssurance.AUTHENTICATED.value: 2,
    BootstrapAssurance.STEPPED_UP.value: 3,
}


@dataclass(frozen=True, slots=True)
class OpenedBootstrap:
    """A freshly opened bootstrap and the one-time plaintext token to set as the bootstrap cookie."""

    bootstrap: OwnerBootstrapSession
    token: str
    school: School


@dataclass(frozen=True, slots=True)
class RotatedBootstrap:
    """A bootstrap whose assurance advanced, with its rotated one-time token."""

    context: OwnerInvitationBootstrapContext
    token: str


@dataclass(frozen=True, slots=True)
class NewUserEnrollment:
    """The result of establishing a new invited user: the bootstrap and the one-time TOTP material."""

    context: OwnerInvitationBootstrapContext
    token: str
    material: EnrollmentMaterial


@dataclass(frozen=True, slots=True)
class BootstrapAcceptance:
    """The committed acceptance: the invitation, the membership and the school."""

    invitation: OwnerInvitation
    membership: SchoolMembership
    school: School


def _invalid() -> NotFoundError:
    return NotFoundError(_INVALID)


def _normalise_email(value: str) -> str:
    return value.strip().lower()


def _assert_allowed(status: object) -> None:
    allowed = getattr(status, "allowed", False)
    if not allowed:
        retry = int(getattr(status, "retry_after_seconds", 0))
        raise RateLimitedError(
            "owner bootstrap is temporarily unavailable", retry_after_seconds=retry
        )


def _open_attempt_limits() -> tuple[int, timedelta]:
    limit = int(getattr(settings, "OWNER_BOOTSTRAP_OPEN_ATTEMPT_LIMIT", DEFAULT_OPEN_ATTEMPT_LIMIT))
    seconds = int(
        getattr(
            settings,
            "OWNER_BOOTSTRAP_OPEN_ATTEMPT_WINDOW_SECONDS",
            int(DEFAULT_OPEN_ATTEMPT_WINDOW.total_seconds()),
        )
    )
    return limit, timedelta(seconds=seconds)


def _challenge_attempt_limits() -> tuple[int, timedelta]:
    limit = int(
        getattr(
            settings, "OWNER_BOOTSTRAP_CHALLENGE_ATTEMPT_LIMIT", DEFAULT_CHALLENGE_ATTEMPT_LIMIT
        )
    )
    seconds = int(
        getattr(
            settings,
            "OWNER_BOOTSTRAP_CHALLENGE_ATTEMPT_WINDOW_SECONDS",
            int(DEFAULT_CHALLENGE_ATTEMPT_WINDOW.total_seconds()),
        )
    )
    return limit, timedelta(seconds=seconds)


@contextmanager
def _bound_school(school_id: UUID) -> Iterator[None]:
    """Bind the host-resolved school in the request context and the transaction-local RLS setting.

    Must run inside a transaction: ``apply_rls`` uses ``SET LOCAL``. The binding is cleared on every
    exit path so it cannot leak into a later request.
    """
    with bound_tenant(TenantContext(school_id=school_id)):
        apply_rls(school_id)
        try:
            yield
        finally:
            clear_rls()


def _bootstrap_digest(token: str) -> str:
    return keyed_digest(BOOTSTRAP_PURPOSE, token)


def _challenge_digest(token: str) -> str:
    return keyed_digest(EMAIL_CHALLENGE_PURPOSE, token)


def _email_control_established(row: OwnerBootstrapSession) -> bool:
    """True only when a consumed email-control challenge exists for this bootstrap.

    Email control is a separate assertion from assurance order (ADR-0025 sections 4 and 6): an existing
    user may authenticate and satisfy MFA before the challenge is completed, so the ordered
    ``assurance_state`` cannot be used to infer it. The evidence is the consumed
    ``OWNER_EMAIL_VERIFICATION`` row, bound to this bootstrap and the intended email.
    """
    return bool(
        OwnerEmailVerification.objects.filter(
            school_id=row.school_id,
            bootstrap_id=row.id,
            email=_normalise_email(row.invitation.recipient_email),
            purpose=EMAIL_CHALLENGE_PURPOSE,
            consumed_at__isnull=False,
        ).exists()
    )


def _context(row: OwnerBootstrapSession) -> OwnerInvitationBootstrapContext:
    return OwnerInvitationBootstrapContext(
        id=row.id,
        school_id=row.school_id,
        invitation_id=row.invitation_id,
        assurance=BootstrapAssurance(row.assurance_state),
        authenticated_user_id=row.authenticated_user_id,
        mfa_satisfied=bool(row.mfa_satisfied),
        email_verified=_email_control_established(row),
        step_up_at=row.step_up_at,
        expires_at=row.expires_at,
    )


def _advance(row: OwnerBootstrapSession, state: BootstrapAssurance) -> None:
    """Move assurance forward only; a lower state never overwrites a higher one."""
    if _ORDER[state.value] >= _ORDER[row.assurance_state]:
        row.assurance_state = state.value


def _rotate(row: OwnerBootstrapSession, now: datetime) -> str:
    """Issue a fresh bootstrap secret and store only its digest (session-fixation protection)."""
    raw = generate_secret()
    row.session_hash = _bootstrap_digest(raw)
    row.last_seen_at = now
    return raw


def _resolve_bootstrap(
    raw_token: str, school_id: UUID, *, now: datetime, lock: bool
) -> OwnerBootstrapSession | None:
    """Resolve a live bootstrap for the bound school, applying the idle and absolute expiries."""
    try:
        digest = _bootstrap_digest(raw_token)
    except ValueError:
        return None
    queryset = OwnerBootstrapSession.objects.filter(session_hash=digest)
    if lock:
        queryset = queryset.select_for_update()
    row = cast("OwnerBootstrapSession | None", queryset.first())
    if row is None or row.school_id != school_id:
        return None
    if row.revoked_at is not None or row.consumed_at is not None:
        return None
    if row.expires_at <= now:
        return None
    if row.last_seen_at is not None and now - row.last_seen_at > DEFAULT_BOOTSTRAP_IDLE:
        return None
    return row


def _pending_invitation_for_token(
    token: str, school_id: UUID, *, now: datetime, lock: bool
) -> OwnerInvitation | None:
    try:
        digest = invitation_token_digest(token)
    except InvitationTokenError:
        return None
    queryset = OwnerInvitation.objects.filter(
        token_hash=digest, status=OwnerInvitation.Status.PENDING
    )
    if lock:
        queryset = queryset.select_for_update()
    invitation = cast("OwnerInvitation | None", queryset.first())
    if invitation is None or invitation.school_id != school_id or invitation.expires_at <= now:
        return None
    return invitation


def _recipient_matches(user: User | None, recipient_email: str) -> bool:
    if user is None:
        return False
    return _normalise_email(user.email) == _normalise_email(recipient_email)


def _refuse(
    sink: SecurityEventSink | None,
    *,
    now: datetime,
    school_id: UUID | None,
    entity_id: UUID | None,
    reason: str,
) -> None:
    events.emit(
        sink,
        events.BOOTSTRAP_REFUSED,
        occurred_at=now,
        school_id=school_id,
        actor_kind="recipient",
        actor_id=None,
        entity_id=entity_id,
        reason=reason,
    )


def _resolved_school(host: str) -> School:
    school = resolve_school_from_host(host)
    if school is None:
        raise _invalid()
    return school


def _public_base_url(host: str, slug: str) -> str:
    """Build the school's own origin for a link a recipient must open.

    ``PUBLIC_BASE_URL`` is the tenant apex (for example ``https://schools.example``), and host-based
    resolution reads the school from the first label of the host, so the link must present the slug.
    A configured base that already carries the slug is left untouched; with no configuration the
    request host is used, and a host that already resolves to this school (its own custom domain, or
    the slug subdomain) is kept verbatim rather than having the slug prefixed again, which would
    produce a host the school does not serve.
    """
    configured = str(getattr(settings, "PUBLIC_BASE_URL", "") or "").rstrip("/")
    hostname = host.split(":")[0].strip().lower()
    if configured:
        parts = urlsplit(configured)
        netloc = parts.netloc
        if slug and not netloc.lower().startswith(f"{slug.lower()}."):
            netloc = f"{slug}.{netloc}" if netloc else slug
        return urlunsplit((parts.scheme or "https", netloc, "", "", "")).rstrip("/")
    if not hostname:
        return ""
    resolved = resolve_school_from_host(hostname)
    if resolved is not None and resolved.slug == slug:
        return f"https://{hostname}"
    if slug and hostname != slug and not hostname.startswith(f"{slug}."):
        return f"https://{slug}.{hostname}"
    return f"https://{hostname}"


def _link(base: str, path: str, **params: str) -> str:
    return f"{base}{path}?{urlencode(params)}"


def _consume_open_attempt(
    limiter: RateLimiter,
    keys: RateLimitKey,
    *,
    school_id: UUID | None,
    account: str,
    source_address: str,
    now: datetime,
) -> None:
    limit, window = _open_attempt_limits()
    _assert_allowed(
        limiter.hit(
            keys.for_owner_bootstrap(school_id=school_id, account=account),
            limit=limit,
            window=window,
            now=now,
        )
    )
    if source_address:
        _assert_allowed(
            limiter.hit(
                keys.for_owner_bootstrap_source(address=source_address),
                limit=limit,
                window=window,
                now=now,
            )
        )


def _consume_challenge_attempt(
    limiter: RateLimiter,
    keys: RateLimitKey,
    *,
    school_id: UUID | None,
    account: str,
    now: datetime,
) -> None:
    limit, window = _challenge_attempt_limits()
    _assert_allowed(
        limiter.hit(
            keys.for_owner_bootstrap_challenge(school_id=school_id, account=account),
            limit=limit,
            window=window,
            now=now,
        )
    )


def _validate_invited_password(password: str, email: str) -> None:
    """Apply the project password policy to a candidate first-owner password."""
    candidate = User(email=email)
    try:
        validate_password(password, user=candidate)
    except ValidationError as exc:
        raise ConflictError("password does not meet the password policy") from exc


# --------------------------------------------------------------------------------------------------
# Security email: the invitation message and the verification challenge message
# --------------------------------------------------------------------------------------------------


def send_invitation_email(
    *,
    school: School,
    recipient_email: str,
    token: str,
    host: str,
    now: datetime,
    provider: SecurityEmailProvider | None = None,
    events_sink: SecurityEventSink | None = None,
) -> DeliveryState:
    """Submit the initial-owner invitation. The delivery state is reported honestly (ADR-0020)."""
    brand = platform_brand()
    link = _link(_public_base_url(host, school.slug), "/claim", invitation=token)
    body = (
        f"You have been invited to set up {school.name} as its first owner on {brand.display_name}.\n\n"
        f"Open this link to continue:\n{link}\n\n"
        "The link is single use and expires. If you were not expecting it, ignore this message."
    )
    message = SecurityMessage(
        to_email=recipient_email,
        purpose=SecurityPurpose.OWNER_INVITATION,
        subject=f"{brand.display_name}: set up {school.name}",
        text_body=body,
    )
    state = deliver(message, provider=provider)
    events.emit(
        events_sink,
        events.SECURITY_EMAIL,
        occurred_at=now,
        school_id=school.id,
        actor_kind="platform",
        actor_id=None,
        entity_id=None,
        reason=f"owner_invitation_{state.value}",
    )
    return state


def request_email_verification(
    *,
    host: str,
    bootstrap_token: str,
    now: datetime,
    limiter: RateLimiter,
    keys: RateLimitKey,
    provider: SecurityEmailProvider | None = None,
    events_sink: SecurityEventSink | None = None,
) -> DeliveryState:
    """Issue a separate email-control challenge to the bound recipient (ADR-0025 section 4).

    Possessing the invitation secret does not satisfy this; the challenge is a different secret in a
    different row. The message is submitted after the row commits, so a provider failure is an honest
    ``FAILED`` and a retry is possible without a half-written challenge.
    """
    school = _resolved_school(host)
    with transaction.atomic(), _bound_school(school.id):
        row = _resolve_bootstrap(bootstrap_token, school.id, now=now, lock=True)
        if row is None:
            _refuse(
                events_sink, now=now, school_id=school.id, entity_id=None, reason="unknown_or_stale"
            )
            raise _invalid()
        recipient = _normalise_email(row.invitation.recipient_email)
        _consume_challenge_attempt(limiter, keys, school_id=school.id, account=recipient, now=now)
        raw_challenge = generate_secret()
        OwnerEmailVerification.objects.create(
            school_id=school.id,
            bootstrap=row,
            email=recipient,
            challenge_hash=_challenge_digest(raw_challenge),
            purpose=EMAIL_CHALLENGE_PURPOSE,
            created_at=now,
            expires_at=now + DEFAULT_CHALLENGE_TTL,
        )
        row.last_seen_at = now
        row.save(update_fields=["last_seen_at"])
        events.emit(
            events_sink,
            events.EMAIL_CHALLENGE_ISSUED,
            occurred_at=now,
            school_id=school.id,
            actor_kind="recipient",
            actor_id=None,
            entity_id=row.id,
            reason="",
        )
    brand = platform_brand()
    link = _link(
        _public_base_url(host, school.slug),
        "/claim/verify-email",
        bootstrap=bootstrap_token,
        challenge=raw_challenge,
    )
    message = SecurityMessage(
        to_email=recipient,
        purpose=SecurityPurpose.EMAIL_VERIFICATION,
        subject=f"{brand.display_name}: confirm your email for {school.name}",
        text_body=(
            "Confirm that you control this address to continue setting up the school:\n\n"
            f"{link}\n\nThis link is single use and expires."
        ),
    )
    state = deliver(message, provider=provider)
    events.emit(
        events_sink,
        events.SECURITY_EMAIL,
        occurred_at=now,
        school_id=school.id,
        actor_kind="recipient",
        actor_id=None,
        entity_id=row.id,
        reason=f"email_verification_{state.value}",
    )
    return state


def verify_email_challenge(
    *,
    host: str,
    bootstrap_token: str,
    challenge_token: str,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> RotatedBootstrap:
    """Consume the email-control challenge and advance the bootstrap's assurance."""
    school = _resolved_school(host)
    with transaction.atomic(), _bound_school(school.id):
        row = _resolve_bootstrap(bootstrap_token, school.id, now=now, lock=True)
        if row is None:
            _refuse(
                events_sink, now=now, school_id=school.id, entity_id=None, reason="unknown_or_stale"
            )
            raise _invalid()
        try:
            digest = _challenge_digest(challenge_token)
        except ValueError:
            digest = ""
        challenge = cast(
            "OwnerEmailVerification | None",
            OwnerEmailVerification.objects.select_for_update()
            .filter(school_id=school.id, bootstrap=row, challenge_hash=digest)
            .first(),
        )
        if (
            challenge is None
            or challenge.consumed_at is not None
            or challenge.expires_at <= now
            or not digests_match(challenge.challenge_hash, digest)
            or _normalise_email(challenge.email) != _normalise_email(row.invitation.recipient_email)
        ):
            _refuse(
                events_sink,
                now=now,
                school_id=school.id,
                entity_id=row.id,
                reason="email_challenge",
            )
            raise _invalid()
        challenge.consumed_at = now
        challenge.save(update_fields=["consumed_at"])
        _advance(row, BootstrapAssurance.EMAIL_VERIFIED)
        raw = _rotate(row, now)
        row.save(update_fields=["session_hash", "last_seen_at", "assurance_state"])
        events.emit(
            events_sink,
            events.EMAIL_VERIFIED,
            occurred_at=now,
            school_id=school.id,
            actor_kind="recipient",
            actor_id=None,
            entity_id=row.id,
            reason="",
        )
        context = _context(row)
    return RotatedBootstrap(context=context, token=raw)


# --------------------------------------------------------------------------------------------------
# Open and authenticate
# --------------------------------------------------------------------------------------------------


def open_bootstrap(
    *,
    host: str,
    invitation_token: str,
    now: datetime,
    limiter: RateLimiter,
    keys: RateLimitKey,
    source_address: str = "",
    expires_in: timedelta = DEFAULT_BOOTSTRAP_TTL,
    events_sink: SecurityEventSink | None = None,
) -> OpenedBootstrap:
    """Open the purpose-limited context from a valid pending invitation on the host's school."""
    school = _resolved_school(host)
    _consume_open_attempt(
        limiter,
        keys,
        school_id=school.id,
        account="open",
        source_address=source_address,
        now=now,
    )
    with transaction.atomic(), _bound_school(school.id):
        invitation = _pending_invitation_for_token(invitation_token, school.id, now=now, lock=True)
        if invitation is None:
            _refuse(
                events_sink, now=now, school_id=school.id, entity_id=None, reason="unknown_or_stale"
            )
            raise _invalid()
        raw = generate_secret()
        row = OwnerBootstrapSession.objects.create(
            school_id=school.id,
            invitation=invitation,
            session_hash=_bootstrap_digest(raw),
            purpose=BOOTSTRAP_PURPOSE,
            assurance_state=BootstrapAssurance.OPENED.value,
            created_at=now,
            last_seen_at=now,
            expires_at=min(now + expires_in, invitation.expires_at),
        )
        events.emit(
            events_sink,
            events.BOOTSTRAP_OPENED,
            occurred_at=now,
            school_id=school.id,
            actor_kind="recipient",
            actor_id=None,
            entity_id=row.id,
            reason="",
        )
    return OpenedBootstrap(bootstrap=row, token=raw, school=school)


def authenticate_existing_user(
    *,
    host: str,
    bootstrap_token: str,
    email: str,
    password: str,
    now: datetime,
    limiter: RateLimiter,
    keys: RateLimitKey,
    source_address: str = "",
    events_sink: SecurityEventSink | None = None,
) -> RotatedBootstrap:
    """Authenticate the intended recipient's existing account inside the bootstrap (ADR-0025 section 6).

    A wrong password, an unknown account, an account whose email does not match the invitation binding
    and a school the account cannot reach are all the same non-disclosing failure.
    """
    school = _resolved_school(host)
    candidate_email = _normalise_email(email)
    with transaction.atomic(), _bound_school(school.id):
        row = _resolve_bootstrap(bootstrap_token, school.id, now=now, lock=True)
        if row is None:
            _refuse(
                events_sink, now=now, school_id=school.id, entity_id=None, reason="unknown_or_stale"
            )
            raise _invalid()
        invitation = row.invitation
        limit, window = _open_attempt_limits()
        _assert_allowed(
            limiter.hit(
                keys.for_owner_bootstrap(school_id=school.id, account=candidate_email),
                limit=limit,
                window=window,
                now=now,
            )
        )
        if source_address:
            _assert_allowed(
                limiter.hit(
                    keys.for_owner_bootstrap_source(address=source_address),
                    limit=limit,
                    window=window,
                    now=now,
                )
            )
        user = cast("User | None", User.objects.filter(email__iexact=candidate_email).first())
        if (
            user is None
            or not _recipient_matches(user, invitation.recipient_email)
            or _normalise_email(invitation.recipient_email) != candidate_email
            or not verify_credential(user, password)
        ):
            _refuse(
                events_sink, now=now, school_id=school.id, entity_id=row.id, reason="authenticate"
            )
            raise _invalid()
        row.authenticated_user = user
        _advance(row, BootstrapAssurance.AUTHENTICATED)
        raw = _rotate(row, now)
        row.save(
            update_fields=[
                "session_hash",
                "last_seen_at",
                "assurance_state",
                "authenticated_user",
            ]
        )
        events.emit(
            events_sink,
            events.BOOTSTRAP_AUTHENTICATED,
            occurred_at=now,
            school_id=school.id,
            actor_kind="recipient",
            actor_id=user.id,
            entity_id=row.id,
            reason="existing_user",
        )
        context = _context(row)
    return RotatedBootstrap(context=context, token=raw)


def satisfy_bootstrap_mfa(
    *,
    host: str,
    bootstrap_token: str,
    now: datetime,
    limiter: RateLimiter,
    keys: RateLimitKey,
    totp: str = "",
    recovery_code: str = "",
    events_sink: SecurityEventSink | None = None,
) -> RotatedBootstrap:
    """Satisfy owner-sensitivity MFA and fresh step-up on an authenticated bootstrap (ADR-0025 section 10)."""
    school = _resolved_school(host)
    with transaction.atomic(), _bound_school(school.id):
        row = _resolve_bootstrap(bootstrap_token, school.id, now=now, lock=True)
        if row is None:
            _refuse(
                events_sink, now=now, school_id=school.id, entity_id=None, reason="unknown_or_stale"
            )
            raise _invalid()
        user = row.authenticated_user
        if user is None:
            _refuse(
                events_sink,
                now=now,
                school_id=school.id,
                entity_id=row.id,
                reason="not_authenticated",
            )
            raise _invalid()
        account = _normalise_email(user.email)
        consume_mfa_attempt(limiter, keys, account=account, now=now, policy=DEFAULT_POLICY)
        if recovery_code.strip():
            consume_recovery_attempt(limiter, keys, account=account, now=now, policy=DEFAULT_POLICY)
        if not owner_has_second_factor(owner=user, is_platform=False) or not verify_second_factor(
            owner=user,
            is_platform=False,
            now=now,
            totp=totp,
            recovery_code=recovery_code,
        ):
            _refuse(events_sink, now=now, school_id=school.id, entity_id=row.id, reason="mfa")
            raise ForbiddenError("mfa_verification_failed")
        row.mfa_satisfied = True
        row.step_up_at = now
        _advance(row, BootstrapAssurance.STEPPED_UP)
        raw = _rotate(row, now)
        row.save(
            update_fields=[
                "session_hash",
                "last_seen_at",
                "assurance_state",
                "mfa_satisfied",
                "step_up_at",
            ]
        )
        events.emit(
            events_sink,
            events.BOOTSTRAP_STEPPED_UP,
            occurred_at=now,
            school_id=school.id,
            actor_kind="recipient",
            actor_id=user.id,
            entity_id=row.id,
            reason="existing_user",
        )
        context = _context(row)
    return RotatedBootstrap(context=context, token=raw)


# --------------------------------------------------------------------------------------------------
# New-user establishment (ADR-0025 section 7)
# --------------------------------------------------------------------------------------------------


def establish_new_user(
    *,
    host: str,
    bootstrap_token: str,
    password: str,
    now: datetime,
    limiter: RateLimiter,
    keys: RateLimitKey,
    source_address: str = "",
    events_sink: SecurityEventSink | None = None,
) -> NewUserEnrollment:
    """Create the invited account only after email control is proven, then enrol MFA (confers nothing).

    Account creation by possession of the invitation secret is forbidden: this requires the completed
    email-control challenge first. The created ``User`` has no membership, no role assignment and no
    platform standing (ADR-0025 sections 7 and 9).
    """
    school = _resolved_school(host)
    with transaction.atomic(), _bound_school(school.id):
        row = _resolve_bootstrap(bootstrap_token, school.id, now=now, lock=True)
        if row is None:
            _refuse(
                events_sink, now=now, school_id=school.id, entity_id=None, reason="unknown_or_stale"
            )
            raise _invalid()
        context = _context(row)
        if not context.email_verified:
            _refuse(
                events_sink,
                now=now,
                school_id=school.id,
                entity_id=row.id,
                reason="email_not_verified",
            )
            raise _invalid()
        if row.authenticated_user is not None:
            raise ConflictError("an account is already established for this bootstrap")
        recipient = _normalise_email(row.invitation.recipient_email)
        limit, window = _open_attempt_limits()
        _assert_allowed(
            limiter.hit(
                keys.for_owner_bootstrap(school_id=school.id, account=recipient),
                limit=limit,
                window=window,
                now=now,
            )
        )
        if User.objects.filter(email__iexact=recipient).exists():
            # A pre-existing account can only be established through the existing-user path. The
            # refusal is deliberately the same non-disclosing failure as every other, so this route
            # cannot be used to test whether an address already has an account (ADR-0025 section 9).
            _refuse(
                events_sink,
                now=now,
                school_id=school.id,
                entity_id=row.id,
                reason="account_exists",
            )
            raise _invalid()
        _validate_invited_password(password, recipient)
        try:
            user = User.objects.create(
                email=recipient,
                password_hash=hash_password(password),
                status=User.Status.ACTIVE,
            )
        except IntegrityError as exc:  # pragma: no cover - guarded by the existence check
            raise _invalid() from exc
        row.authenticated_user = user
        _advance(row, BootstrapAssurance.AUTHENTICATED)
        material = initiate_totp_enrollment(
            owner=user,
            is_platform=False,
            session=cast(Session, row),
            now=now,
            issuer=platform_brand().display_name,
            password=password,
        )
        raw = _rotate(row, now)
        row.save(
            update_fields=[
                "session_hash",
                "last_seen_at",
                "assurance_state",
                "authenticated_user",
            ]
        )
        events.emit(
            events_sink,
            events.BOOTSTRAP_AUTHENTICATED,
            occurred_at=now,
            school_id=school.id,
            actor_kind="recipient",
            actor_id=user.id,
            entity_id=row.id,
            reason="new_user",
        )
        context = _context(row)
    return NewUserEnrollment(context=context, token=raw, material=material)


def verify_new_user_mfa(
    *,
    host: str,
    bootstrap_token: str,
    code: str,
    now: datetime,
    limiter: RateLimiter,
    keys: RateLimitKey,
    events_sink: SecurityEventSink | None = None,
) -> RotatedBootstrap:
    """Activate the new user's first factor and record owner-sensitivity assurance."""
    school = _resolved_school(host)
    with transaction.atomic(), _bound_school(school.id):
        row = _resolve_bootstrap(bootstrap_token, school.id, now=now, lock=True)
        if row is None:
            _refuse(
                events_sink, now=now, school_id=school.id, entity_id=None, reason="unknown_or_stale"
            )
            raise _invalid()
        user = row.authenticated_user
        if user is None:
            _refuse(
                events_sink,
                now=now,
                school_id=school.id,
                entity_id=row.id,
                reason="not_authenticated",
            )
            raise _invalid()
        verify_totp_enrollment(
            owner=user, is_platform=False, code=code, now=now, limiter=limiter, keys=keys
        )
        if not owner_has_second_factor(owner=user, is_platform=False):
            raise ForbiddenError("mfa_verification_failed")
        row.mfa_satisfied = True
        row.step_up_at = now
        _advance(row, BootstrapAssurance.STEPPED_UP)
        raw = _rotate(row, now)
        row.save(
            update_fields=[
                "session_hash",
                "last_seen_at",
                "assurance_state",
                "mfa_satisfied",
                "step_up_at",
            ]
        )
        events.emit(
            events_sink,
            events.BOOTSTRAP_STEPPED_UP,
            occurred_at=now,
            school_id=school.id,
            actor_kind="recipient",
            actor_id=user.id,
            entity_id=row.id,
            reason="new_user",
        )
        context = _context(row)
    return RotatedBootstrap(context=context, token=raw)


# --------------------------------------------------------------------------------------------------
# Acceptance: the one atomic transaction that establishes owner authority (ADR-0025 section 8)
# --------------------------------------------------------------------------------------------------


def accept_owner_bootstrap(
    *,
    host: str,
    bootstrap_token: str,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> BootstrapAcceptance:
    """Commit acceptance and establish the owner through the ordinary tenant path.

    Every assertion must hold together, in one transaction under row locks: a valid, unexpired,
    unrevoked, unconsumed bootstrap; a valid pending invitation bound to this school and recipient; a
    matching recipient identity; completed email verification; satisfied MFA/fresh step-up; then the
    active ``SCHOOL_MEMBERSHIP`` and the owner ``ROLE_ASSIGNMENT``. A failure rolls the whole thing back
    and leaves no partial authority.
    """
    school = _resolved_school(host)
    with transaction.atomic(), _bound_school(school.id):
        row = _resolve_bootstrap(bootstrap_token, school.id, now=now, lock=True)
        if row is None:
            _refuse(
                events_sink, now=now, school_id=school.id, entity_id=None, reason="unknown_or_stale"
            )
            raise _invalid()
        invitation = cast(
            "OwnerInvitation | None",
            OwnerInvitation.objects.select_for_update()
            .filter(school_id=school.id, id=row.invitation_id)
            .first(),
        )
        user = row.authenticated_user
        context = _context(row)
        assertions_ok = (
            invitation is not None
            and invitation.status == OwnerInvitation.Status.PENDING
            and invitation.expires_at > now
            and user is not None
            and _recipient_matches(user, invitation.recipient_email)
            and context.email_verified
            and row.mfa_satisfied
            and context.has_fresh_step_up(max_age=_STEP_UP_MAX_AGE, now=now)
        )
        if not assertions_ok:
            _refuse(
                events_sink,
                now=now,
                school_id=school.id,
                entity_id=row.id,
                reason="acceptance",
            )
            raise _invalid()
        if invitation is None or user is None:  # unreachable while `assertions_ok` holds
            raise _invalid()
        invitation.status = OwnerInvitation.Status.ACCEPTED
        invitation.accepted_at = now
        invitation.accepted_by = user
        invitation.save(update_fields=["status", "accepted_at", "accepted_by"])
        membership, _created = SchoolMembership.objects.get_or_create(
            user=user,
            school_id=school.id,
            person_type=SchoolMembership.PersonType.STAFF,
            defaults={"status": SchoolMembership.Status.ACTIVE},
        )
        if membership.status != SchoolMembership.Status.ACTIVE:
            membership.status = SchoolMembership.Status.ACTIVE
            membership.save(update_fields=["status"])
        template = Role.objects.filter(id=OWNER_ROLE_TEMPLATE_ID).first()
        if template is None:
            # A missing system template is a provisioning defect, not an authorization failure.
            raise ConflictError("the system owner role template is missing")
        RoleAssignment.objects.get_or_create(membership=membership, role=template)
        row.consumed_at = now
        row.last_seen_at = now
        row.save(update_fields=["consumed_at", "last_seen_at"])
        events.emit(
            events_sink,
            events.ACCEPTED,
            occurred_at=now,
            school_id=school.id,
            actor_kind="tenant",
            actor_id=user.id,
            entity_id=invitation.id,
            reason="owner_bootstrap",
        )
        events.emit(
            events_sink,
            events.BOOTSTRAP_ACCEPTED,
            occurred_at=now,
            school_id=school.id,
            actor_kind="tenant",
            actor_id=user.id,
            entity_id=row.id,
            reason="",
        )
    return BootstrapAcceptance(invitation=invitation, membership=membership, school=school)


def revoke_bootstraps_for_invitation(
    *, school_id: UUID, invitation_id: UUID, now: datetime, reason: str
) -> int:
    """Revoke every live bootstrap for an invitation when the invitation is revoked or superseded."""
    with transaction.atomic(), _bound_school(school_id):
        return int(
            OwnerBootstrapSession.objects.filter(
                school_id=school_id, invitation_id=invitation_id, revoked_at__isnull=True
            ).update(revoked_at=now, revoked_reason=reason[:64])
        )


@dataclass(frozen=True, slots=True)
class BootstrapStatus:
    """The non-sensitive display state of a live bootstrap for the browser journey."""

    school_name: str
    assurance: BootstrapAssurance
    email_verified: bool
    authenticated: bool
    mfa_satisfied: bool
    existing_account: bool


def describe_bootstrap(*, host: str, bootstrap_token: str, now: datetime) -> BootstrapStatus:
    """Read the live bootstrap's own state for the journey UI. Exposes no id, key or secret."""
    school = _resolved_school(host)
    with transaction.atomic(), _bound_school(school.id):
        row = _resolve_bootstrap(bootstrap_token, school.id, now=now, lock=False)
        if row is None:
            raise _invalid()
        context = _context(row)
        return BootstrapStatus(
            school_name=school.name,
            assurance=context.assurance,
            email_verified=context.email_verified,
            authenticated=context.authenticated_user_id is not None,
            mfa_satisfied=context.mfa_satisfied,
            existing_account=row.authenticated_user_id is not None,
        )
