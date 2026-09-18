# Seed the accepted platform permission registry and the system Platform Owner role.
#
# ADR-0016 separates the control plane's principal type and permission namespace from the tenant plane.
# `platform_core/authorization/permissions.py` declares the platform codenames, but platform authority
# resolves through rows (`platform_permission`, `platform_role`, `platform_role_permission`, read by
# `platform_core/authorization/policies.py` `load_platform_permissions`), so the runtime has to carry
# them in the database as well as in code. Until this migration, `platform_role` and
# `platform_permission` were empty and no platform principal could hold any authority at all.
#
# The bundle is exactly the accepted runtime registry, mirrored here as literals. The migration is a
# record of what was done, so it does not import `PLATFORM_PERMISSIONS`; a test
# (`tests/authorization/test_platform_owner_seed.py`) fails loudly if the seed and the registry drift.
#
# `PERMISSION-MATRIX.md` section 14 lists further codenames (`platform.suspend_tenant`,
# `platform.manage_plans`, `platform.manage_platform_users`, and others) whose modules do not exist.
# They are deliberately not seeded: section 15 of that document makes the registry the source of truth,
# and registering an unenforced codename would be a dead permission and false assurance (ADR-0026
# section 6, `../architecture/13-CONTRADICTIONS-AND-ASSUMPTIONS.md` AS-17).

from __future__ import annotations

from typing import Any, ClassVar

from django.db import migrations  # type: ignore[import-untyped]

_ROLE_ID = "c1a7f0e2-0000-4000-8000-000000000001"

_SEED_SQL = """
    INSERT INTO platform_permission (codename, domain, is_sensitive)
    VALUES
        ('platform.view_tenant_directory', 'platform', false),
        ('platform.request_tenant_access_grant', 'platform', true),
        ('platform.approve_tenant_access_grant', 'platform', true),
        ('platform.view_subscription_billing', 'platform', true),
        ('platform.record_subscription_payment', 'platform', true),
        ('platform.verify_subscription_payment', 'platform', true),
        ('platform.reverse_subscription_payment', 'platform', true),
        ('platform.provision_tenant', 'platform', true);

    INSERT INTO platform_role (id, name, is_template)
    VALUES ('c1a7f0e2-0000-4000-8000-000000000001', 'Platform owner', true);

    INSERT INTO platform_role_permission (id, platform_role_id, platform_permission_id)
    SELECT gen_random_uuid(), 'c1a7f0e2-0000-4000-8000-000000000001', codename
    FROM platform_permission
    WHERE domain = 'platform';
"""

_UNSEED_SQL = """
    DELETE FROM platform_role_permission
    WHERE platform_role_id = 'c1a7f0e2-0000-4000-8000-000000000001';
    DELETE FROM platform_role WHERE id = 'c1a7f0e2-0000-4000-8000-000000000001';
    DELETE FROM platform_permission WHERE codename IN (
        'platform.view_tenant_directory',
        'platform.request_tenant_access_grant',
        'platform.approve_tenant_access_grant',
        'platform.view_subscription_billing',
        'platform.record_subscription_payment',
        'platform.verify_subscription_payment',
        'platform.reverse_subscription_payment',
        'platform.provision_tenant'
    );
"""


class Migration(migrations.Migration):  # type: ignore[misc]
    dependencies: ClassVar[list[tuple[str, str]]] = [
        ("authorization", "0001_initial"),
    ]

    operations: ClassVar[list[Any]] = [
        migrations.RunSQL(sql=_SEED_SQL, reverse_sql=_UNSEED_SQL),
    ]
