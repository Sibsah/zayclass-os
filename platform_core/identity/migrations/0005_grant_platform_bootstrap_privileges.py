# Grant the runtime application role its DML privileges on the bootstrap-state table.
#
# `docs/deployment/PRODUCTION-READINESS.md` `G-01.13` requires application-role privileges on every
# migrated table to be deterministic and reproducible. The platform-core tables were provisioned outside
# the repository, but a table created *after* that provisioning gets no grant automatically, and the
# operator bootstrap command connects as the application role. Recording the grant next to the table it
# concerns follows the precedent in `domains/organization/migrations/0004_grant_application_role_
# privileges.py`.
#
# The role name is read from `settings.DATABASE_ROLES["app"]`, not written as a literal: the application
# role is deployment configuration, and a migration that froze one environment's role name would be
# correct only there.

from __future__ import annotations

from typing import Any, ClassVar

from django.conf import settings  # type: ignore[import-untyped]
from django.db import migrations  # type: ignore[import-untyped]
from psycopg import sql

_TABLE = "platform_bootstrap_state"
_PRIVILEGES = "SELECT, INSERT, UPDATE, DELETE"


def _statement(verb: str, role: str) -> Any:
    separator = " FROM " if verb == "REVOKE" else " TO "
    return (
        sql.SQL(verb + " ")
        + sql.SQL(_PRIVILEGES)
        + sql.SQL(" ON ")
        + sql.Identifier(_TABLE)
        + sql.SQL(separator)
        + sql.Identifier(role)
    )


def _grant(apps: Any, schema_editor: Any) -> None:
    role = str(settings.DATABASE_ROLES["app"])
    with schema_editor.connection.cursor() as cursor:
        cursor.execute(_statement("GRANT", role))


def _revoke(apps: Any, schema_editor: Any) -> None:
    role = str(settings.DATABASE_ROLES["app"])
    with schema_editor.connection.cursor() as cursor:
        cursor.execute(_statement("REVOKE", role))


class Migration(migrations.Migration):  # type: ignore[misc]
    dependencies: ClassVar[list[tuple[str, str]]] = [
        ("identity", "0004_platform_bootstrap_state"),
    ]

    operations: ClassVar[list[Any]] = [
        migrations.RunPython(_grant, reverse_code=_revoke),
    ]
