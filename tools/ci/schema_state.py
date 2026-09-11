"""The migration-built schema, read as Django's migration graph declares it.

`CI_GATES.md` stage 7 requires `ARC-017` and `ARC-018` to assert against the schema the migrations
build, "because a hand-written migration is where the regression would arrive". This module supplies
that schema without a live database: `MigrationLoader(connection=None)` builds the graph from the
committed migration modules and `project_state()` returns the model state they produce. The loader is
given no connection on purpose, so it never queries `django_migrations` and the pipeline stays
host-neutral - a schema check that needed a provisioned database would be the `no-database`
precondition wearing a green build.

The residual is stated rather than hidden: project state is the schema migrations declare through
model operations. A raw `RunSQL` migration that changed a column without a matching `AlterField` would
not appear here. `ARC-017` and `ARC-018` guard identity-plane and permission-namespace regressions,
which arrive as model operations, and the two `RunSQL` migrations in this repository (row-level
security) are covered by the real-PostgreSQL isolation suite instead. `docs/testing/CI_GATES.md`
section 9 records that division.
"""

from __future__ import annotations

import os
from typing import Any


def project_state() -> Any:
    """The `ProjectState` Django builds from the committed migrations.

    Django is configured lazily and with test-safe defaults, so the gate can call this from a bare
    `python3 -m tools.ci.pipeline` with no environment set. `test` settings are the right default: the
    production settings refuse to load outside production and the check reads no database either way.
    """
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.test")
    os.environ.setdefault("DJANGO_ENVIRONMENT", "test")
    os.environ.setdefault("DJANGO_SECRET_KEY", "change_me")
    os.environ.setdefault("DJANGO_ALLOWED_HOSTS", "localhost,testserver")

    import django  # type: ignore[import-untyped]

    django.setup()

    from django.db.migrations.loader import MigrationLoader  # type: ignore[import-untyped]

    loader = MigrationLoader(None, ignore_no_migrations=True)
    return loader.project_state()


def plane_separation_findings(state: Any) -> list[str]:
    """Reasons the tenant and platform identity planes are not separate.

    ADR-0016 section 1 chose separate principal entities over a discriminator column so the wrong
    path is not expressible. Three properties state that, and each is a regression a migration could
    introduce: a tenant user model that carries a platform marker, a platform principal that shares
    the tenant user's table, or the two systems collapsing into one model.
    """
    findings: list[str] = []
    user = state.models.get(("identity", "user"))
    platform = state.models.get(("identity", "platformprincipal"))
    if user is None:
        findings.append("no tenant user model exists in the migration-built schema")
    if platform is None:
        findings.append(
            "no separate platform principal model exists; ADR-0016 section 1 requires a distinct "
            "entity rather than a discriminator on the tenant user"
        )
    if user is not None and platform is not None:
        user_table = user.options.get("db_table")
        platform_table = platform.options.get("db_table")
        if user_table == platform_table:
            findings.append(
                f"tenant user and platform principal share table {user_table!r}; the two planes are "
                "one entity under two names"
            )
    if user is not None:
        markers = sorted(name for name in user.fields if "platform" in name.lower())
        for marker in markers:
            findings.append(
                f"tenant user carries platform marker field {marker!r}; platform authority is granted "
                "by principal type, never by an attribute that can be set on a tenant user"
            )
    return findings


def namespace_findings(state: Any) -> list[str]:
    """Reasons the tenant and platform permission namespaces are not disjoint at the schema.

    ADR-0016 section 2 keeps the two registries in separate tables and a database check constraint
    refuses a tenant permission whose codename enters the platform namespace. The constraint is the
    load-bearing half: it holds when a data migration or a manual fix is the thing inserting, which is
    when application-level validation is not in the loop.
    """
    findings: list[str] = []
    tenant = state.models.get(("authorization", "permission"))
    platform = state.models.get(("authorization", "platformpermission"))
    if tenant is None:
        findings.append("no tenant permission model exists in the migration-built schema")
    if platform is None:
        findings.append(
            "no separate platform permission model exists; ADR-0016 section 2 requires disjoint "
            "namespaces rather than a prefix convention"
        )
    if tenant is not None and not any(
        _excludes_platform_prefix(constraint)
        for constraint in tenant.options.get("constraints", [])
    ):
        findings.append(
            "the tenant permission table has no check constraint excluding the platform namespace; "
            "without a database constraint a data migration or manual fix can cross the boundary"
        )
    return findings


def _excludes_platform_prefix(constraint: Any) -> bool:
    """True when a constraint refuses a codename that begins with the platform prefix."""
    condition = getattr(constraint, "condition", None)
    if condition is None:
        return False
    return any(
        lookup.endswith("startswith") and value == "platform."
        for lookup, value in _lookups(condition)
    )


def _lookups(node: Any) -> list[tuple[str, Any]]:
    """Every `(lookup, value)` leaf under a `Q` tree, however deeply nested."""
    children = getattr(node, "children", None)
    if children is None:
        if isinstance(node, tuple) and len(node) == 2 and isinstance(node[0], str):
            return [node]
        return []
    found: list[tuple[str, Any]] = []
    for child in children:
        found.extend(_lookups(child))
    return found
