# Grant the runtime application role its DML privileges on the academics tables.
#
# `docs/deployment/PRODUCTION-READINESS.md` `G-01.13` requires application-role privileges on every
# migrated table to be "deterministic and reproducible": a from-scratch provision must reach the intended
# privilege set with no manual step. The migration role owns these tables and is the only role that may
# grant on them, so the grant is recorded here, next to the tables it concerns.
#
# The role name is read from `settings.DATABASE_ROLES["app"]`, not written as a literal: the application
# role is deployment configuration, and a migration that froze one environment's role name would be
# correct only there. This mirrors `domains/organization/migrations/0004_grant_application_role_privileges.py`.

from __future__ import annotations

from typing import Any, ClassVar

from django.conf import settings  # type: ignore[import-untyped]
from django.db import migrations  # type: ignore[import-untyped]
from psycopg import sql

_TABLES = (
    "department",
    "academic_session",
    "term",
    "school_class",
    "class_arm",
    "class_progression",
    "subject",
    "subject_class_assignment",
    "teacher_assignment",
    "class_teacher_assignment",
)
_PRIVILEGES = "SELECT, INSERT, UPDATE, DELETE"


def _statement(verb: str, table: str, role: str) -> Any:
    separator = " FROM " if verb == "REVOKE" else " TO "
    return (
        sql.SQL(verb + " ")
        + sql.SQL(_PRIVILEGES)
        + sql.SQL(" ON ")
        + sql.Identifier(table)
        + sql.SQL(separator)
        + sql.Identifier(role)
    )


def _grant(apps: Any, schema_editor: Any) -> None:
    role = str(settings.DATABASE_ROLES["app"])
    for table in _TABLES:
        with schema_editor.connection.cursor() as cursor:
            cursor.execute(_statement("GRANT", table, role))


def _revoke(apps: Any, schema_editor: Any) -> None:
    role = str(settings.DATABASE_ROLES["app"])
    for table in _TABLES:
        with schema_editor.connection.cursor() as cursor:
            cursor.execute(_statement("REVOKE", table, role))


class Migration(migrations.Migration):  # type: ignore[misc]
    dependencies: ClassVar[list[tuple[str, str]]] = [
        ("academics", "0004_seed_academics_permissions"),
    ]

    operations: ClassVar[list[Any]] = [
        migrations.RunPython(_grant, reverse_code=_revoke),
    ]
