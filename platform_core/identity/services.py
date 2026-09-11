from __future__ import annotations

from datetime import datetime
from typing import cast
from uuid import UUID

from django.db import transaction  # type: ignore[import-untyped]

from platform_core.common.errors import ForbiddenError, UnauthorizedError
from platform_core.identity.authentication import hash_password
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
