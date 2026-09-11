"""Tenancy ports: school_id isolation key and RLS role names. No policies yet."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final
from uuid import UUID

TENANT_COLUMN: Final = "school_id"
RLS_SESSION_SETTING: Final = "app.current_school_id"
APP_ROLE: Final = "zayclass_app"
MIGRATE_ROLE: Final = "zayclass_migrate"
FORBIDDEN_APP_ROLE_ATTRIBUTES: Final = frozenset({"SUPERUSER", "BYPASSRLS"})


@dataclass(frozen=True, slots=True)
class TenantContext:
    school_id: UUID | None
    is_platform: bool = False


def rls_bind_sql(school_id: UUID) -> str:
    return f"SET LOCAL {RLS_SESSION_SETTING} = '{school_id}'"
