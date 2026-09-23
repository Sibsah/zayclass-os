"""Staff-invitation claim workflow (PD-064).

This is the recipient-facing half of the staff invitation. Where ``staff_invitations`` issues and
persists the invitation, this module carries the invited person through a purpose-limited pre-membership
context — the ``StaffClaimSession`` — before any ``SCHOOL_MEMBERSHIP`` exists, mirroring
``domains.organization.bootstrap`` (ADR-0023 section 3, ADR-0025) with the staff domain's own
domain-separated secrets and its own cookie.

The claim is *not* a principal: ``StaffClaimContext`` is not a ``TenantPrincipal``, not a
``PLATFORM_PRINCIPAL``, not a membership and not a normal session, and the policy engine never resolves
it. It is bound to the host-resolved school, exactly as tenant login is, so a token issued for one
school cannot advance on another school's origin and the tenant boundary — never a request body —
decides the school (TEN-038).

The journey: open from the invitation secret; prove control of the bound email with a *separate*
challenge; authenticate an existing account or establish new credentials; satisfy the staff MFA policy;
then commit acceptance in one atomic transaction. Every failure raises the same non-disclosing
``NotFoundError`` and emits a refusal event. No plaintext invitation, claim or challenge secret ever
appears in a log, an event payload or an error message.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import cast
from urllib.parse import urlencode, urlsplit, urlunsplit
from uuid import UUID

from django.conf import settings  # type: ignore[import-untyped]
from django.contrib.auth import password_validation  # type: ignore[import-untyped]
from django.core.exceptions import ValidationError  # type: ignore[import-untyped]
from django.db import IntegrityError, transaction  # type: ignore[import-untyped]
from django.http import HttpResponse  # type: ignore[import-untyped]

from domains.enrollment import events
from domains.enrollment.events import SecurityEventSink
from domains.enrollment.models import (
    STAFF_CLAIM_PURPOSE,
    STAFF_EMAIL_CHALLENGE_PURPOSE,
    StaffClaimSession,
    StaffEmailVerification,
    StaffInvitation,
    StaffInvitationResponsibility,
    StaffProfile,
)
from domains.enrollment.staff_invitations import commit_staff_acceptance
from domains.enrollment.staff_photos import StaffPhotoStorage
from domains.organization.services import invitation_token_digest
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
    DEFAULT_BOOTSTRAP_IDLE,
    DEFAULT_BOOTSTRAP_TTL,
    DEFAULT_CHALLENGE_TTL,
    BootstrapAssurance,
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

# One generic message for every claim failure, matching the invitation and owner-bootstrap paths.
_INVALID = "invitation is invalid"

_STEP_UP_MAX_AGE = timedelta(minutes=5)

DEFAULT_CLAIM_OPEN_ATTEMPT_LIMIT = 10
DEFAULT_CLAIM_OPEN_ATTEMPT_WINDOW = timedelta(minutes=15)
DEFAULT_CLAIM_CHALLENGE_ATTEMPT_LIMIT = 5
DEFAULT_CLAIM_CHALLENGE_ATTEMPT_WINDOW = timedelta(minutes=15)

# Neutral, non-branded fallback; the deployed cookie name comes from settings (PRODUCT NAMING RULE).
DEFAULT_STAFF_CLAIM_COOKIE = "staff_claim_session"

_ORDER: dict[str, int] = {
    BootstrapAssurance.OPENED.value: 0,
    BootstrapAssurance.EMAIL_VERIFIED.value: 1,
    BootstrapAssurance.AUTHENTICATED.value: 2,
    BootstrapAssurance.STEPPED_UP.value: 3,
}


@dataclass(frozen=True, slots=True)
class StaffClaimContext:
    """A resolved, valid claim. Evidence of a flow in progress, not of authority."""

    id: UUID
    school_id: UUID
    invitation_id: UUID
    assurance: BootstrapAssurance
    authenticated_user_id: UUID | None
    mfa_satisfied: bool
    email_verified: bool
    step_up_at: datetime | None
    expires_at: datetime

    def has_fresh_step_up(self, *, max_age: timedelta, now: datetime) -> bool:
        if self.step_up_at is None:
            return False
        stamped = self.step_up_at if self.step_up_at.tzinfo else self.step_up_at.replace(tzinfo=UTC)
        current = now if now.tzinfo else now.replace(tzinfo=UTC)
        return current - stamped <= max_age


@dataclass(frozen=True, slots=True)
class OpenedClaim:
    claim: StaffClaimSession
    token: str
    school: School


@dataclass(frozen=True, slots=True)
class RotatedClaim:
    context: StaffClaimContext
    token: str


@dataclass(frozen=True, slots=True)
class NewStaffEnrollment:
    context: StaffClaimContext
    token: str
    material: EnrollmentMaterial


@dataclass(frozen=True, slots=True)
class StaffClaimAcceptance:
    invitation: StaffInvitation
    user: User
    membership: SchoolMembership
    staff_profile: StaffProfile
    school: School


@dataclass(frozen=True, slots=True)
class StaffClaimStatus:
    """The non-sensitive display state of a live claim for the browser journey."""

    school_name: str
    recipient_name: str
    job_title: str
    responsibilities: tuple[str, ...]
    assurance: BootstrapAssurance
    email_verified: bool
    authenticated: bool
    mfa_satisfied: bool
    existing_account: bool


def staff_claim_cookie_name() -> str:
    value = getattr(settings, "AUTH_STAFF_CLAIM_COOKIE", DEFAULT_STAFF_CLAIM_COOKIE)
    return str(value) if value else DEFAULT_STAFF_CLAIM_COOKIE


def set_staff_claim_cookie(response: HttpResponse, token: str) -> None:
    """Attach the one-time claim secret as an HttpOnly cookie. It grants no authority."""
    response.set_cookie(
        staff_claim_cookie_name(),
        token,
        max_age=int(DEFAULT_BOOTSTRAP_TTL.total_seconds()),
        httponly=True,
        secure=bool(getattr(settings, "SESSION_COOKIE_SECURE", True)),
        samesite="Lax",
        path="/",
    )


def clear_staff_claim_cookie(response: HttpResponse) -> None:
    response.delete_cookie(staff_claim_cookie_name(), path="/")


def _invalid() -> NotFoundError:
    return NotFoundError(_INVALID)


def _normalise_email(value: str) -> str:
    return value.strip().lower()


def _assert_allowed(status: object) -> None:
    allowed = getattr(status, "allowed", False)
    if not allowed:
        retry = int(getattr(status, "retry_after_seconds", 0))
        raise RateLimitedError("the claim is temporarily unavailable", retry_after_seconds=retry)


def _open_attempt_limits() -> tuple[int, timedelta]:
    limit = int(
        getattr(settings, "STAFF_CLAIM_OPEN_ATTEMPT_LIMIT", DEFAULT_CLAIM_OPEN_ATTEMPT_LIMIT)
    )
    seconds = int(
        getattr(
            settings,
            "STAFF_CLAIM_OPEN_ATTEMPT_WINDOW_SECONDS",
            int(DEFAULT_CLAIM_OPEN_ATTEMPT_WINDOW.total_seconds()),
        )
    )
    return limit, timedelta(seconds=seconds)


def _challenge_attempt_limits() -> tuple[int, timedelta]:
    limit = int(
        getattr(
            settings,
            "STAFF_CLAIM_CHALLENGE_ATTEMPT_LIMIT",
            DEFAULT_CLAIM_CHALLENGE_ATTEMPT_LIMIT,
        )
    )
    seconds = int(
        getattr(
            settings,
            "STAFF_CLAIM_CHALLENGE_ATTEMPT_WINDOW_SECONDS",
            int(DEFAULT_CLAIM_CHALLENGE_ATTEMPT_WINDOW.total_seconds()),
        )
    )
    return limit, timedelta(seconds=seconds)


@contextmanager
def _bound_school(school_id: UUID) -> Iterator[None]:
    """Bind the host-resolved school in the request context and the transaction-local RLS setting."""
    with bound_tenant(TenantContext(school_id=school_id)):
        apply_rls(school_id)
        try:
            yield
        finally:
            clear_rls()


def _claim_digest(token: str) -> str:
    return keyed_digest(STAFF_CLAIM_PURPOSE, token)


def _challenge_digest(token: str) -> str:
    return keyed_digest(STAFF_EMAIL_CHALLENGE_PURPOSE, token)


def _email_control_established(row: StaffClaimSession) -> bool:
    """True only when a consumed email-control challenge exists for this claim and its intended email."""
    return bool(
        StaffEmailVerification.objects.filter(
            school_id=row.school_id,
            claim_id=row.id,
            email=_normalise_email(row.invitation.recipient_email),
            purpose=STAFF_EMAIL_CHALLENGE_PURPOSE,
            consumed_at__isnull=False,
        ).exists()
    )


def _context(row: StaffClaimSession) -> StaffClaimContext:
    return StaffClaimContext(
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


def _advance(row: StaffClaimSession, state: BootstrapAssurance) -> None:
    if _ORDER[state.value] >= _ORDER[row.assurance_state]:
        row.assurance_state = state.value


def _rotate(row: StaffClaimSession, now: datetime) -> str:
    raw = generate_secret()
    row.session_hash = _claim_digest(raw)
    row.last_seen_at = now
    return raw


def _resolve_claim(
    raw_token: str, school_id: UUID, *, now: datetime, lock: bool
) -> StaffClaimSession | None:
    try:
        digest = _claim_digest(raw_token)
    except ValueError:
        return None
    queryset = StaffClaimSession.objects.filter(session_hash=digest)
    if lock:
        queryset = queryset.select_for_update()
    row = cast("StaffClaimSession | None", queryset.first())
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
) -> StaffInvitation | None:
    if not token:
        return None
    try:
        digest = invitation_token_digest(token)
    except ValueError:
        return None
    queryset = StaffInvitation.objects.filter(
        school_id=school_id, status=StaffInvitation.Status.PENDING, token_hash=digest
    )
    if lock:
        queryset = queryset.select_for_update()
    invitation = cast("StaffInvitation | None", queryset.first())
    if invitation is None or not digests_match(invitation.token_hash, digest):
        return None
    if invitation.expires_at <= now:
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
        events.STAFF_CLAIM_REFUSED,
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
    """Build the school's own origin for a link a recipient must open (mirrors the owner bootstrap)."""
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
    # A host that already resolves to this school (its own custom domain, or the slug subdomain) must
    # be kept as-is: prefixing the slug again would produce a host the school does not serve and, on a
    # managed preview host, one the TLS certificate does not cover.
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
            keys.for_staff_claim(school_id=school_id, account=account),
            limit=limit,
            window=window,
            now=now,
        )
    )
    if source_address:
        _assert_allowed(
            limiter.hit(
                keys.for_staff_claim_source(address=source_address),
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
            keys.for_staff_claim_challenge(school_id=school_id, account=account),
            limit=limit,
            window=window,
            now=now,
        )
    )


def _validate_invited_password(password: str, email: str) -> None:
    candidate = User(email=email)
    try:
        password_validation.validate_password(password, user=candidate)
    except ValidationError as exc:
        raise ConflictError("password does not meet the password policy") from exc


# --------------------------------------------------------------------------------------------------
# Security email: the invitation message and the verification challenge message
# --------------------------------------------------------------------------------------------------


def send_staff_invitation_email(
    *,
    school: School,
    recipient_email: str,
    token: str,
    host: str,
    now: datetime,
    provider: SecurityEmailProvider | None = None,
    events_sink: SecurityEventSink | None = None,
) -> DeliveryState:
    """Submit the staff invitation. The delivery state is reported honestly (ADR-0020).

    Possession of the invitation secret is what opens the claim; the message carries that secret in its
    body only, never in the audit payload. A successful submission is not a delivery.
    """
    brand = platform_brand()
    link = _link(_public_base_url(host, school.slug), "/claim/staff", invitation=token)
    body = (
        f"You have been invited to join {school.name} on {brand.display_name}.\n\n"
        f"Open this link to review the invitation and set up your staff account:\n{link}\n\n"
        "You can also enter the invitation code on the invitation page. The link is single use and "
        "expires. If you were not expecting it, ignore this message."
    )
    message = SecurityMessage(
        to_email=recipient_email,
        purpose=SecurityPurpose.STAFF_INVITATION,
        subject=f"{brand.display_name}: you have been invited to {school.name}",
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
        reason=f"staff_invitation_{state.value}",
    )
    return state


def notify_staff_invitation(
    *,
    host: str,
    recipient_email: str,
    token: str,
    now: datetime,
    provider: SecurityEmailProvider | None = None,
    events_sink: SecurityEventSink | None = None,
) -> DeliveryState:
    """Resolve the host's school and submit the staff invitation. Delivery state is honest."""
    school = _resolved_school(host)
    return send_staff_invitation_email(
        school=school,
        recipient_email=recipient_email,
        token=token,
        host=host,
        now=now,
        provider=provider,
        events_sink=events_sink,
    )


def staff_claim_link(*, host: str, token: str) -> str:
    """The single-use link the invitation message carries.

    Returned to the issuer so they can share it themselves - by WhatsApp, in person, or over any
    channel they trust - when email is unavailable. The secret travels in the query only; it is never
    written to a log or an audit payload.
    """
    school = _resolved_school(host)
    return _link(_public_base_url(host, school.slug), "/claim/staff", invitation=token)


def request_staff_email_verification(
    *,
    host: str,
    claim_token: str,
    now: datetime,
    limiter: RateLimiter,
    keys: RateLimitKey,
    provider: SecurityEmailProvider | None = None,
    events_sink: SecurityEventSink | None = None,
) -> DeliveryState:
    """Issue a separate email-control challenge to the bound recipient.

    Possessing the invitation secret does not satisfy this; the challenge is a different secret in a
    different row. The message is submitted after the row commits, so a provider failure is an honest
    ``FAILED`` and a retry is possible without a half-written challenge.
    """
    school = _resolved_school(host)
    with transaction.atomic(), _bound_school(school.id):
        row = _resolve_claim(claim_token, school.id, now=now, lock=True)
        if row is None:
            _refuse(
                events_sink, now=now, school_id=school.id, entity_id=None, reason="unknown_or_stale"
            )
            raise _invalid()
        recipient = _normalise_email(row.invitation.recipient_email)
        _consume_challenge_attempt(limiter, keys, school_id=school.id, account=recipient, now=now)
        raw_challenge = generate_secret()
        StaffEmailVerification.objects.create(
            school_id=school.id,
            claim=row,
            email=recipient,
            challenge_hash=_challenge_digest(raw_challenge),
            purpose=STAFF_EMAIL_CHALLENGE_PURPOSE,
            created_at=now,
            expires_at=now + DEFAULT_CHALLENGE_TTL,
        )
        row.last_seen_at = now
        row.save(update_fields=["last_seen_at"])
        events.emit(
            events_sink,
            events.STAFF_CLAIM_EMAIL_CHALLENGE_ISSUED,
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
        "/claim/staff/verify-email",
        claim=claim_token,
        challenge=raw_challenge,
    )
    message = SecurityMessage(
        to_email=recipient,
        purpose=SecurityPurpose.EMAIL_VERIFICATION,
        subject=f"{brand.display_name}: confirm your email for {school.name}",
        text_body=(
            "Confirm that you control this address to continue joining the school:\n\n"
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
        reason=f"staff_email_verification_{state.value}",
    )
    return state


def verify_staff_email_challenge(
    *,
    host: str,
    claim_token: str,
    challenge_token: str,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> RotatedClaim:
    """Consume the email-control challenge and advance the claim's assurance."""
    school = _resolved_school(host)
    with transaction.atomic(), _bound_school(school.id):
        row = _resolve_claim(claim_token, school.id, now=now, lock=True)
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
            "StaffEmailVerification | None",
            StaffEmailVerification.objects.select_for_update()
            .filter(school_id=school.id, claim=row, challenge_hash=digest)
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
            events.STAFF_CLAIM_EMAIL_VERIFIED,
            occurred_at=now,
            school_id=school.id,
            actor_kind="recipient",
            actor_id=None,
            entity_id=row.id,
            reason="",
        )
        context = _context(row)
    return RotatedClaim(context=context, token=raw)


# --------------------------------------------------------------------------------------------------
# Open and authenticate
# --------------------------------------------------------------------------------------------------


def open_staff_claim(
    *,
    host: str,
    invitation_token: str,
    now: datetime,
    limiter: RateLimiter,
    keys: RateLimitKey,
    source_address: str = "",
    expires_in: timedelta = DEFAULT_BOOTSTRAP_TTL,
    events_sink: SecurityEventSink | None = None,
) -> OpenedClaim:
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
        row = StaffClaimSession.objects.create(
            school_id=school.id,
            invitation=invitation,
            session_hash=_claim_digest(raw),
            purpose=STAFF_CLAIM_PURPOSE,
            assurance_state=BootstrapAssurance.OPENED.value,
            created_at=now,
            last_seen_at=now,
            expires_at=min(now + expires_in, invitation.expires_at),
        )
        events.emit(
            events_sink,
            events.STAFF_CLAIM_OPENED,
            occurred_at=now,
            school_id=school.id,
            actor_kind="recipient",
            actor_id=None,
            entity_id=row.id,
            reason="",
        )
    return OpenedClaim(claim=row, token=raw, school=school)


def authenticate_existing_staff_user(
    *,
    host: str,
    claim_token: str,
    email: str,
    password: str,
    now: datetime,
    limiter: RateLimiter,
    keys: RateLimitKey,
    source_address: str = "",
    events_sink: SecurityEventSink | None = None,
) -> RotatedClaim:
    """Authenticate the intended recipient's existing account inside the claim.

    A wrong password, an unknown account, an account whose email does not match the invitation binding
    and a school the account cannot reach are all the same non-disclosing failure.
    """
    school = _resolved_school(host)
    candidate_email = _normalise_email(email)
    with transaction.atomic(), _bound_school(school.id):
        row = _resolve_claim(claim_token, school.id, now=now, lock=True)
        if row is None:
            _refuse(
                events_sink, now=now, school_id=school.id, entity_id=None, reason="unknown_or_stale"
            )
            raise _invalid()
        invitation = row.invitation
        limit, window = _open_attempt_limits()
        _assert_allowed(
            limiter.hit(
                keys.for_staff_claim(school_id=school.id, account=candidate_email),
                limit=limit,
                window=window,
                now=now,
            )
        )
        if source_address:
            _assert_allowed(
                limiter.hit(
                    keys.for_staff_claim_source(address=source_address),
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
            events.STAFF_CLAIM_AUTHENTICATED,
            occurred_at=now,
            school_id=school.id,
            actor_kind="recipient",
            actor_id=user.id,
            entity_id=row.id,
            reason="existing_user",
        )
        context = _context(row)
    return RotatedClaim(context=context, token=raw)


def satisfy_staff_claim_mfa(
    *,
    host: str,
    claim_token: str,
    now: datetime,
    limiter: RateLimiter,
    keys: RateLimitKey,
    totp: str = "",
    recovery_code: str = "",
    events_sink: SecurityEventSink | None = None,
) -> RotatedClaim:
    """Satisfy the staff MFA policy and fresh step-up on an authenticated claim."""
    school = _resolved_school(host)
    with transaction.atomic(), _bound_school(school.id):
        row = _resolve_claim(claim_token, school.id, now=now, lock=True)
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
            events.STAFF_CLAIM_STEPPED_UP,
            occurred_at=now,
            school_id=school.id,
            actor_kind="recipient",
            actor_id=user.id,
            entity_id=row.id,
            reason="existing_user",
        )
        context = _context(row)
    return RotatedClaim(context=context, token=raw)


# --------------------------------------------------------------------------------------------------
# New-credential establishment
# --------------------------------------------------------------------------------------------------


def establish_new_staff_user(
    *,
    host: str,
    claim_token: str,
    password: str,
    now: datetime,
    limiter: RateLimiter,
    keys: RateLimitKey,
    source_address: str = "",
    events_sink: SecurityEventSink | None = None,
) -> NewStaffEnrollment:
    """Create the invited account only after email control is proven, then enrol MFA (confers nothing).

    Account creation by possession of the invitation secret is forbidden: this requires the completed
    email-control challenge first. The created ``User`` has no membership and no role assignment; those
    are written only when the claim is accepted.
    """
    school = _resolved_school(host)
    with transaction.atomic(), _bound_school(school.id):
        row = _resolve_claim(claim_token, school.id, now=now, lock=True)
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
            raise ConflictError("an account is already established for this claim")
        recipient = _normalise_email(row.invitation.recipient_email)
        limit, window = _open_attempt_limits()
        _assert_allowed(
            limiter.hit(
                keys.for_staff_claim(school_id=school.id, account=recipient),
                limit=limit,
                window=window,
                now=now,
            )
        )
        if User.objects.filter(email__iexact=recipient).exists():
            # A pre-existing account can only be established through the existing-user path, with the
            # same non-disclosing failure, so this route cannot test whether an address has an account.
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
            events.STAFF_CLAIM_AUTHENTICATED,
            occurred_at=now,
            school_id=school.id,
            actor_kind="recipient",
            actor_id=user.id,
            entity_id=row.id,
            reason="new_user",
        )
        context = _context(row)
    return NewStaffEnrollment(context=context, token=raw, material=material)


def verify_new_staff_user_mfa(
    *,
    host: str,
    claim_token: str,
    code: str,
    now: datetime,
    limiter: RateLimiter,
    keys: RateLimitKey,
    events_sink: SecurityEventSink | None = None,
) -> RotatedClaim:
    """Activate the new user's first factor and record staff-sensitivity assurance."""
    school = _resolved_school(host)
    with transaction.atomic(), _bound_school(school.id):
        row = _resolve_claim(claim_token, school.id, now=now, lock=True)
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
            events.STAFF_CLAIM_STEPPED_UP,
            occurred_at=now,
            school_id=school.id,
            actor_kind="recipient",
            actor_id=user.id,
            entity_id=row.id,
            reason="new_user",
        )
        context = _context(row)
    return RotatedClaim(context=context, token=raw)


# --------------------------------------------------------------------------------------------------
# Acceptance: the one atomic transaction that establishes staff authority
# --------------------------------------------------------------------------------------------------


def accept_staff_claim(
    *,
    host: str,
    claim_token: str,
    now: datetime,
    storage: StaffPhotoStorage | None = None,
    events_sink: SecurityEventSink | None = None,
) -> StaffClaimAcceptance:
    """Commit acceptance and establish the staff identity through the ordinary tenant path.

    Every assertion must hold together, in one transaction under row locks: a valid, unexpired,
    unrevoked, unconsumed claim; a valid pending invitation bound to this school and recipient; a
    matching authenticated recipient; completed email verification; satisfied MFA and fresh step-up.
    A failure rolls the whole thing back and leaves no partial authority.
    """
    school = _resolved_school(host)
    with transaction.atomic(), _bound_school(school.id):
        row = _resolve_claim(claim_token, school.id, now=now, lock=True)
        if row is None:
            _refuse(
                events_sink, now=now, school_id=school.id, entity_id=None, reason="unknown_or_stale"
            )
            raise _invalid()
        invitation = cast(
            "StaffInvitation | None",
            StaffInvitation.objects.select_for_update()
            .filter(school_id=school.id, id=row.invitation_id)
            .first(),
        )
        user = row.authenticated_user
        context = _context(row)
        assertions_ok = (
            invitation is not None
            and invitation.status == StaffInvitation.Status.PENDING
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
        membership, profile = commit_staff_acceptance(
            invitation=invitation, user=user, now=now, storage=storage
        )
        row.consumed_at = now
        row.last_seen_at = now
        row.save(update_fields=["consumed_at", "last_seen_at"])
        events.emit(
            events_sink,
            events.STAFF_INVITATION_ACCEPTED,
            occurred_at=now,
            school_id=school.id,
            actor_kind="tenant",
            actor_id=user.id,
            entity_id=invitation.id,
            reason="staff_claim",
        )
    return StaffClaimAcceptance(
        invitation=invitation,
        user=user,
        membership=membership,
        staff_profile=profile,
        school=school,
    )


def revoke_staff_claims_for_invitation(
    *, school_id: UUID, invitation_id: UUID, now: datetime, reason: str
) -> int:
    """Revoke every live claim for an invitation when the invitation is revoked or superseded."""
    with transaction.atomic(), _bound_school(school_id):
        return int(
            StaffClaimSession.objects.filter(
                school_id=school_id, invitation_id=invitation_id, revoked_at__isnull=True
            ).update(revoked_at=now, revoked_reason=reason[:64])
        )


def describe_staff_claim(*, host: str, claim_token: str, now: datetime) -> StaffClaimStatus:
    """Read the live claim's own state for the journey UI. Exposes no id, key or secret."""
    school = _resolved_school(host)
    with transaction.atomic(), _bound_school(school.id):
        row = _resolve_claim(claim_token, school.id, now=now, lock=False)
        if row is None:
            raise _invalid()
        context = _context(row)
        invitation = row.invitation
        names = [
            str(role_name)
            for role_name in StaffInvitationResponsibility.objects.filter(
                school_id=school.id, invitation_id=invitation.id
            )
            .select_related("role")
            .values_list("role__name", flat=True)
        ]
        return StaffClaimStatus(
            school_name=school.name,
            recipient_name=" ".join(
                part for part in (invitation.first_name, invitation.last_name) if part
            ).strip(),
            job_title=invitation.job_title,
            responsibilities=tuple(sorted(names)),
            assurance=context.assurance,
            email_verified=context.email_verified,
            authenticated=context.authenticated_user_id is not None,
            mfa_satisfied=context.mfa_satisfied,
            existing_account=row.authenticated_user_id is not None,
        )
