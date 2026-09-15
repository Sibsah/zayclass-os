"""Shared fixtures for the organization-domain suites.

Kept separate from the ``test_*.py`` modules so the isolation, authorization and security suites build
principals and bound tenants the same way. Nothing here disables a policy: ``bind`` sets the same
``app.current_school_id`` GUC a request sets, and ``tenant_scope`` binds both the request-context tenant
and that GUC for the duration of a service call.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from django.db import connection  # type: ignore[import-untyped]

from platform_core.authorization.models import Role, RoleAssignment, RolePermission
from platform_core.authorization.policies import Principal, load_tenant_permissions
from platform_core.identity.models import PlatformPrincipal, SchoolMembership, User
from platform_core.tenancy.context import TenantContext, bound_tenant
from platform_core.tenancy.models import School

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
STEP_UP = NOW - timedelta(minutes=1)
UNUSABLE = "x"
TENANT_SETTING = "app.current_school_id"


def bind(school_id: UUID | None) -> None:
    """Bind the row-level-security tenant GUC on the Django connection."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT set_config(%s, %s, true)", [TENANT_SETTING, str(school_id) if school_id else ""]
        )


@contextmanager
def tenant_scope(school_id: UUID) -> Iterator[TenantContext]:
    """Bind both the request-context tenant and the database GUC to one school."""
    bind(school_id)
    try:
        with bound_tenant(TenantContext(school_id=school_id)) as context:
            yield context
    finally:
        bind(None)


def make_school(slug: str | None = None, *, status: str = School.Status.PROVISIONED) -> School:
    slug = slug or f"s-{uuid4().hex[:10]}"
    return School.objects.create(name=f"School {slug}", slug=slug, status=status)


def make_user(email: str | None = None) -> User:
    return User.objects.create(
        email=email or f"u-{uuid4().hex[:10]}@example.com", password_hash=UNUSABLE
    )


def platform_actor(
    permission: str,
    *,
    email: str | None = None,
    mfa: bool = True,
    step_up: datetime | None = STEP_UP,
) -> tuple[Principal, PlatformPrincipal]:
    address = email or f"{permission.rsplit('.', 1)[-1]}-{uuid4().hex[:10]}@example.com"
    actor = PlatformPrincipal.objects.create(email=address, password_hash=UNUSABLE)
    principal = Principal(
        user=None,
        platform_principal=actor,
        membership=None,
        tenant=TenantContext(school_id=None, is_platform=True),
        authenticated=True,
        mfa_satisfied=mfa,
        step_up_at=step_up,
        permissions=frozenset({permission}),
    )
    return principal, actor


def tenant_actor(
    user: User,
    school_id: UUID | None,
    permissions: frozenset[str],
    *,
    membership: SchoolMembership | None = None,
    mfa: bool = True,
    step_up: datetime | None = STEP_UP,
) -> Principal:
    return Principal(
        user=user,
        platform_principal=None,
        membership=membership,
        tenant=TenantContext(school_id=school_id),
        authenticated=True,
        mfa_satisfied=mfa,
        step_up_at=step_up,
        permissions=permissions,
    )


def member(
    user: User, school_id: UUID, *, status: str = SchoolMembership.Status.ACTIVE
) -> SchoolMembership:
    bind(school_id)
    try:
        return SchoolMembership.objects.create(
            user=user,
            school_id=school_id,
            person_type=SchoolMembership.PersonType.STAFF,
            status=status,
        )
    finally:
        bind(None)


def grant_role(membership: SchoolMembership, codenames: tuple[str, ...], *, name: str) -> Role:
    """Create a school-owned role carrying ``codenames`` and assign it to a membership."""
    school_id = membership.school_id
    bind(school_id)
    try:
        role = Role.objects.create(school_id=school_id, name=name, is_template=False)
        for codename in codenames:
            RolePermission.objects.create(role=role, permission_id=codename)
        RoleAssignment.objects.create(membership=membership, role=role)
        return role
    finally:
        bind(None)


def permissions_for(membership: SchoolMembership) -> frozenset[str]:
    """Resolve a membership's effective codenames the way the request path does."""
    bind(membership.school_id)
    try:
        return load_tenant_permissions(membership, now=NOW)
    finally:
        bind(None)
