# Grant the runtime application role its DML privileges on the owner-bootstrap context tables.
#
# Same `G-01.13` obligation as `0004_grant_application_role_privileges`: a from-scratch provision must
# reach the intended privilege set with no manual step. The role name is read from
# `settings.DATABASE_ROLES["app"]`, never written as a literal, because the application role is
# deployment configuration.

from __future__ import annotations

from typing import Any, ClassVar

from django.conf import settings  # type: ignore[import-untyped]
from django.db import migrations  # type: ignore[import-untyped]
from psycopg import sql

_TABLES = ("owner_bootstrap_session", "owner_email_verification")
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
        ("organization", "0007_owner_bootstrap_row_level_security"),
    ]

    operations: ClassVar[list[Any]] = [
        migrations.RunPython(_grant, reverse_code=_revoke),
    ]
