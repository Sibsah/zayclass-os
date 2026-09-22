"""Staff invitations: create a staff identity and confer responsibilities without a raw user id (PD-064).

PD-064 records the gap this service closes. A proprietor adding a staff member must not be asked for a
``User`` id: they supply the person's details and the responsibilities to confer, and the intended
recipient accepts with a single-use link. The pattern is the ratified owner-invitation one (ADR-0023
section 3): a CSPRNG secret is returned once at issuance and stored only as a keyed HMAC-SHA256 digest,
the invitation is bound to one recipient email and the bound school, and every stale or mismatched state
fails closed with the same non-disclosing error.

Acceptance is where authority comes into existence, atomically:

* an existing ``User`` with the recipient email is bound - never duplicated;
* otherwise a ``User`` is created for the recipient who chooses their own password;
* the staff ``SchoolMembership`` is created or activated;
* the ``StaffProfile`` employment record is created from the invitation's details, or the existing one is
  used; and
* each stored responsibility becomes a ``RoleAssignment``.

The responsibilities were checked against the ADR-0024 ceiling when they were chosen, so a bundle that
could not be conferred then is not stored for later. The issuer's ceiling is not re-run at acceptance
(the accepting actor is the recipient, and the issuer's authority then is not available), but each
stored role is re-checked against the grantor-independent invariants - not the Owner template, non-empty,
every codename delegable - so a role edited after issuance cannot smuggle non-delegable authority
through an old invitation. The initial photo, when supplied, is transferred to the new staff photograph
at acceptance and removed if the invitation settles without acceptance.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import cast
from uuid import UUID, uuid4

from django.contrib.auth import password_validation  # type: ignore[import-untyped]
from django.core.exceptions import (  # type: ignore[import-untyped]
    ValidationError as DjangoValidationError,
)
from django.core.validators import validate_email  # type: ignore[import-untyped]
from django.db import IntegrityError, transaction  # type: ignore[import-untyped]

from domains.enrollment import events
from domains.enrollment.delegation import (
    ASSIGN_ROLE,
    require_delegable_roles,
    require_storable_roles,
)
from domains.enrollment.events import SecurityEventSink
from domains.enrollment.models import StaffInvitation, StaffInvitationResponsibility, StaffProfile
from domains.enrollment.photos import validate_student_photo
from domains.enrollment.policies import authorize_tenant, require_staff_plane
from domains.enrollment.services import STAFF_MANAGE_PROFILE, _find
from domains.enrollment.staff_photos import StaffPhotoStorage
from domains.organization.services import (
    digests_match,
    generate_invitation_token,
    invitation_token_digest,
)
from platform_core.authorization.models import Role, RoleAssignment
from platform_core.authorization.policies import Principal
from platform_core.common.errors import ConflictError, ForbiddenError, NotFoundError
from platform_core.identity.authentication import hash_password
from platform_core.identity.models import SchoolMembership, User, UserCredential
from platform_core.storage.keys import tenant_object_key
from platform_core.tenancy.context import require_tenant

INVITATION_TTL = timedelta(days=7)

_INVALID_INVITATION = "invitation is invalid"
_PHOTO_DOMAIN = "staff-invitation-photo"

_PENDING = StaffInvitation.Status.PENDING


@dataclass(frozen=True, slots=True)
class IssuedStaffInvitation:
    """The invitation row plus the one-time plaintext secret. The secret is never persisted."""

    invitation: StaffInvitation
    token: str


@dataclass(frozen=True, slots=True)
class StaffInvitationView:
    """The non-sensitive display a recipient needs to confirm the invitation before accepting."""

    invitation_id: UUID
    recipient_email: str
    first_name: str
    last_name: str
    job_title: str
    category: str
    expires_at: datetime
    responsibilities: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AcceptedStaffInvitation:
    invitation: StaffInvitation
    user: User
    membership: SchoolMembership
    staff_profile: StaffProfile
    created_user: bool


def _normalise_email(value: str) -> str:
    return value.strip().lower()


def _require_email(value: str) -> str:
    candidate = _normalise_email(value)
    try:
        validate_email(candidate)
    except DjangoValidationError as exc:
        raise ConflictError("a valid recipient email is required") from exc
    return candidate


def _require_reason(reason: str) -> str:
    candidate = reason.strip()
    if not candidate:
        raise ConflictError("a typed reason is required")
    return candidate


def _validate_password(password: str, email: str) -> None:
    candidate = User(email=email)
    try:
        password_validation.validate_password(password, user=candidate)
    except DjangoValidationError as exc:
        raise ConflictError("password does not meet the password policy") from exc


def _bound_school_id() -> UUID:
    """The bound school as a concrete id. ``require_tenant`` already refuses an unbound context."""
    school_id = require_tenant().school_id
    if school_id is None:  # pragma: no cover - require_tenant guarantees a bound school
        raise NotFoundError(_INVALID_INVITATION)
    return school_id


def _pending_invitation_for_token(
    token: str, *, school_id: UUID, lock: bool
) -> StaffInvitation | None:
    if not token:
        return None
    queryset = StaffInvitation.objects.filter(
        school_id=school_id, status=_PENDING, token_hash=invitation_token_digest(token)
    )
    if lock:
        queryset = queryset.select_for_update()
    invitation = cast("StaffInvitation | None", queryset.first())
    if invitation is None or not digests_match(
        invitation.token_hash, invitation_token_digest(token)
    ):
        return None
    return invitation


def _refuse(
    events_sink: SecurityEventSink | None,
    *,
    now: datetime,
    school_id: UUID,
    actor: Principal | None,
    entity_id: UUID | None,
    reason: str,
) -> None:
    actor_id = None
    if actor is not None and actor.user is not None:
        actor_id = actor.user.id
    events.emit(
        events_sink,
        events.STAFF_INVITATION_REVOKED if reason == "revoked" else events.REFUSED,
        occurred_at=now,
        school_id=school_id,
        actor_kind="tenant" if actor_id is not None else "unknown",
        actor_id=actor_id,
        entity_id=entity_id,
        reason=reason,
    )


def issue_staff_invitation(
    principal: Principal,
    *,
    recipient_email: str,
    first_name: str,
    last_name: str,
    reason: str,
    now: datetime,
    job_title: str = "",
    category: str = StaffProfile.Category.ACADEMIC,
    employee_number: str = "",
    personal_phone: str = "",
    role_ids: list[UUID] | None = None,
    staff_profile_id: UUID | None = None,
    initial_photo: bytes | None = None,
    storage: StaffPhotoStorage | None = None,
    expires_in: timedelta = INVITATION_TTL,
    events_sink: SecurityEventSink | None = None,
) -> IssuedStaffInvitation:
    """Issue a single-use invitation bound to one recipient email, school and responsibility set.

    Printing the recipient's raw user id is structurally impossible here: the person is identified by
    the email that will receive the invitation. The responsibilities are validated against the ceiling
    before anything is stored, so an invitation can never be a deferred escalation.
    """
    school_id = _bound_school_id()
    authorize_tenant(principal, STAFF_MANAGE_PROFILE, object_school_id=school_id, now=now)
    require_staff_plane(principal)
    typed_reason = _require_reason(reason)
    recipient = _require_email(recipient_email)
    if category not in StaffProfile.Category.values:
        raise ConflictError("unknown staff category")
    if staff_profile_id is not None:
        _find(StaffProfile, staff_profile_id)
    roles: list[Role] = []
    if role_ids:
        authorize_tenant(principal, ASSIGN_ROLE, object_school_id=school_id, now=now)
        roles = require_delegable_roles(principal, role_ids=list(role_ids))

    photo_key = ""
    photo_content_type = ""
    photo_size: int | None = None
    photo_width: int | None = None
    photo_height: int | None = None
    if initial_photo is not None:
        if storage is None:
            raise ConflictError("photo storage is not configured")
        validated = validate_student_photo(initial_photo)
        photo_key = tenant_object_key(_PHOTO_DOMAIN, uuid4(), f"passport.{validated.extension}")
        storage.put(photo_key, validated.data, validated.content_type)
        photo_content_type = validated.content_type
        photo_size = len(validated.data)
        photo_width = validated.width
        photo_height = validated.height

    token = generate_invitation_token()
    actor_id = principal.user.id if principal.user is not None else None
    if actor_id is None:  # pragma: no cover - require_staff_plane guarantees a user principal
        raise ForbiddenError("Not permitted")
    try:
        with transaction.atomic():
            previous = (
                StaffInvitation.objects.select_for_update()
                .filter(school_id=school_id, recipient_email=recipient, status=_PENDING)
                .first()
            )
            if previous is not None:
                previous.status = StaffInvitation.Status.SUPERSEDED
                previous.superseded_at = now
                previous.save(update_fields=["status", "superseded_at"])
                if previous.initial_photo_key and storage is not None:
                    storage.remove(previous.initial_photo_key)
            try:
                invitation: StaffInvitation = StaffInvitation.objects.create(
                    school_id=school_id,
                    recipient_email=recipient,
                    token_hash=invitation_token_digest(token),
                    status=_PENDING,
                    first_name=first_name.strip(),
                    last_name=last_name.strip(),
                    job_title=job_title.strip(),
                    category=category,
                    employee_number=employee_number.strip(),
                    personal_phone=personal_phone.strip(),
                    staff_profile_id=staff_profile_id,
                    initial_photo_key=photo_key,
                    initial_photo_content_type=photo_content_type,
                    initial_photo_size=photo_size,
                    initial_photo_width=photo_width,
                    initial_photo_height=photo_height,
                    created_at=now,
                    expires_at=now + expires_in,
                    issued_by=actor_id,
                    issued_reason=typed_reason,
                )
            except IntegrityError as exc:
                raise ConflictError(
                    "a pending invitation already exists for this recipient"
                ) from exc
            for role in roles:
                StaffInvitationResponsibility.objects.create(
                    school_id=school_id, invitation=invitation, role=role
                )
    except BaseException:
        if photo_key and storage is not None:
            storage.remove(photo_key)
        raise
    events.emit(
        events_sink,
        events.STAFF_INVITATION_ISSUED,
        occurred_at=now,
        school_id=school_id,
        actor_kind="tenant",
        actor_id=actor_id,
        entity_id=invitation.id,
        reason=typed_reason,
    )
    return IssuedStaffInvitation(invitation=invitation, token=token)


def revoke_staff_invitation(
    principal: Principal,
    *,
    invitation_id: UUID,
    reason: str,
    now: datetime,
    storage: StaffPhotoStorage | None = None,
    events_sink: SecurityEventSink | None = None,
) -> StaffInvitation:
    """End a pending invitation non-destructively (ADR-0017). Nothing is ever hard-deleted."""
    school_id = _bound_school_id()
    authorize_tenant(principal, STAFF_MANAGE_PROFILE, object_school_id=school_id, now=now)
    require_staff_plane(principal)
    typed_reason = _require_reason(reason)
    with transaction.atomic():
        invitation = _find(StaffInvitation, invitation_id)
        if invitation.status != _PENDING:
            raise ConflictError("the invitation is not pending")
        invitation.status = StaffInvitation.Status.REVOKED
        invitation.revoked_at = now
        invitation.revoked_reason = typed_reason
        invitation.save(update_fields=["status", "revoked_at", "revoked_reason"])
        if invitation.initial_photo_key and storage is not None:
            storage.remove(invitation.initial_photo_key)
    _refuse(
        events_sink,
        now=now,
        school_id=school_id,
        actor=principal,
        entity_id=invitation.id,
        reason="revoked",
    )
    return invitation


def set_staff_invitation_photo(
    principal: Principal,
    *,
    invitation_id: UUID,
    data: bytes,
    now: datetime,
    storage: StaffPhotoStorage,
    events_sink: SecurityEventSink | None = None,
) -> StaffInvitation:
    """Attach or replace the optional initial photograph on a pending invitation.

    The same bounded, re-encoded intake as the canonical staff photograph; the object is provisional and
    is transferred to the new staff photograph at acceptance, or removed if the invitation settles first.
    """
    school_id = _bound_school_id()
    authorize_tenant(principal, STAFF_MANAGE_PROFILE, object_school_id=school_id, now=now)
    require_staff_plane(principal)
    validated = validate_student_photo(data)
    key = tenant_object_key(_PHOTO_DOMAIN, uuid4(), f"passport.{validated.extension}")
    storage.put(key, validated.data, validated.content_type)
    try:
        with transaction.atomic():
            invitation = _find(StaffInvitation, invitation_id)
            if invitation.status != _PENDING:
                raise ConflictError("the invitation is not pending")
            previous_key = invitation.initial_photo_key
            invitation.initial_photo_key = key
            invitation.initial_photo_content_type = validated.content_type
            invitation.initial_photo_size = len(validated.data)
            invitation.initial_photo_width = validated.width
            invitation.initial_photo_height = validated.height
            invitation.save(
                update_fields=[
                    "initial_photo_key",
                    "initial_photo_content_type",
                    "initial_photo_size",
                    "initial_photo_width",
                    "initial_photo_height",
                ]
            )
            if previous_key:
                storage.remove(previous_key)
    except BaseException:
        storage.remove(key)
        raise
    events.emit(
        events_sink,
        events.STAFF_PHOTO_SET,
        occurred_at=now,
        school_id=school_id,
        actor_kind="tenant",
        actor_id=principal.user.id if principal.user is not None else None,
        entity_id=invitation.id,
    )
    return invitation


def staff_invitation_view(invitation: StaffInvitation) -> StaffInvitationView:
    names = tuple(
        link.role.name for link in invitation.responsibilities.select_related("role").all()
    )
    return StaffInvitationView(
        invitation_id=invitation.id,
        recipient_email=invitation.recipient_email,
        first_name=invitation.first_name,
        last_name=invitation.last_name,
        job_title=invitation.job_title,
        category=invitation.category,
        expires_at=invitation.expires_at,
        responsibilities=names,
    )


def verify_staff_invitation(
    principal: Principal | None,
    *,
    token: str,
    now: datetime,
    events_sink: SecurityEventSink | None = None,
) -> StaffInvitationView:
    """Resolve a pending invitation for display. Grants no authority; every failure is not-found."""
    school_id = _bound_school_id()
    invitation = _pending_invitation_for_token(token, school_id=school_id, lock=False)
    if invitation is None or invitation.expires_at <= now:
        reason = "unknown_or_stale" if invitation is None else "expired"
        _refuse(
            events_sink,
            now=now,
            school_id=school_id,
            actor=principal,
            entity_id=None if invitation is None else invitation.id,
            reason=reason,
        )
        raise NotFoundError(_INVALID_INVITATION)
    return staff_invitation_view(invitation)


def accept_staff_invitation(
    principal: Principal | None,
    *,
    token: str,
    password: str | None,
    now: datetime,
    storage: StaffPhotoStorage | None = None,
    events_sink: SecurityEventSink | None = None,
) -> AcceptedStaffInvitation:
    """Accept a verified invitation and establish the staff identity atomically.

    An existing user with the recipient email is bound after proving it is the same authenticated
    principal, and its password is never touched. A new user is created with the password the recipient
    chose, validated against the configured policy. The membership, employment record and every stored
    responsibility are written under one row lock, so two concurrent acceptances cannot both succeed and
    a partial identity cannot be left behind.
    """
    school_id = _bound_school_id()
    if not token:
        raise NotFoundError(_INVALID_INVITATION)
    with transaction.atomic():
        invitation = _pending_invitation_for_token(token, school_id=school_id, lock=True)
        if invitation is None or invitation.expires_at <= now:
            reason = "unknown_or_stale" if invitation is None else "expired"
            _refuse(
                events_sink,
                now=now,
                school_id=school_id,
                actor=principal,
                entity_id=None if invitation is None else invitation.id,
                reason=reason,
            )
            raise NotFoundError(_INVALID_INVITATION)

        existing = cast(
            "User | None",
            User.objects.filter(email__iexact=invitation.recipient_email).first(),
        )
        created_user = False
        if existing is not None:
            if (
                principal is None
                or not principal.authenticated
                or principal.user is None
                or principal.user.id != existing.id
            ):
                _refuse(
                    events_sink,
                    now=now,
                    school_id=school_id,
                    actor=principal,
                    entity_id=invitation.id,
                    reason="wrong_recipient",
                )
                raise ForbiddenError("Not permitted")
            user = existing
        else:
            if password is None or password == "":
                raise ConflictError("a password is required to activate the account")
            _validate_password(password, invitation.recipient_email)
            user = User.objects.create(
                email=invitation.recipient_email,
                password_hash=hash_password(password),
                status=User.Status.ACTIVE,
            )
            UserCredential.objects.update_or_create(
                user=user, kind=UserCredential.Kind.PASSWORD, defaults={"rotated_at": now}
            )
            created_user = True

        membership, profile = commit_staff_acceptance(
            invitation=invitation, user=user, now=now, storage=storage
        )
    events.emit(
        events_sink,
        events.STAFF_INVITATION_ACCEPTED,
        occurred_at=now,
        school_id=school_id,
        actor_kind="tenant",
        actor_id=user.id,
        entity_id=invitation.id,
        reason="",
    )
    return AcceptedStaffInvitation(
        invitation=invitation,
        user=user,
        membership=membership,
        staff_profile=profile,
        created_user=created_user,
    )


def commit_staff_acceptance(
    *,
    invitation: StaffInvitation,
    user: User,
    now: datetime,
    storage: StaffPhotoStorage | None = None,
) -> tuple[SchoolMembership, StaffProfile]:
    """Write the membership, employment record and responsibilities, then consume the invitation.

    Shared by the authenticated acceptance path and the claim flow so both establish authority the same
    way. It must run inside a transaction that already holds the invitation row lock; it never creates
    the ``User`` (the caller has proved or created the recipient) and never validates a password.
    """
    school_id = invitation.school_id
    membership, _created = SchoolMembership.objects.get_or_create(
        user=user,
        school_id=school_id,
        person_type=SchoolMembership.PersonType.STAFF,
        defaults={"status": SchoolMembership.Status.ACTIVE},
    )
    if membership.status != SchoolMembership.Status.ACTIVE:
        membership.status = SchoolMembership.Status.ACTIVE
        membership.save(update_fields=["status"])

    profile: StaffProfile
    if invitation.staff_profile_id is not None:
        profile = _find(StaffProfile, invitation.staff_profile_id)
    else:
        profile, _profile_created = StaffProfile.objects.get_or_create(
            school_id=school_id,
            user=user,
            defaults={
                "first_name": invitation.first_name,
                "last_name": invitation.last_name,
                "job_title": invitation.job_title,
                "category": invitation.category,
                "employee_number": invitation.employee_number,
                "personal_phone": invitation.personal_phone,
                "employment_status": "active",
            },
        )

    stored = list(
        StaffInvitationResponsibility.objects.filter(invitation=invitation)
        .select_related("role")
        .all()
    )
    require_storable_roles([link.role for link in stored])
    for responsibility in stored:
        RoleAssignment.objects.get_or_create(membership=membership, role=responsibility.role)

    invitation.status = StaffInvitation.Status.ACCEPTED
    invitation.accepted_at = now
    invitation.accepted_by = user
    _transfer_initial_photo(invitation=invitation, profile=profile, now=now, storage=storage)
    invitation.save(update_fields=["status", "accepted_at", "accepted_by"])
    return membership, profile


def _transfer_initial_photo(
    *,
    invitation: StaffInvitation,
    profile: StaffProfile,
    now: datetime,
    storage: StaffPhotoStorage | None,
) -> None:
    """Create the staff photograph from the invitation's provisional object, if one was supplied."""
    from domains.enrollment.models import StaffPhoto

    if not invitation.initial_photo_key:
        return
    current = StaffPhoto.objects.filter(staff_profile=profile, superseded_at__isnull=True).first()
    if current is not None:
        current.superseded_at = now
        current.superseded_by = invitation.accepted_by_id
        current.save(update_fields=["superseded_at", "superseded_by"])
    StaffPhoto.objects.create(
        school_id=invitation.school_id,
        staff_profile=profile,
        object_key=invitation.initial_photo_key,
        content_type=invitation.initial_photo_content_type,
        size_bytes=invitation.initial_photo_size or 0,
        width=invitation.initial_photo_width or 1,
        height=invitation.initial_photo_height or 1,
        uploaded_by=invitation.accepted_by_id,
        uploaded_at=now,
    )
