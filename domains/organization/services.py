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
from uuid import UUID

from django.core.exceptions import ValidationError  # type: ignore[import-untyped]
from django.core.validators import validate_email  # type: ignore[import-untyped]
from django.db import IntegrityError, connection, transaction  # type: ignore[import-untyped]

from domains.organization import events
from domains.organization.colours import InvalidColourError, normalise_colour
from domains.organization.events import SecurityEventSink
from domains.organization.models import OwnerInvitation, SchoolBrand
from domains.organization.policies import (
    authorize_platform_provisioning,
    authorize_tenant,
    require_fresh_owner_authentication,
    require_tenant_authentication,
)
from domains.organization.roles import OWNER_ROLE_TEMPLATE_ID
from domains.organization.tokens import (
    InvitationTokenError,
    generate_invitation_token,
    invitation_token_digest,
)
from platform_core.authorization.models import Role, RoleAssignment
from platform_core.authorization.policies import Principal
from platform_core.common.errors import ConflictError, ForbiddenError, NotFoundError
from platform_core.identity.models import SchoolMembership, User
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
            return OwnerInvitation.objects.create(
                school_id=school_id,
                recipient_email=recipient_email,
                token_hash=invitation_token_digest(token),
                status=OwnerInvitation.Status.PENDING,
                created_at=now,
                expires_at=expires_at,
                issued_by=issued_by,
                issued_reason=issued_reason,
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
        invitation = (
            OwnerInvitation.objects.select_for_update()
            .filter(school_id=school_id, id=invitation_id)
            .first()
        )
        if invitation is None:
            raise NotFoundError("not found")
        if invitation.status != OwnerInvitation.Status.PENDING:
            raise ConflictError("only a pending invitation can be revoked")
        invitation.status = OwnerInvitation.Status.REVOKED
        invitation.revoked_at = now
        invitation.revoked_reason = reason
        invitation.save(update_fields=["status", "revoked_at", "revoked_reason"])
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
    invitation = queryset.first()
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
        updates["name"] = name
    if official_email is not None:
        updates["official_email"] = _email(official_email)
    if official_phone is not None:
        updates["official_phone"] = official_phone.strip()
    if official_website is not None:
        updates["official_website"] = official_website.strip()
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
        school = School.objects.select_for_update().get(id=school_id)
        for field, value in updates.items():
            setattr(school, field, value)
        if updates:
            school.save(update_fields=list(updates))
    return school


def manage_branding(
    principal: Principal,
    *,
    now: datetime,
    logo_key: str | None = None,
    motto: str | None = None,
    primary_colour: str | None = None,
    secondary_colour: str | None = None,
) -> SchoolBrand:
    """Create or change presentation branding. Colours are stored only as canonical ``#rrggbb``.

    ``primary_colour`` and ``secondary_colour`` are independent; setting one never derives the other,
    and neither can reach the platform brand (ARC-009): this writes only the school's own row.
    """
    school_id = require_tenant().school_id
    authorize_tenant(principal, _MANAGE_BRANDING, object_school_id=school_id, now=now)
    updates: dict[str, object] = {}
    if logo_key is not None:
        updates["logo_key"] = logo_key.strip()
    if motto is not None:
        updates["motto"] = motto.strip()
    if primary_colour is not None:
        updates["primary_colour"] = _colour(primary_colour)
    if secondary_colour is not None:
        updates["secondary_colour"] = _colour(secondary_colour)
    with transaction.atomic():
        brand = SchoolBrand.objects.select_for_update().filter(school_id=school_id).first()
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
        school = School.objects.select_for_update().get(id=school_id)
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
