"""Schema obligations for the organization domain.

INT-108  - the unique constraints, tenant-leading indexes and RLS policies the ERD declares for the
           domain's tables exist in the database the migrations built.
INT-109  - the committed ERD (``docs/database/ERD.md`` section 1) still describes the schema the
           migrations produce; a column the document claims and the database does not have fails.
INT-111  - a domain declares only its own tables, and a foreign key is a reference rather than a
           write permission: every organization foreign key protects its target.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from django.apps import apps  # type: ignore[import-untyped]
from django.db import connection  # type: ignore[import-untyped]
from django.db.models import ForeignKey  # type: ignore[import-untyped]

ROOT = Path(__file__).resolve().parents[2]
ERD = ROOT / "docs" / "database" / "ERD.md"

ORGANIZATION_TABLES = frozenset(
    {
        "school_brand",
        "owner_invitation",
        "owner_bootstrap_session",
        "owner_email_verification",
    }
)


def _erd_entity_columns() -> dict[str, set[str]]:
    """Parse the mermaid entity blocks in ERD.md section 1 into entity -> column names."""
    entities: dict[str, set[str]] = {}
    current: str | None = None
    for raw in ERD.read_text(encoding="utf-8").splitlines():
        line = raw.rstrip()
        opening = re.match(r"^\s{4}([A-Z_]+)\s*\{\s*$", line)
        if opening:
            current = opening.group(1)
            entities[current] = set()
            continue
        if current is not None and line.strip() == "}":
            current = None
            continue
        if current is not None:
            parts = line.split()
            if len(parts) >= 2:
                entities[current].add(parts[1])
    return entities


def _db_columns(table: str) -> set[str]:
    with connection.cursor() as cursor:
        description = connection.introspection.get_table_description(cursor, table)
    return {column.name for column in description}


def _constraints(table: str) -> dict[str, dict[str, Any]]:
    with connection.cursor() as cursor:
        return connection.introspection.get_constraints(cursor, table)


def _rls_flags(table: str) -> tuple[bool, bool]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = %s",
            [table],
        )
        row = cursor.fetchone()
    assert row is not None
    return bool(row[0]), bool(row[1])


def _named_index_leading_on(table: str) -> set[str]:
    """Names of indexes whose first column is the tenant column."""
    names: set[str] = set()
    for name, spec in _constraints(table).items():
        columns = spec.get("columns") or []
        if columns and columns[0] == "school_id" and spec.get("index"):
            names.add(name)
    return names


@pytest.mark.parametrize("table", sorted(ORGANIZATION_TABLES))
def test_every_tenant_table_has_school_id_index_and_rls(table: str) -> None:
    """INT-108 (+TEN-001): the ERD's 'all tenant tables' row is true for the organization tables."""
    assert "school_id" in _db_columns(table)
    constraints = _constraints(table)
    school_id_spec = constraints.get("school_id")
    if school_id_spec is not None:
        assert not school_id_spec.get("null_ok", False)
    assert _named_index_leading_on(table), f"{table} has no index leading on school_id"
    enabled, forced = _rls_flags(table)
    assert enabled and forced, f"{table} does not force row-level security"


def test_declared_unique_constraints_exist() -> None:
    """INT-108: the uniqueness the model declares is present in the database."""
    constraints = _constraints("school_brand")
    assert any(
        spec.get("unique") and spec.get("columns") == ["school_id"] for spec in constraints.values()
    ), "school_brand has no unique constraint on school"
    invitation = _constraints("owner_invitation")
    assert any(
        spec.get("unique") and spec.get("columns") == ["token_hash"] for spec in invitation.values()
    ), "owner_invitation.token_hash is not unique in the database"


def test_organization_tables_match_the_committed_erd() -> None:
    """INT-109: every column ERD.md section 1 declares for the domain's tables exists in the schema."""
    declared = _erd_entity_columns()
    assert {"SCHOOL", "SCHOOL_BRAND"} <= set(declared)
    for entity, table in (("SCHOOL_BRAND", "school_brand"), ("SCHOOL", "school")):
        missing = declared[entity] - _db_columns(table)
        assert not missing, f"ERD declares {sorted(missing)} on {table} that the schema lacks"


def test_a_domain_declares_only_its_own_tables() -> None:
    """INT-111: the organization app maps exactly its own tables, never a kernel table."""
    config = apps.get_app_config("organization")
    tables = {model._meta.db_table for model in config.get_models()}
    assert tables == ORGANIZATION_TABLES


def test_a_foreign_key_is_not_a_write_permission() -> None:
    """INT-111: every organization foreign key PROTECTs its target, so a branding or invitation write
    can never cascade into the school it references."""
    config = apps.get_app_config("organization")
    for model in config.get_models():
        for field in model._meta.get_fields():
            if isinstance(field, ForeignKey):
                assert field.remote_field.on_delete is not None
                assert (
                    field.remote_field.on_delete.__name__ == "PROTECT"
                ), f"{model._meta.label}.{field.name} does not PROTECT its target"
