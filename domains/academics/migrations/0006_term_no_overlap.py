# Terms inside one session must not overlap (ERD.md section 15).
#
# Django `Meta` cannot express a range exclusion, so the constraint is raw SQL. It is a real database
# constraint rather than a service-layer check because two concurrent term creations would otherwise both
# pass an application-level "no overlap" query and then commit an overlap; the GiST exclusion index is
# what serialises them.
#
# `btree_gist` supplies the `=` operator classes the exclusion needs alongside the range `&&` operator.
# It is created with `IF NOT EXISTS` because another migration or an existing database may already have
# it, and it is not dropped on reverse: an extension installed here may be depended on elsewhere, and
# removing it is a database-level act, not a migration rollback step.
#
# The exclusion is partial on `is_archived = false`. A school that archives a term keeps it as history
# (ADR-0017), and an archived term must not reserve its date range and block a corrected replacement.
#
# This mirrors the raw-SQL style of the row-level-security migrations: a migration records what was done,
# and the SQL is written out rather than assembled from live model state.

from __future__ import annotations

from typing import Any, ClassVar

from django.db import migrations  # type: ignore[import-untyped]

_FORWARDS = """
    CREATE EXTENSION IF NOT EXISTS btree_gist;

    ALTER TABLE term
        ADD CONSTRAINT term_no_overlap
        EXCLUDE USING gist (
            school_id WITH =,
            session_id WITH =,
            daterange(starts_on, ends_on, '[]') WITH &&
        )
        WHERE (is_archived = false);
"""

_BACKWARDS = """
    ALTER TABLE term DROP CONSTRAINT IF EXISTS term_no_overlap;
"""


class Migration(migrations.Migration):  # type: ignore[misc]
    # The extension creation cannot run inside the surrounding transaction on every PostgreSQL
    # configuration, so the migration is non-atomic and the constraint is added in the same statement
    # batch as the `CREATE EXTENSION`.
    atomic = False

    dependencies: ClassVar[list[tuple[str, str]]] = [
        ("academics", "0005_grant_application_role_privileges"),
    ]

    operations: ClassVar[list[Any]] = [
        migrations.RunSQL(sql=_FORWARDS, reverse_sql=_BACKWARDS),
    ]
