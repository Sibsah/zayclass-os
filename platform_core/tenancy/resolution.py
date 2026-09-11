from __future__ import annotations

from typing import cast
from uuid import UUID

from platform_core.common.errors import NotFoundError, UnauthorizedError
from platform_core.tenancy.context import TenantContext
from platform_core.tenancy.models import School


def resolve_school_from_host(host: str) -> School | None:
    hostname = host.split(":")[0].strip().lower()
    if not hostname:
        return None
    slug = hostname.split(".")[0]
    by_domain = cast("School | None", School.objects.filter(custom_domain__iexact=hostname).first())
    if by_domain is not None:
        return by_domain
    return cast("School | None", School.objects.filter(slug=slug).first())


def resolve_tenant(
    *,
    host: str,
    active_school_id: UUID | None,
    membership_school_ids: set[UUID],
    is_platform: bool,
) -> TenantContext:
    if is_platform:
        return TenantContext(school_id=None, is_platform=True)
    host_school = resolve_school_from_host(host)
    candidate = host_school.id if host_school is not None else active_school_id
    if candidate is None:
        raise UnauthorizedError("tenant could not be resolved")
    if candidate not in membership_school_ids:
        raise NotFoundError("not found")
    if (
        host_school is not None
        and active_school_id is not None
        and host_school.id != active_school_id
    ):
        if (
            active_school_id not in membership_school_ids
            or host_school.id not in membership_school_ids
        ):
            raise NotFoundError("not found")
        if host_school.id != active_school_id:
            raise NotFoundError("not found")
    return TenantContext(school_id=candidate, is_platform=False)
