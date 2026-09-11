"""Request/task tenant context. Safe under threads and asyncio."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar, Token
from dataclasses import dataclass
from typing import Final
from uuid import UUID

from platform_core.common.errors import UnboundTenantError

TENANT_COLUMN: Final = "school_id"
RLS_SESSION_SETTING: Final = "app.current_school_id"
FORBIDDEN_APP_ROLE_ATTRIBUTES: Final = frozenset({"SUPERUSER", "BYPASSRLS"})


@dataclass(frozen=True, slots=True)
class TenantContext:
    school_id: UUID | None
    is_platform: bool = False

    @property
    def is_bound(self) -> bool:
        return self.school_id is not None and not self.is_platform


_tenant_var: ContextVar[TenantContext | None] = ContextVar("tenant_context", default=None)


def current_tenant() -> TenantContext | None:
    return _tenant_var.get()


def bind_tenant(context: TenantContext) -> Token[TenantContext | None]:
    return _tenant_var.set(context)


def reset_tenant(token: Token[TenantContext | None]) -> None:
    _tenant_var.reset(token)


def clear_tenant() -> None:
    _tenant_var.set(None)


def require_tenant() -> TenantContext:
    context = current_tenant()
    if context is None or context.school_id is None or context.is_platform:
        raise UnboundTenantError("tenant context is not bound")
    return context


@contextmanager
def bound_tenant(context: TenantContext) -> Iterator[TenantContext]:
    token = bind_tenant(context)
    try:
        yield context
    finally:
        reset_tenant(token)


def rls_bind_sql(school_id: UUID) -> str:
    return f"SET LOCAL {RLS_SESSION_SETTING} = '{school_id}'"


def rls_clear_sql() -> str:
    return f"SET LOCAL {RLS_SESSION_SETTING} = ''"


def cache_key(suffix: str, *, school_id: UUID | None = None) -> str:
    tenant = school_id
    if tenant is None:
        tenant = require_tenant().school_id
    if tenant is None:
        raise UnboundTenantError("cache keys require a school id")
    return f"school:{tenant}:{suffix}"


def storage_key(school_id: UUID, domain: str, object_id: UUID, filename: str) -> str:
    safe = "".join(ch for ch in filename if ch.isalnum() or ch in "._-") or "object"
    return f"{school_id}/{domain}/{object_id}/{safe}"


def bind_websocket_tenant(school_id: UUID | None) -> TenantContext:
    if school_id is None:
        raise UnboundTenantError("websocket connections require an explicit tenant")
    context = TenantContext(school_id=school_id, is_platform=False)
    bind_tenant(context)
    return context
