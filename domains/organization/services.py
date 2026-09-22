"""Organization services: owner bootstrap (ADR-0023) and the school identity/branding surface.

The owner bootstrap preserves ADR-0023's four separate authorities:

1. a ``PLATFORM_PRINCIPAL`` holding ``platform.provision_tenant`` provisions the school and a *pending*
   invitation (``provision_school_with_owner_invitation``);
2. the intended recipient authenticates and verifies the invitation (``verify_owner_invitation``);
3. acceptance establishes ordinary tenant authority -- an active ``SchoolMembership`` and a
   ``RoleAssignment`` of the registered owner bundle (``accept_owner_invitation``);
4. activation-code redemption and onboarding stay separate and are not touched here.

A pending, expired, revoked or superseded invitation authorizes no tenant operation: it is never read
by the policy layer, so it confers nothing. Provisioning creates no membership and no role assignment.
Acceptance is the only path that makes owner authority usable, and it derives that authority from the
template's permission codenames, never from its name.

Every failure on the invitation path raises the same ``NotFoundError`` with the same message, so a
caller cannot use the error to learn whether a school, an invitation or an account exists. Refusals,
issuance, reissue, acceptance and revocation each emit one security event through the injected sink.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol, cast
from urllib.parse import urlsplit
from uuid import UUID

from django.conf import settings  # type: ignore[import-untyped]
from django.core.exceptions import ValidationError  # type: ignore[import-untyped]
from django.core.validators import validate_email  # type: ignore[import-untyped]
from django.db import IntegrityError, connection, transaction  # type: ignore[import-untyped]

from domains.organization import events
from domains.organization.colours import InvalidColourError, normalise_colour
from domains.organization.events import SecurityEventSink
from domains.organization.models import OwnerBootstrapSession, OwnerInvitation, SchoolBrand
from domains.organization.policies import (
    authorize_platform_provisioning,
    authorize_tenant,
    require_fresh_owner_authentication,
    require_tenant_authentication,
)
from domains.organization.roles import OWNER_ROLE_TEMPLATE_ID
from domains.organization.tokens import (
    InvitationTokenError,
)
from domains.organization.tokens import (
    digests_match as digests_match,
)
from domains.organization.tokens import (
    generate_invitation_token as generate_invitation_token,
)
from domains.organization.tokens import (
    invitation_token_digest as invitation_token_digest,
)
from platform_core.authorization.models import Role, RoleAssignment
from platform_core.authorization.policies import Principal
from platform_core.common.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    RateLimitedError,
)
from platform_core.identity.models import SchoolMembership, User
from platform_core.identity.rate_limits import LimitStatus, RateLimiter, RateLimitKey
from platform_core.tenancy.context import (
    RLS_SESSION_SETTING,
    TenantContext,
    bound_tenant,
    require_tenant,
)
from platform_core.tenancy.models import School

INVITATION_TTL = timedelta(days=7)

_VIEW_PROFILE = "organization.view_school_profile"
_CONFIGURE_SCHOOL = "organization.configure_school"
_MANAGE_BRANDING = "organization.manage_branding"
_COMPLETE_ONBOARDING = "organization.complete_onboarding"

# One generic message for every invitation failure (ADR-0023 section 3, PD-043 precedent).
_INVALID_INVITATION = "invitation is invalid"

# The canonical tenant lifecycle (`docs/architecture/03-TENANCY.md` section 9, `docs/product/
# WORKFLOWS.md` section 1): Provisioned -> Onboarding -> Active -> Past due / grace -> Suspended ->
# Cancelled -> Purge. Onboarding is the only stage that legally completes into Active, and both
# pre-active stages route through it: a freshly provisioned school is "onboarding wizard pending" and
# the onboarding state is that wizard in progress. Completion is therefore permitted only from those two
# pre-active states. It must refuse every other source: re-running it on an already-Active school is not
# idempotent activation, and Past due, Suspended and Cancelled must never be reactivated by onboarding
# (reactivation is a deliberate platform action, not a side effect).
_ONBOARDING_COMPLETE_SOURCES = frozenset({School.Status.PROVISIONED, School.Status.ONBOARDING})

# Activation-code redemption moves a freshly provisioned school into Onboarding. A school that has
# already left Provisioned is not redeemed a second time: the retry after a lost response reads the
# durable state instead of consuming another code. A school that has left the onboarding path entirely
# (Past due, Suspended, Cancelled) is refused, because returning to Onboarding is a deliberate platform
# action and never a side effect of presenting a provisioning code.
_ACTIVATION_SOURCES = frozenset(
    {School.Status.PROVISIONED, School.Status.ONBOARDING, School.Status.ACTIVE}
)

# The activation surface is bounded per (school, account) and, when the deployment supplies one, per
# source address. A policy value read through a helper, not a literal in the service body, so an
# operator changes it with a setting and tests drive it without a shared store.
DEFAULT_ACTIVATION_ATTEMPT_LIMIT = 5
DEFAULT_ACTIVATION_ATTEMPT_WINDOW = timedelta(minutes=15)


def _activation_attempt_limits() -> tuple[int, timedelta]:
    limit = int(
        getattr(settings, "SCHOOL_ACTIVATION_ATTEMPT_LIMIT", DEFAULT_ACTIVATION_ATTEMPT_LIMIT)
    )
    window_seconds = int(
        getattr(
            settings,
            "SCHOOL_ACTIVATION_ATTEMPT_WINDOW_SECONDS",
            int(DEFAULT_ACTIVATION_ATTEMPT_WINDOW.total_seconds()),
        )
    )
    return limit, timedelta(seconds=window_seconds)


@dataclass(frozen=True, slots=True)
class ProvisionedSchool:
    """The result of provisioning: the school, the pending invitation and the one-time token."""

    school: School
    invitation: OwnerInvitation
    token: str


@dataclass(frozen=True, slots=True)
class IssuedInvitation:
    """The result of issuing or reissuing: the pending row and the one-time token."""

    invitation: OwnerInvitation
    token: str


@dataclass(frozen=True, slots=True)
class SchoolProfileView:
    """The school's institutional identity and its branding, if any."""

    school: School
    brand: SchoolBrand | None


class ActivationRedemption(Protocol):
    """The redemption outcome as this domain sees it. The control plane owns the concrete row."""

    @property
    def subscription_id(self) -> UUID: ...

    @property
    def school_id(self) -> UUID: ...

    @property
    def plan_id(self) -> UUID: ...

    @property
    def already_redeemed(self) -> bool: ...


class ActivationCodeRedeemer(Protocol):
    """The single control-plane capability this domain consumes, injected as a port.

    Defined here, at the domain that needs it, so the dependency points outward from the domain and the
    domain does not import the control plane. The composition root supplies Prompt 7's
    ``redeem_activation_code`` unchanged; its security logic is not duplicated here.
    """

    def __call__(
        self,
        code: str,
        *,
        now: datetime,
        expected_school_id: UUID | None = ...,
        redeemed_by_user_id: UUID | None = ...,
    ) -> ActivationRedemption: ...


@dataclass(frozen=True, slots=True)
class ActivationView:
    """Where a bound school sits on the activation path, and whether a code can still be redeemed."""

    school: School
    onboarding: bool
    active: bool
    can_redeem: bool


@dataclass(frozen=True, slots=True)
class ActivationOutcome:
    """The result of a redemption attempt: the school, and whether it was already past Provisioned."""

    school: School
    already_onboarded: bool


def _normalise_email(value: str) -> str:
    return value.strip().lower()


@contextmanager
def _platform_write_scope(school_id: UUID) -> Iterator[None]:
    """Bind the target school for a control-plane write to a tenant-owned row.

    Provisioning, reissue and revocation run on the platform plane where no tenant is bound, yet each
    must write or lock a tenant-owned ``owner_invitation`` row whose row-level-security ``WITH CHECK``
    requires the school's id. The service binds the school it is deliberately targeting, in both the
    request-context tenant (so the scoped manager admits the row) and the transaction-local GUC. The
    binding is scoped to the caller's transaction and cleared on exit, so it cannot leak.
    """
    with bound_tenant(TenantContext(school_id=school_id)):
        with connection.cursor() as cursor:
            cursor.execute("SELECT set_config(%s, %s, true)", [RLS_SESSION_SETTING, str(school_id)])
        try:
            yield
        finally:
            with connection.cursor() as cursor:
                cursor.execute("SELECT set_config(%s, %s, true)", [RLS_SESSION_SETTING, ""])


def _recipient_matches(user: User | None, recipient_email: str) -> bool:
    if user is None:
        return False
    return _normalise_email(user.email) == _normalise_email(recipient_email)


def _refuse(
    sink: SecurityEventSink | None,
    *,
    now: datetime,
    school_id: UUID | None,
    actor: Principal,
    entity_id: UUID | None,
    reason: str,
) -> None:
    if actor.platform_principal is not None:
        actor_kind, actor_id = "platform", actor.platform_principal.id
    elif actor.user is not None:
        actor_kind, actor_id = "tenant", actor.user.id
    else:
        actor_kind, actor_id = "unknown", None
    events.emit(
        sink,
        events.REFUSED,
        occurred_at=now,
        school_id=school_id,
        actor_kind=actor_kind,
        actor_id=actor_id,
        entity_id=entity_id,
        reason=reason,
    )


# The database enforces ADR-0023 section 1's "at most one pending invitation per school" through the
# partial unique index `owner_invitation_one_pending_per_school`. A caller cannot rely on the row lock
# alone because a lock cannot serialize two operations that find no pending row to lock, so the service
# translates the constraint violation into one non-disclosing conflict rather than letting a driver
# exception escape. The nested `atomic()` is a savepoint: it rolls the failed INSERT back without
# discarding whatever the caller's transaction already did, so the raised conflict is what wins.
def _issue_pending_invitation(
    *,
    school_id: UUID,
    recipient_email: str,
    token: str,
    now: datetime,
    expires_at: datetime,
    issued_by: UUID,
    issued_reason: str,
) -> OwnerInvitation:
    try:
        with transaction.atomic():
            return cast(
                OwnerInvitation,
                OwnerInvitation.objects.create(
                    school_id=school_id,
                    recipient_email=recipient_email,
                    token_hash=invitation_token_digest(token),
                    status=OwnerInvitation.Status.PENDING,
                    created_at=now,
                    expires_at=expires_at,
                    issued_by=issued_by,
                    issued_reason=issued_reason,
                ),
            )
    except IntegrityError as exc:
        raise ConflictError("a pending invitation already exists for this school") from exc


# --------------------------------------------------------------------------------------------------
# Event 1: control-plane provisioning (creates a school and a pending invitation, no authority)
# --------------------------------------------------------------------------------------------------


def provision_school_with_owner_invitation(
    principal: Principal,
    *,
    name: str,
    slug: str,
    recipient_email: str,
    reason: str,
    now: datetime,
    timezone: str = "Africa/Lagos",
    default_currency: str = "NGN",
    expires_in: timedelta = INVITATION_TTL,
    events_sink: SecurityEventSink | None = None,
) -> ProvisionedSchool:
    """Provision a school and bind one pending intended-owner invitation (ADR-0023 section 2).

    The actor is the platform principal; nothing here creates a membership, a role assignment or a
    tenant permission. The returned token is the only time the plaintext exists.
    """
    authorize_platform_provisioning(principal, now=now)
    actor = principal.platform_principal
    if actor is None:  # pragma: no cover - authorize_platform_provisioning refuses this principal
        raise ForbiddenError("Not permitted")
    reason = reason.strip()
    if not reason:
        raise ConflictError("a typed reason is required to provision a school")
    recipient = _normalise_email(recipient_email)
    if not recipient:
        raise ConflictError("an intended recipient is required")
    token = generate_invitation_token()
    with transaction.atomic():
        school = School.objects.create(
            name=name,
            slug=slug,
            status=School.Status.PROVISIONED,
            timezone=timezone,
            default_currency=default_currency,
        )
        with _platform_write_scope(school.id):
            invitation = _issue_pending_invitation(
                school_id=school.id,
                recipient_email=recipient,
                token=token,
                now=now,
                expires_at=now + expires_in,
                issued_by=actor.id,
                issued_reason=reason,
            )
            events.emit(
                events_sink,
                events.ISSUED,
                occurred_at=now,
                school_id=school.id,
                actor_kind="platform",
                actor_id=actor.id,
                entity_id=invitation.id,
                reason=reason,
            )
    return ProvisionedSchool(school=school, invitation=invitation, token=token)


def reissue_owner_invitation(
    principal: Principal,
    *,
    school_id: UUID,
    recipient_email: str,
    reason: str,
    now: datetime,
    expires_in: timedelta = INVITATION_TTL,
    events_sink: SecurityEventSink | None = None,
) -> IssuedInvitation:
    """Supersede every pending invitation for a school and issue a new one (recovery path).

    Reissue produces a new secret; the superseded rows keep their history and can never be satisfied.
    """
    authorize_platform_provisioning(principal, now=now)
    actor = principal.platform_principal
    if actor is None:  # pragma: no cover
        raise ForbiddenError("Not permitted")
    reason = reason.strip()
    if not reason:
        raise ConflictError("a typed reason is required to reissue an invitation")
    recipient = _normalise_email(recipient_email)
    if not recipient:
        raise ConflictError("an intended recipient is required")
    token = generate_invitation_token()
    with transaction.atomic(), _platform_write_scope(school_id):
        # Serialize reissues for one school on the school row, which exists even when no pending
        # invitation does - the case a lock on the pending set cannot cover. A competing reissue waits
        # here and then supersedes the winner's pending row, so both calls leave exactly one pending
        # invitation. The partial unique index is the independent database backstop beneath this.
        if School.objects.select_for_update().filter(id=school_id).first() is None:
            raise NotFoundError("not found")
        pending = list(
            OwnerInvitation.objects.select_for_update().filter(
                school_id=school_id, status=OwnerInvitation.Status.PENDING
            )
        )
        for stale in pending:
            stale.status = OwnerInvitation.Status.SUPERSEDED
            stale.superseded_at = now
            stale.save(update_fields=["status", "superseded_at"])
            # ADR-0025 section 5: superseding an invitation revokes every live bootstrap for it, so a
            # link already opened cannot outlive the invitation it belonged to.
            OwnerBootstrapSession.objects.filter(
                school_id=school_id, invitation=stale, revoked_at__isnull=True
            ).update(revoked_at=now, revoked_reason="superseded")
        invitation = _issue_pending_invitation(
            school_id=school_id,
            recipient_email=recipient,
            token=token,
            now=now,
            expires_at=now + expires_in,
            issued_by=actor.id,
            issued_reason=reason,
        )
        events.emit(
            events_sink,
            events.REISSUED,
            occurred_at=now,
            school_id=school_id,
            actor_kind="platform",
            actor_id=actor.id,
            entity_id=invitation.id,
            reason=reason,
        )
    return IssuedInvitation(invitation=invitation, token=token)


def revoke_owner_invitation(
    principal: Principal,
    *,
    school_id: UUID,
    invitation_id: UUID,
    reason: str,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> OwnerInvitation:
    """Revoke a pending invitation before use. A non-pending invitation is history, not revocable."""
    authorize_platform_provisioning(principal, now=now)
    actor = principal.platform_principal
    if actor is None:  # pragma: no cover
        raise ForbiddenError("Not permitted")
    reason = reason.strip()
    if not reason:
        raise ConflictError("a typed reason is required to revoke an invitation")
    with transaction.atomic(), _platform_write_scope(school_id):
        invitation = cast(
            OwnerInvitation | None,
            OwnerInvitation.objects.select_for_update()
            .filter(school_id=school_id, id=invitation_id)
            .first(),
        )
        if invitation is None:
            raise NotFoundError("not found")
        if invitation.status != OwnerInvitation.Status.PENDING:
            raise ConflictError("only a pending invitation can be revoked")
        invitation.status = OwnerInvitation.Status.REVOKED
        invitation.revoked_at = now
        invitation.revoked_reason = reason
        invitation.save(update_fields=["status", "revoked_at", "revoked_reason"])
        # ADR-0025 section 5: revoking an invitation revokes every live bootstrap for it.
        OwnerBootstrapSession.objects.filter(
            school_id=school_id, invitation=invitation, revoked_at__isnull=True
        ).update(revoked_at=now, revoked_reason="revoked")
        events.emit(
            events_sink,
            events.REVOKED,
            occurred_at=now,
            school_id=school_id,
            actor_kind="platform",
            actor_id=actor.id,
            entity_id=invitation.id,
            reason=reason,
        )
    return invitation


# --------------------------------------------------------------------------------------------------
# Event 2: recipient verification (proves control of the identifier, confers nothing)
# --------------------------------------------------------------------------------------------------


def _pending_invitation_for_token(
    token: str, *, school_id: UUID, lock: bool
) -> OwnerInvitation | None:
    """Resolve the token within the bound school, or nothing. The school comes from the tenant
    boundary, never from the token, so a token issued for another school cannot be satisfied here."""
    try:
        digest = invitation_token_digest(token)
    except InvitationTokenError:
        return None
    queryset = OwnerInvitation.objects.filter(
        token_hash=digest, status=OwnerInvitation.Status.PENDING
    )
    if lock:
        queryset = queryset.select_for_update()
    invitation = cast(OwnerInvitation | None, queryset.first())
    if invitation is None or invitation.school_id != school_id:
        return None
    return invitation


def verify_owner_invitation(
    principal: Principal,
    *,
    token: str,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> OwnerInvitation:
    """Prove the authenticated recipient controls the bound identifier. Grants no authority.

    Every failure raises the same non-disclosing ``NotFoundError``; a refusal is also a security event.
    """
    require_tenant_authentication(principal)
    school_id = require_tenant().school_id
    if school_id is None:  # pragma: no cover - require_tenant guarantees a bound school
        raise NotFoundError(_INVALID_INVITATION)
    invitation = _pending_invitation_for_token(token, school_id=school_id, lock=False)
    if invitation is None:
        _refuse(
            events_sink,
            now=now,
            school_id=school_id,
            actor=principal,
            entity_id=None,
            reason="unknown_or_stale",
        )
        raise NotFoundError(_INVALID_INVITATION)
    if invitation.expires_at <= now:
        _refuse(
            events_sink,
            now=now,
            school_id=school_id,
            actor=principal,
            entity_id=invitation.id,
            reason="expired",
        )
        raise NotFoundError(_INVALID_INVITATION)
    if not _recipient_matches(principal.user, invitation.recipient_email):
        _refuse(
            events_sink,
            now=now,
            school_id=school_id,
            actor=principal,
            entity_id=invitation.id,
            reason="wrong_recipient",
        )
        raise NotFoundError(_INVALID_INVITATION)
    return invitation


# --------------------------------------------------------------------------------------------------
# Event 3: acceptance establishes ordinary tenant authority (membership -> role assignment)
# --------------------------------------------------------------------------------------------------


def accept_owner_invitation(
    principal: Principal,
    *,
    token: str,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> OwnerInvitation:
    """Accept a verified invitation and establish the owner through the ordinary tenant path.

    Acceptance is atomic under a row lock, so two concurrent acceptances cannot both succeed. It
    creates at most the membership and role assignment ADR-0023 section 4 permits, and it refuses every
    stale state with the same generic error.
    """
    require_fresh_owner_authentication(principal, now=now)
    school_id = require_tenant().school_id
    if school_id is None:  # pragma: no cover - require_tenant guarantees a bound school
        raise NotFoundError(_INVALID_INVITATION)
    user = principal.user
    if user is None:  # pragma: no cover - require_fresh_owner_authentication refuses this
        raise NotFoundError(_INVALID_INVITATION)
    with transaction.atomic():
        invitation = _pending_invitation_for_token(token, school_id=school_id, lock=True)
        if (
            invitation is None
            or invitation.expires_at <= now
            or not _recipient_matches(user, invitation.recipient_email)
        ):
            if invitation is None:
                reason = "unknown_or_stale"
            elif invitation.expires_at <= now:
                reason = "expired"
            else:
                reason = "wrong_recipient"
            _refuse(
                events_sink,
                now=now,
                school_id=school_id,
                actor=principal,
                entity_id=None if invitation is None else invitation.id,
                reason=reason,
            )
            raise NotFoundError(_INVALID_INVITATION)
        invitation.status = OwnerInvitation.Status.ACCEPTED
        invitation.accepted_at = now
        invitation.accepted_by = user
        invitation.save(update_fields=["status", "accepted_at", "accepted_by"])
        membership, _created = SchoolMembership.objects.get_or_create(
            user=user,
            school_id=school_id,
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
        events.emit(
            events_sink,
            events.ACCEPTED,
            occurred_at=now,
            school_id=school_id,
            actor_kind="tenant",
            actor_id=user.id,
            entity_id=invitation.id,
            reason="",
        )
    return invitation


# --------------------------------------------------------------------------------------------------
# School identity, branding and onboarding (ordinary tenant-plane operations)
# --------------------------------------------------------------------------------------------------


def _country_code(value: str) -> str:
    candidate = value.strip().upper()
    if candidate == "":
        return ""
    if len(candidate) != 2 or not candidate.isalpha():
        raise ConflictError("country code must be a two-letter ISO 3166-1 alpha-2 code")
    return candidate


def _email(value: str) -> str:
    candidate = value.strip()
    if candidate == "":
        return ""
    try:
        validate_email(candidate)
    except ValidationError as exc:
        raise ConflictError("official email is not a valid address") from exc
    return candidate


def _name(value: str) -> str:
    """The one canonical official/display name. It is required and never blank.

    ``slug`` is not derived here and is not a parameter of ``configure_school``, so renaming a school
    can never silently rewrite the URL identity tenant resolution depends on.
    """
    candidate = value.strip()
    if candidate == "":
        raise ConflictError("school name is required")
    if len(candidate) > 255:
        raise ConflictError("school name is too long")
    return candidate


# The mission statement is optional free text. The limit matches the onboarding form's counter, but it
# is enforced here so a direct API caller cannot bypass the browser's ``maxlength``. Following the
# contact-field convention, it is a service-layer rule rather than a database constraint: the value is
# plain text, an empty value clears it, and it is never interpreted as CSS or markup.
_MISSION_STATEMENT_LIMIT = 2000


def _mission(value: str) -> str:
    candidate = value.strip()
    if len(candidate) > _MISSION_STATEMENT_LIMIT:
        raise ConflictError("mission statement is too long")
    return candidate


# Contact data, not an authentication factor: the phone is validated as a dialable string and nothing
# in this module treats it as an MFA or recovery identity.
_ALLOWED_PHONE_CHARACTERS = frozenset("0123456789+ ()-.")


def _phone(value: str) -> str:
    candidate = value.strip()
    if candidate == "":
        return ""
    if len(candidate) > 32:
        raise ConflictError("official phone is too long")
    if not any(character.isdigit() for character in candidate):
        raise ConflictError("official phone must contain at least one digit")
    if any(character not in _ALLOWED_PHONE_CHARACTERS for character in candidate):
        raise ConflictError("official phone contains characters that are not dialable")
    return candidate


def _website(value: str) -> str:
    """A committable contact URL. Only an absolute ``http``/``https`` URL is accepted.

    A scheme such as ``javascript:`` or ``data:`` is refused rather than stored, so the value cannot be
    replayed into a browser as script, and a relative or scheme-less value is refused because it is not
    a URL this system can commit to.
    """
    candidate = value.strip()
    if candidate == "":
        return ""
    parts = urlsplit(candidate)
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        raise ConflictError("official website must be an absolute http or https URL")
    return candidate


def _colour(value: str) -> str:
    try:
        return normalise_colour(value)
    except InvalidColourError as exc:
        raise ConflictError("colour must be canonical #rrggbb") from exc


def view_school_profile(
    principal: Principal, *, now: datetime, events_sink: SecurityEventSink | None = None
) -> SchoolProfileView:
    """Read the bound school's identity and branding."""
    school_id = require_tenant().school_id
    authorize_tenant(principal, _VIEW_PROFILE, object_school_id=school_id, now=now)
    school = School.objects.get(id=school_id)
    brand = SchoolBrand.objects.filter(school_id=school_id).first()
    return SchoolProfileView(school=school, brand=brand)


def configure_school(
    principal: Principal,
    *,
    now: datetime,
    name: str | None = None,
    official_email: str | None = None,
    official_phone: str | None = None,
    official_website: str | None = None,
    mission_statement: str | None = None,
    address_line_1: str | None = None,
    address_line_2: str | None = None,
    address_locality: str | None = None,
    address_region: str | None = None,
    address_postal_code: str | None = None,
    address_country_code: str | None = None,
) -> School:
    """Change the school's institutional identity and contact data.

    ``name`` is the one canonical name. ``slug`` is tenant-resolution identity and is deliberately not
    a parameter: changing the display name must not silently change the URL identity, and no caller can
    make it do so.
    """
    school_id = require_tenant().school_id
    authorize_tenant(principal, _CONFIGURE_SCHOOL, object_school_id=school_id, now=now)
    updates: dict[str, object] = {}
    if name is not None:
        updates["name"] = _name(name)
    if official_email is not None:
        updates["official_email"] = _email(official_email)
    if official_phone is not None:
        updates["official_phone"] = _phone(official_phone)
    if official_website is not None:
        updates["official_website"] = _website(official_website)
    if mission_statement is not None:
        # The mission is optional identity text: an empty value clears it, matching the contact
        # fields' single-empty-string convention. It is never stored as CSS or arbitrary branding.
        updates["mission_statement"] = _mission(mission_statement)
    if address_line_1 is not None:
        updates["address_line_1"] = address_line_1.strip()
    if address_line_2 is not None:
        updates["address_line_2"] = address_line_2.strip()
    if address_locality is not None:
        updates["address_locality"] = address_locality.strip()
    if address_region is not None:
        updates["address_region"] = address_region.strip()
    if address_postal_code is not None:
        updates["address_postal_code"] = address_postal_code.strip()
    if address_country_code is not None:
        updates["address_country_code"] = _country_code(address_country_code)
    with transaction.atomic():
        school = cast(School, School.objects.select_for_update().get(id=school_id))
        for field, value in updates.items():
            setattr(school, field, value)
        if updates:
            school.save(update_fields=list(updates))
    return school


def manage_branding(
    principal: Principal,
    *,
    now: datetime,
    motto: str | None = None,
    primary_colour: str | None = None,
    secondary_colour: str | None = None,
) -> SchoolBrand:
    """Create or change presentation branding. Colours are stored only as canonical ``#rrggbb``.

    ``primary_colour`` and ``secondary_colour`` are independent; setting one never derives the other,
    and neither can reach the platform brand (ARC-009): this writes only the school's own row. The logo
    is not accepted here: it changes only through the validated upload path in ``logo.py``, so a caller
    cannot set an arbitrary storage key as the school's logo.
    """
    school_id = require_tenant().school_id
    authorize_tenant(principal, _MANAGE_BRANDING, object_school_id=school_id, now=now)
    updates: dict[str, object] = {}
    if motto is not None:
        updates["motto"] = motto.strip()
    if primary_colour is not None:
        updates["primary_colour"] = _colour(primary_colour)
    if secondary_colour is not None:
        updates["secondary_colour"] = _colour(secondary_colour)
    with transaction.atomic():
        brand = cast(
            SchoolBrand | None,
            SchoolBrand.objects.select_for_update().filter(school_id=school_id).first(),
        )
        if brand is None:
            brand = SchoolBrand(school_id=school_id)
        for field, value in updates.items():
            setattr(brand, field, value)
        brand.save()
    return brand


def complete_onboarding(
    principal: Principal, *, now: datetime, events_sink: SecurityEventSink | None = None
) -> School:
    """Transition the bound school into the active lifecycle state."""
    school_id = require_tenant().school_id
    authorize_tenant(principal, _COMPLETE_ONBOARDING, object_school_id=school_id, now=now)
    with transaction.atomic():
        school = cast(School, School.objects.select_for_update().get(id=school_id))
        if school.status not in _ONBOARDING_COMPLETE_SOURCES:
            raise ConflictError("school is not in the onboarding state")
        school.status = School.Status.ACTIVE
        school.save(update_fields=["status"])
    events.emit(
        events_sink,
        events.ONBOARDED,
        occurred_at=now,
        school_id=school_id,
        actor_kind="tenant",
        actor_id=principal.user.id if principal.user else None,
        entity_id=school.id,
        reason="onboarding_complete",
    )
    return school


# --------------------------------------------------------------------------------------------------
# Activation-code redemption (tenant-plane, PROVISIONED -> ONBOARDING)
# --------------------------------------------------------------------------------------------------


def _activation_account(principal: Principal) -> str:
    user = principal.user
    return _normalise_email(user.email) if user is not None else "unknown"


def _assert_allowed(status: LimitStatus) -> None:
    if not status.allowed:
        raise RateLimitedError(
            "activation is temporarily unavailable",
            retry_after_seconds=status.retry_after_seconds,
        )


def _consume_activation_attempt(
    limiter: RateLimiter,
    keys: RateLimitKey,
    *,
    school_id: UUID | None,
    account: str,
    source_address: str,
    now: datetime,
) -> None:
    """Consume one attempt on the activation surface, keyed by school+account and, if known, source.

    The plaintext code is never part of a key or a log line. Rate limiting is a separate gate applied
    after authorization, never a substitute for it: an authenticated principal still has to hold the
    permission and pass every other layer before a counter is touched.
    """
    limit, window = _activation_attempt_limits()
    _assert_allowed(
        limiter.hit(
            keys.for_activation(school_id=school_id, account=account),
            limit=limit,
            window=window,
            now=now,
        )
    )
    if source_address:
        _assert_allowed(
            limiter.hit(
                keys.for_activation_source(address=source_address),
                limit=limit,
                window=window,
                now=now,
            )
        )


def activation_view(principal: Principal, *, now: datetime) -> ActivationView:
    """Read where the bound school sits on the activation path.

    This is the durable read a client uses after a lost redemption response, so a retry never has to
    consume a second code to learn the outcome. It is authorized by the ordinary profile-read
    permission and discloses only the bound school's lifecycle state.
    """
    school_id = require_tenant().school_id
    authorize_tenant(principal, _VIEW_PROFILE, object_school_id=school_id, now=now)
    school = School.objects.get(id=school_id)
    return ActivationView(
        school=school,
        onboarding=school.status in {School.Status.ONBOARDING, School.Status.ACTIVE},
        active=school.status == School.Status.ACTIVE,
        can_redeem=school.status == School.Status.PROVISIONED,
    )


def redeem_school_activation(
    principal: Principal,
    *,
    code: str,
    redeem: ActivationCodeRedeemer,
    limiter: RateLimiter,
    keys: RateLimitKey,
    now: datetime,
    source_address: str = "",
    events_sink: SecurityEventSink | None = None,
) -> ActivationOutcome:
    """Redeem a School Activation Code and move the bound school Provisioned -> Onboarding.

    Authorization runs in full before any row is read: authentication, the resolved tenant, an active
    membership, the canonical ``organization.complete_onboarding`` codename, and its [M][U] markers.
    The redemption is then bound to the server-derived school through ``expected_school_id``; no body or
    query field can name another school.

    The lock on the school row and the code's own ``select_for_update`` sit inside one transaction, so
    two concurrent redemptions produce one transition. A school already past Provisioned is returned
    unchanged without consuming a code, which is what makes the retry after a lost response safe. A
    failure propagates out of the transaction, so no partial state is committed. Atomicity is
    transactional, not distributed across processes.
    """
    school_id = require_tenant().school_id
    authorize_tenant(principal, _COMPLETE_ONBOARDING, object_school_id=school_id, now=now)
    with transaction.atomic():
        school = School.objects.select_for_update().get(id=school_id)
        if school.status not in _ACTIVATION_SOURCES:
            raise ConflictError("school cannot be activated from its current state")
        if school.status != School.Status.PROVISIONED:
            return ActivationOutcome(school=school, already_onboarded=True)
        _consume_activation_attempt(
            limiter,
            keys,
            school_id=school_id,
            account=_activation_account(principal),
            source_address=source_address,
            now=now,
        )
        redeem(
            code,
            now=now,
            expected_school_id=school_id,
            redeemed_by_user_id=principal.user.id if principal.user is not None else None,
        )
        school.status = School.Status.ONBOARDING
        school.save(update_fields=["status"])
    events.emit(
        events_sink,
        events.ACTIVATION_REDEEMED,
        occurred_at=now,
        school_id=school_id,
        actor_kind="tenant",
        actor_id=principal.user.id if principal.user else None,
        entity_id=school.id,
        reason="activation_code_redeemed",
    )
    return ActivationOutcome(school=school, already_onboarded=False)
