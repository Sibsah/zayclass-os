# The non-destructive end of a guardian relationship (ADR-0017).
#
# `GUARDIAN_RELATIONSHIP` is the sole basis of a parent's access to a child (PRM-019, SEC-002), so when a
# relationship ends the record must remain and the link must stop granting access. `is_active` is that
# lifecycle flag. It is an addition beyond the columns `ERD.md` section 3 lists and is recorded as such:
# the ERD names the relationship and its four flags, and ADR-0017's prohibition on destruction needs a
# non-destructive way to end a link that has granted access.
#
# The two uniqueness constraints are recreated partial on live rows, so ending a relationship frees the
# `(student, guardian, relationship)` triple and the primary-contact slot without deleting anything.

from __future__ import annotations

from typing import Any, ClassVar

from django.db import migrations, models  # type: ignore[import-untyped]


class Migration(migrations.Migration):  # type: ignore[misc]
    dependencies: ClassVar[list[tuple[str, str]]] = [
        ("enrollment", "0005_staff_profile_membership_fkey"),
    ]

    operations: ClassVar[list[Any]] = [
        migrations.RemoveConstraint(
            model_name="guardianrelationship",
            name="guardian_relationship_uniq",
        ),
        migrations.RemoveConstraint(
            model_name="guardianrelationship",
            name="guardian_relationship_one_primary_per_student",
        ),
        migrations.AddField(
            model_name="guardianrelationship",
            name="is_active",
            field=models.BooleanField(default=True),
        ),
        migrations.AddConstraint(
            model_name="guardianrelationship",
            constraint=models.UniqueConstraint(
                condition=models.Q(("is_active", True)),
                fields=("school", "student", "guardian", "relationship"),
                name="guardian_relationship_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="guardianrelationship",
            constraint=models.UniqueConstraint(
                condition=models.Q(("is_active", True), ("is_primary_contact", True)),
                fields=("school", "student"),
                name="guardian_relationship_one_primary_per_student",
            ),
        ),
    ]
