from __future__ import annotations

from datetime import datetime
from typing import cast
from uuid import UUID

from django.contrib.auth import password_validation  # type: ignore[import-untyped]
from django.core.exceptions import (  # type: ignore[import-untyped]
    ValidationError as DjangoValidationError,
)
from django.db import transaction  # type: ignore[import-untyped]

from platform_core.common.errors import ConflictError, ForbiddenError, UnauthorizedError
from platform_core.identity import events
from platform_core.identity.authentication import (
    hash_password,
    password_matches,
    verify_credential,
)
from platform_core.identity.events import SecurityEventSink
from platform_core.identity.models import (
    PlatformPrincipal,
    PlatformSession,
    SchoolMembership,
    Session,
    SupportAccessGrant,
    User,
    UserCredential,
)
from platform_core.tenancy.context import TenantContext


def memberships_for(user: User) -> list[SchoolMembership]:
    return list(SchoolMembership.objects.filter(user=user, status=SchoolMembership.Status.ACTIVE))


def membership_school_ids(user: User) -> set[UUID]:
    return {row.school_id for row in memberships_for(user)}


def assert_tenant_session(session: Session, *, now: datetime) -> User:
    if session.revoked_at is not None or session.expires_at <= now:
        raise UnauthorizedError("invalid_credentials")
    user = cast(User, session.user)
    if user.status != User.Status.ACTIVE:
        raise UnauthorizedError("invalid_credentials")
    return user


def assert_platform_session(session: PlatformSession, *, now: datetime) -> PlatformPrincipal:
    if session.revoked_at is not None or session.expires_at <= now:
        raise UnauthorizedError("invalid_credentials")
    principal = cast(PlatformPrincipal, session.platform_principal)
    if principal.status != PlatformPrincipal.Status.ACTIVE:
        raise UnauthorizedError("invalid_credentials")
    return principal


def live_support_grant(
    principal: PlatformPrincipal, school_id: UUID, *, now: datetime
) -> SupportAccessGrant:
    grant = cast(
        "SupportAccessGrant | None",
        (
            SupportAccessGrant.objects.filter(
                platform_principal=principal,
                school_id=school_id,
                expires_at__gt=now,
            )
            .order_by("-granted_at")
            .first()
        ),
    )
    if grant is None:
        raise ForbiddenError("not permitted")
    return grant


def tenant_context_from_session(session: Session) -> TenantContext:
    return TenantContext(school_id=session.active_school_id, is_platform=False)


def platform_session_has_no_tenant(session: PlatformSession) -> bool:
    return not hasattr(session, "active_school_id")


def user_cannot_become_platform(user: User) -> bool:
    return not hasattr(user, "is_platform_principal")


def invalidate_other_sessions(
    *,
    user: User,
    keep_session_id: UUID | None,
    now: datetime,
    reason: str = "credential_change",
) -> int:
    """Revoke every live session for a user except, optionally, the caller's own.

    A credential change is the point at which every session minted from the old secret must stop
    working. Naming the current session keeps the user who made the change signed in; omitting it
    signs everyone out, which is the correct behaviour for a reset completed elsewhere.
    """
    queryset = Session.objects.filter(user=user, revoked_at__isnull=True)
    if keep_session_id is not None:
        queryset = queryset.exclude(pk=keep_session_id)
    return int(queryset.update(revoked_at=now, revoked_reason=reason))


def rotate_credential(
    *,
    user: User,
    new_password: str,
    now: datetime,
    keep_session_id: UUID | None = None,
) -> None:
    """Replace a user's password and invalidate the sessions that predate the change.

    The password write, the credential rotation stamp and the session revocation share one
    transaction, so there is no window in which a session outlives the credential it was minted
    from (PRM-059 credential-change clause, SEC-061).
    """
    with transaction.atomic():
        user.password_hash = hash_password(new_password)
        user.save(update_fields=["password_hash"])
        UserCredential.objects.update_or_create(
            user=user,
            kind=UserCredential.Kind.PASSWORD,
            defaults={"rotated_at": now},
        )
        invalidate_other_sessions(
            user=user, keep_session_id=keep_session_id, now=now, reason="credential_change"
        )


def change_own_password(
    *,
    user: User,
    current_password: str,
    new_password: str,
    now: datetime,
    keep_session_id: UUID | None = None,
    school_id: UUID | None = None,
    events_sink: SecurityEventSink | None = None,
) -> None:
    """Change an authenticated user's own password after re-proving the current one.

    The current password is verified against the stored digest, so a live session alone cannot rotate
    the credential (SEC-061). The new password passes the configured policy, is refused if it is the
    password already on file, and then ``rotate_credential`` writes the hash, stamps the credential and
    revokes every other session in one transaction. Naming ``keep_session_id`` keeps the caller signed
    in; the change is reported as a security event.
    """
    if not verify_credential(user, current_password):
        raise UnauthorizedError("the current password is incorrect")
    if password_matches(new_password, user.password_hash):
        raise ConflictError("choose a password that is not the current one")
    candidate = User(email=user.email)
    try:
        password_validation.validate_password(new_password, user=candidate)
    except DjangoValidationError as exc:
        raise ConflictError("password does not meet the password policy") from exc
    rotate_credential(
        user=user, new_password=new_password, now=now, keep_session_id=keep_session_id
    )
    events.emit(
        events_sink,
        events.CREDENTIAL_CHANGED,
        occurred_at=now,
        actor_id=user.id,
        school_id=school_id,
        reason="self_service",
    )
