# The unique target a cross-domain composite foreign key needs (ADR-0003).
#
# `TeacherAssignment.staff` and `ClassTeacherAssignment.staff` are foreign keys into `enrollment`'s
# `staff_profile`. `academics` sets the staff id directly rather than importing the model (R2), so
# same-school correctness cannot rely on the service: `teacher_assignment_staff_tenant_fkey` references
# `staff_profile(school_id, id)`, and this unique constraint is what makes that pair referencable.
#
# The `(school, id)` index replaces `staff_profile_school_id_idx`, which the constraint now provides.

from __future__ import annotations

from typing import Any, ClassVar

from django.db import migrations, models  # type: ignore[import-untyped]


class Migration(migrations.Migration):  # type: ignore[misc]
    dependencies: ClassVar[list[tuple[str, str]]] = [
        ("enrollment", "0006_guardian_relationship_lifecycle"),
    ]

    operations: ClassVar[list[Any]] = [
        migrations.RemoveIndex(
            model_name="staffprofile",
            name="staff_profile_school_id_idx",
        ),
        migrations.AddConstraint(
            model_name="staffprofile",
            constraint=models.UniqueConstraint(
                fields=("school", "id"), name="staff_profile_school_id_uniq"
            ),
        ),
    ]
