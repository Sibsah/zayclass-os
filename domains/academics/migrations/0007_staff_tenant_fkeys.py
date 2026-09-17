# Same-school staff for a teacher assignment (ADR-0003, R2).
#
# `academics` holds foreign keys into `enrollment.staff_profile` but must not import the model (R2), so
# `assign_teacher` and `assign_class_teacher` set the staff id directly. A plain `staff_id` foreign key
# would let a tenant admin name another school's staff row: PostgreSQL referential-integrity checks
# bypass row-level security, so the RLS policy on `staff_profile` does not close this. The composite
# foreign key `(school_id, staff_id) -> staff_profile(school_id, id)` does, and the tenant-leading
# unique constraint it references is added by `enrollment.0007`.
#
# The SQL is a literal record of what was done, mirroring the row-level-security and staff-membership
# migrations.

from __future__ import annotations

from typing import Any, ClassVar

from django.db import migrations  # type: ignore[import-untyped]

_FORWARDS = """
    ALTER TABLE teacher_assignment
        ADD CONSTRAINT teacher_assignment_staff_tenant_fkey
        FOREIGN KEY (school_id, staff_id)
        REFERENCES staff_profile (school_id, id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT;

    ALTER TABLE class_teacher_assignment
        ADD CONSTRAINT class_teacher_assignment_staff_tenant_fkey
        FOREIGN KEY (school_id, staff_id)
        REFERENCES staff_profile (school_id, id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT;
"""

_BACKWARDS = """
    ALTER TABLE teacher_assignment
        DROP CONSTRAINT IF EXISTS teacher_assignment_staff_tenant_fkey;
    ALTER TABLE class_teacher_assignment
        DROP CONSTRAINT IF EXISTS class_teacher_assignment_staff_tenant_fkey;
"""


class Migration(migrations.Migration):  # type: ignore[misc]
    dependencies: ClassVar[list[tuple[str, str]]] = [
        ("academics", "0006_term_no_overlap"),
        ("enrollment", "0007_staff_profile_school_id_unique"),
    ]

    operations: ClassVar[list[Any]] = [
        migrations.RunSQL(sql=_FORWARDS, reverse_sql=_BACKWARDS),
    ]
