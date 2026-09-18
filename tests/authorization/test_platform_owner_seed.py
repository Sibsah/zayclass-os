"""The seeded platform permission registry and Platform Owner role match the runtime registry.

ADR-0016 keeps the platform registry in `platform_core/authorization/permissions.py`. Platform
authority, however, resolves through `platform_permission` / `platform_role` / `platform_role_permission`
rows (`platform_core/authorization/policies.py` `load_platform_permissions`), so if the seed and the
registry drift, a principal holds a different bundle than the code says. These checks make the two
copies impossible to drift silently.

Register rows: SEC-068; ADR-0016 section 2, ADR-0026 section 6.
"""

from __future__ import annotations

from platform_core.authorization.models import (
    PlatformPermission,
    PlatformRole,
    PlatformRolePermission,
)
from platform_core.authorization.permissions import all_platform_codenames
from platform_core.authorization.roles import (
    PLATFORM_OWNER_PERMISSION_CODENAMES,
    PLATFORM_OWNER_ROLE_ID,
    PLATFORM_OWNER_ROLE_NAME,
)


def test_seeded_platform_permissions_are_exactly_the_registry(django_tx: None) -> None:
    """The database carries the accepted codenames and no unenforced ones (matrix section 15)."""
    seeded = set(PlatformPermission.objects.values_list("codename", flat=True))
    assert seeded == set(all_platform_codenames())


def test_platform_owner_role_is_the_seeded_system_template(django_tx: None) -> None:
    role = PlatformRole.objects.get(id=PLATFORM_OWNER_ROLE_ID)
    assert role.is_template is True
    assert role.name == PLATFORM_OWNER_ROLE_NAME


def test_platform_owner_role_holds_every_accepted_platform_permission(django_tx: None) -> None:
    """PO alone holds every accepted platform codename, as `PERMISSION-MATRIX.md` section 14 marks it."""
    held = set(
        PlatformRolePermission.objects.filter(platform_role_id=PLATFORM_OWNER_ROLE_ID).values_list(
            "platform_permission_id", flat=True
        )
    )
    assert held == set(PLATFORM_OWNER_PERMISSION_CODENAMES)
    assert len(held) == len(PLATFORM_OWNER_PERMISSION_CODENAMES)


def test_platform_permissions_stay_in_the_platform_namespace(django_tx: None) -> None:
    codenames = PlatformPermission.objects.values_list("codename", flat=True)
    assert all(codename.startswith("platform.") for codename in codenames)
