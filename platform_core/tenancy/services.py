from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import cast
from uuid import UUID

from platform_core.common.errors import (
    NotFoundError,
    TenantMismatchError,
    UnboundTenantError,
)
from platform_core.tenancy.context import TenantContext, bound_tenant, require_tenant
from platform_core.tenancy.models import Campus, Organization, School, TenantProbe
from platform_core.tenancy.resolution import resolve_school_from_host
from platform_core.tenancy.rls import apply_rls, clear_rls


@dataclass(frozen=True, slots=True)
class SchoolIdentity:
    """The display identity of a host-resolved school, safe to render into a public shell.

    A presentation layer may not import ``tenancy.models`` (ARC-001 R5), so this DTO is how a shell
    obtains a school's name without touching the model or any tenant-scoped row. It carries the public
    identity only: no membership, no counts, no data.
    """

    id: UUID
    name: str
    slug: str


def school_identity_for_host(host: str) -> SchoolIdentity | None:
    school = resolve_school_from_host(host)
    if school is None:
        return None
    return SchoolIdentity(id=school.id, name=school.name, slug=school.slug)


def get_school(school_id: UUID) -> School:
    school = cast("School | None", School.objects.filter(pk=school_id).first())
    if school is None:
        raise NotFoundError("not found")
    return school


def list_campuses() -> list[Campus]:
    require_tenant()
    return list(Campus.objects.all())


def create_probe(*, label: str, school_id: UUID | None = None) -> TenantProbe:
    context = require_tenant()
    if school_id is not None and school_id != context.school_id:
        raise TenantMismatchError("not found")
    return cast(TenantProbe, TenantProbe.objects.create(school_id=context.school_id, label=label))


def get_probe(probe_id: UUID) -> TenantProbe:
    require_tenant()
    probe = cast("TenantProbe | None", TenantProbe.objects.filter(pk=probe_id).first())
    if probe is None:
        raise NotFoundError("not found")
    return probe


@contextmanager
def bind_and_scope(context: TenantContext) -> Iterator[TenantContext]:
    """Bind a tenant for the duration of the block and clean up on every exit path.

    The context manager is entered rather than merely called, so the context variable is
    restored on success and on exception, and an RLS binding from tenant A cannot leak into a
    later tenant B scope. A task that is handed no tenant fails rather than running unscoped.
    """
    school_id = context.school_id
    if school_id is None or context.is_platform:
        raise UnboundTenantError("bind_and_scope requires a bound tenant")
    with bound_tenant(context):
        apply_rls(school_id)
        try:
            yield context
        finally:
            clear_rls()


def organization_does_not_grant_access(
    organization: Organization,
    school: School,
    *,
    member_school_ids: frozenset[UUID],
) -> bool:
    """Return True when org linkage grants nothing beyond an explicit ``SchoolMembership``.

    Access to tenant data is granted by membership alone (ADR-0004, PD-033). ``organization`` is
    accepted so a caller can assert that belonging to the school's organization, or to a
    different one, changes nothing: the answer depends only on whether an active membership
    exists. This returns whether access to ``school`` is absent for the given memberships.
    """
    del organization
    return school.id not in member_school_ids
