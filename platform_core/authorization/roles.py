"""The system Platform Owner role (ADR-0013, ADR-0016, ADR-0026).

The control plane has no grants and no scopes: a platform principal's authority is the union of the
permissions of every role assigned to it (``platform_core/authorization/policies.py``
``load_platform_permissions``). The Platform Owner role is therefore a bundle of registered platform
codenames with a presentation name, seeded once as a system template (``platform_role.is_template``)
by migration ``0002_seed_platform_owner``.

Nothing reads ``PLATFORM_OWNER_ROLE_NAME`` to make an authorization decision. The name exists so the
template is human-readable and a later rename is a presentation change: the authority is
``PLATFORM_OWNER_PERMISSION_CODENAMES`` resolved through the policy layer, never the string.

The bundle is exactly the accepted runtime registry (``PLATFORM_PERMISSIONS``). It deliberately does not
carry the further codenames ``PERMISSION-MATRIX.md`` section 14 lists but no module enforces yet:
registering a dead permission would grant authority the runtime does not define and would be caught by
the unused-permission test in that document's section 15 (ADR-0026 section 6).
"""

from __future__ import annotations

from uuid import UUID

from platform_core.authorization.permissions import PLATFORM_PERMISSIONS

# Fixed so the migration, the bootstrap service and the tests all name the same row. The migration writes
# the literal rather than importing this value, because a migration is a record of what was done and must
# not change if this module is edited; the drift test fails loudly if the two diverge.
PLATFORM_OWNER_ROLE_ID = UUID("c1a7f0e2-0000-4000-8000-000000000001")

PLATFORM_OWNER_ROLE_NAME = "Platform owner"

PLATFORM_OWNER_PERMISSION_CODENAMES: tuple[str, ...] = tuple(
    spec.codename for spec in PLATFORM_PERMISSIONS
)
