# Persist the one-time "initial control-plane authority established" marker (ADR-0026 section 2).
#
# The marker is a singleton: its fixed string primary key makes the database, not application logic,
# the thing that permits at most one row. The bootstrap service (``platform_core/identity/
# platform_bootstrap.py``) writes it in the same transaction that creates the initial principal, so a
# failed or concurrent ceremony rolls back to no marker and no partial authority. Deleting the initial
# principal must not re-enable the ceremony, so the foreign key is ``SET NULL`` rather than ``CASCADE``
# or ``PROTECT``: the consumed fact survives the principal.

from __future__ import annotations

from typing import Any, ClassVar

from django.db import migrations, models  # type: ignore[import-untyped]


class Migration(migrations.Migration):  # type: ignore[misc]
    dependencies: ClassVar[list[tuple[str, str]]] = [
        ("identity", "0003_totp_replay_counter"),
    ]

    operations: ClassVar[list[Any]] = [
        migrations.CreateModel(
            name="PlatformBootstrapState",
            fields=[
                ("key", models.CharField(max_length=64, primary_key=True, serialize=False)),
                ("established_at", models.DateTimeField()),
                (
                    "platform_principal",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=models.SET_NULL,
                        related_name="+",
                        to="identity.platformprincipal",
                    ),
                ),
            ],
            options={
                "db_table": "platform_bootstrap_state",
            },
        ),
    ]
