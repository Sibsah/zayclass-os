"""The system owner role template (ADR-0013, ADR-0023 section 4).

ADR-0023 establishes the owner through the ordinary tenant path: an active ``SchoolMembership`` and a
``RoleAssignment`` whose authority is the set of registered permission codenames it carries. The owner
role is therefore a bundle of codenames with a presentation name, seeded once as a system template
(``role.school_id IS NULL``, ``is_template = true``) by migration ``0003_seed_owner_role_template``.

Nothing reads ``OWNER_ROLE_NAME`` to make an authorization decision. The name exists so the template is
human-readable and so a school may rename its own copy later without changing what anyone can do: the
authority is ``OWNER_PERMISSION_CODENAMES`` resolved through the policy layer, never the string.

This slice seeds exactly the organization codenames it implements. It deliberately does not seed
restricted health/safeguarding or any other high-risk permission onto the owner template: those
codenames do not exist yet, and inventing them here would grant authority the product has not agreed.
"""

from __future__ import annotations

from uuid import UUID

from domains.organization.permissions import ORGANIZATION_PERMISSIONS

# Fixed so the migration, the acceptance service and the tests all name the same row. The migration
# writes the literal rather than importing this value, because a migration is a record of what was done
# and must not change if this module is edited; the owner-template test fails loudly if the two drift.
OWNER_ROLE_TEMPLATE_ID = UUID("b0b1a5e2-0000-4000-8000-000000000001")

OWNER_ROLE_NAME = "School owner"

OWNER_PERMISSION_CODENAMES: tuple[str, ...] = tuple(
    spec.codename for spec in ORGANIZATION_PERMISSIONS
)
