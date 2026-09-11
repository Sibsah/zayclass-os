from __future__ import annotations

from uuid import UUID

from platform_core.common.errors import ForbiddenError
from platform_core.tenancy.context import require_tenant, storage_key


def tenant_object_key(domain: str, object_id: UUID, filename: str) -> str:
    school_id = require_tenant().school_id
    if school_id is None:
        raise ForbiddenError("Not permitted")
    return storage_key(school_id, domain, object_id, filename)


def assert_key_belongs_to_bound_tenant(key: str) -> None:
    school_id = require_tenant().school_id
    if school_id is None or not key.startswith(f"{school_id}/"):
        raise ForbiddenError("Not permitted")
