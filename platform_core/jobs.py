from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar
from uuid import UUID

from platform_core.common.errors import UnboundTenantError
from platform_core.tenancy.context import TenantContext, bound_tenant
from platform_core.tenancy.rls import apply_rls, clear_rls

T = TypeVar("T")


def run_tenant_task(school_id: UUID | None, fn: Callable[[], T]) -> T:
    if school_id is None:
        raise UnboundTenantError("a task without tenant context cannot run")
    with bound_tenant(TenantContext(school_id=school_id, is_platform=False)):
        apply_rls(school_id)
        try:
            return fn()
        finally:
            clear_rls()
