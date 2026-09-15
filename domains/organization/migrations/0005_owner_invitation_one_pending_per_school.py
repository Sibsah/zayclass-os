# At most one pending initial-owner invitation per school (ADR-0023 section 1).
#
# ADR-0023 permits provisioning to create "at most a pending intended-owner invitation" for a school.
# The invitation service supersedes the previous pending row before issuing a replacement, and locks the
# pending rows it finds - but a lock cannot serialize two operations that find no pending row to lock,
# so two concurrent reissues could each insert one and leave two pending invitations for one school.
# This partial unique index makes the invariant a property of the database: a second PENDING row for the
# same school is refused whatever the application layer does.
#
# The condition is `status = 'pending'`, so accepted, revoked and superseded rows are excluded from the
# index. Invitation history is preserved, and a settled invitation never blocks a later one.
#
# The index is global and not row-level-secured: uniqueness is a storage-level property of the table,
# which is exactly what is needed. `owner_invitation` is FORCE row-level-secured by migration 0002, and
# the constraint is created by the migration role that owns the table.

from __future__ import annotations

from typing import Any, ClassVar

from django.db import migrations, models  # type: ignore[import-untyped]


class Migration(migrations.Migration):  # type: ignore[misc]
    dependencies: ClassVar[list[tuple[str, str]]] = [
        ("organization", "0004_grant_application_role_privileges"),
    ]

    operations: ClassVar[list[Any]] = [
        migrations.AddConstraint(
            model_name="ownerinvitation",
            constraint=models.UniqueConstraint(
                fields=("school",),
                condition=models.Q(status="pending"),
                name="owner_invitation_one_pending_per_school",
            ),
        ),
    ]
