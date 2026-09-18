"""Shared helpers for the enrollment-domain unit and integration suites.

Same contract as ``tests.academics.support``: an actor is an active staff membership plus a
school-owned role carrying exactly the codenames the service demands, built with the helpers in
``tests.organization.support`` rather than a copy of them. The suites open ``tenant_scope`` only for
the service call under test; the seeding helpers here manage their own binding and are called at the
top level, never nested, because ``member``/``grant_role`` clear the row-level-security GUC on exit.
"""

from __future__ import annotations

from uuid import UUID, uuid4

from domains.enrollment import services
from domains.enrollment.models import StaffProfile
from platform_core.authorization.policies import Principal
from platform_core.identity.models import SchoolMembership, User
from tests.organization.support import (
    NOW,
    bind,
    grant_role,
    make_user,
    member,
    permissions_for,
    tenant_actor,
    tenant_scope,
)


def enrollment_actor(school_id: UUID, codenames: tuple[str, ...]) -> Principal:
    """A tenant staff principal holding exactly ``codenames`` in ``school_id``."""
    user = make_user()
    membership = member(user, school_id)
    grant_role(membership, codenames, name=f"enrollment-{uuid4().hex[:8]}")
    return tenant_actor(user, school_id, permissions_for(membership), membership=membership)


def make_membership(
    user: User,
    school_id: UUID,
    *,
    person_type: str,
    status: str = SchoolMembership.Status.ACTIVE,
) -> SchoolMembership:
    """Create a membership of an explicit person type, for the non-staff-plane cases."""
    bind(school_id)
    try:
        membership: SchoolMembership = SchoolMembership.objects.create(
            user=user, school_id=school_id, person_type=person_type, status=status
        )
        return membership
    finally:
        bind(None)


def staff_account(school_id: UUID) -> tuple[User, SchoolMembership]:
    """A user holding an active staff membership in ``school_id``, the PRM-068 precondition."""
    user = make_user()
    return user, member(user, school_id)


def seed_staff_profile(
    school_id: UUID,
    *,
    actor: Principal,
    department_id: UUID | None = None,
    first_name: str = "Ada",
    last_name: str = "Okafor",
) -> StaffProfile:
    """An employment record created through the service, so the membership guard really runs."""
    user, _ = staff_account(school_id)
    with tenant_scope(school_id):
        return services.create_staff_profile(
            actor,
            user_id=user.id,
            first_name=first_name,
            last_name=last_name,
            now=NOW,
            department_id=department_id,
        )


class MemoryDocumentStore:
    """An in-memory ``PersonDocumentStorage`` for the unit suites.

    It records the keys it was asked to write so a test can assert the key is server-generated and
    tenant-prefixed, and it mints a clearly-fake reference rather than a real signed URL. No test
    asserts a provider behaviour; the provider boundary is not what these suites are proving.
    """

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.keys: list[str] = []
        self.removed: list[str] = []

    def put(self, key: str, data: bytes, content_type: str) -> int:
        self.objects[key] = data
        self.keys.append(key)
        return len(data)

    def sign_download(self, key: str, content_type: str, ttl_seconds: int) -> str:
        return f"memory://{key}?ttl={ttl_seconds}"

    def remove(self, key: str) -> None:
        self.objects.pop(key, None)
        self.removed.append(key)
