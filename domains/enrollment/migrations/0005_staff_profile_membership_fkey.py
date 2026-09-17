# A staff profile's user must be a staff member of the same school (ADR-0016, PRM-068).
#
# `STAFF_PROFILE.user_id` must resolve to an `identity.User` holding a staff `SchoolMembership` in the
# same `school_id`. The service layer checks that before insert, but PRM-068 requires the database to hold
# the invariant too, because a service check is a single code path and a later writer - a data migration,
# a script, a future module - would bypass it.
#
# The composite foreign key `(user_id, school_id, person_type)` -> `school_membership` carries the whole
# requirement in one constraint:
#
#   * `school_membership` carries a unique constraint on that exact triple, so the target is a real row;
#   * including `school_id` means a membership in another school cannot satisfy it;
#   * including `person_type`, pinned to `staff` by `staff_profile_person_type_staff`, means a guardian or
#     student membership cannot satisfy it.
#
# It also makes PRM-068's identity-plane clause structural: `PLATFORM_PRINCIPAL` has no row in
# `school_membership`, so a platform principal's id can never satisfy this key. That is asserted by
# `tests/authorization/test_enrollment_authority.py` (the PRM-068 cases), which introspects the built
# schema.
#
# The SQL is a literal record of what was done, mirroring the row-level-security migrations.

from __future__ import annotations

from typing import Any, ClassVar

from django.db import migrations  # type: ignore[import-untyped]

_FORWARDS = """
    ALTER TABLE staff_profile
        ADD CONSTRAINT staff_profile_membership_fkey
        FOREIGN KEY (user_id, school_id, person_type)
        REFERENCES school_membership (user_id, school_id, person_type)
        ON UPDATE CASCADE
        ON DELETE RESTRICT;
"""

_BACKWARDS = """
    ALTER TABLE staff_profile DROP CONSTRAINT IF EXISTS staff_profile_membership_fkey;
"""


class Migration(migrations.Migration):  # type: ignore[misc]
    dependencies: ClassVar[list[tuple[str, str]]] = [
        ("enrollment", "0004_grant_application_role_privileges"),
        ("identity", "0003_totp_replay_counter"),
    ]

    operations: ClassVar[list[Any]] = [
        migrations.RunSQL(sql=_FORWARDS, reverse_sql=_BACKWARDS),
    ]
