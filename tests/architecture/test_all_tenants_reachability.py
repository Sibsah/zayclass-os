"""TEN-026: the unscoped tenancy manager is reachable only from the control plane.

`platform_core/tenancy/models.py` gives every tenant-owned model two managers: ``objects``, which
refuses to return a row without a bound tenant, and ``all_tenants``, which returns every school's
rows. The second is the escape hatch the control plane needs - provisioning, support tooling and
management commands legitimately cross tenants - and it is exactly the handle that, used from an
ordinary request path, turns the row-level-security boundary into a suggestion.

This is an architecture test, not a behavioural one: the obligation is about *where the name may
appear*, and the enforcement is a source scan rather than a permission check. A tenant request that
can call ``all_tenants`` has already lost the tenancy boundary, and no policy layer downstream can
get it back. So the guard reads the tree and refuses the reference anywhere outside
``control_plane/``, a Django management command, or the definition module itself.
"""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
MANAGER_NAME = "all_tenants"

# Directories that are never application source: virtualenvs, caches, build output, the pipeline's
# own tooling and the tests themselves (a test may legitimately arrange rows across tenants).
_EXCLUDED_PARTS = frozenset(
    {
        ".git",
        "__pycache__",
        ".venv",
        "venv",
        "node_modules",
        "migrations",
        "tests",
        "tools",
        "static",
    }
)

# The definition module must be able to name the manager it attaches.
_DEFINITION = "platform_core/tenancy/models.py"


def _is_allowed(relative: str) -> bool:
    """The documented reachability policy: control plane, management command, or the definition."""
    return (
        relative == _DEFINITION
        or relative.startswith("control_plane/")
        or "/management/commands/" in relative
    )


def _source_files() -> list[Path]:
    files: list[Path] = []
    for path in REPO_ROOT.rglob("*.py"):
        relative = path.relative_to(REPO_ROOT)
        if not _EXCLUDED_PARTS.isdisjoint(relative.parts):
            continue
        files.append(path)
    return files


def test_the_policy_admits_the_control_plane_and_management_commands() -> None:
    """TEN-026: the two sanctioned call sites are permitted by construction."""
    assert _is_allowed(_DEFINITION)
    assert _is_allowed("control_plane/subscriptions/services.py")
    assert _is_allowed("platform_core/tenancy/management/commands/backfill.py")


def test_the_policy_refuses_an_ordinary_application_path() -> None:
    """TEN-026: a request-path module is not a sanctioned caller of the unscoped manager."""
    assert not _is_allowed("api/v1/endpoints/tenancy.py")
    assert not _is_allowed("domains/organization/services.py")
    assert not _is_allowed("platform_core/tenancy/services.py")


def test_the_unscoped_manager_is_referenced_only_from_sanctioned_modules() -> None:
    """TEN-026: no source module outside the control plane reaches ``all_tenants``.

    A violation here is the failure the register is written to catch: a tenant-plane module that has
    bypassed both the scoped manager and row-level security by naming the unscoped one.
    """
    violations: list[str] = []
    for path in _source_files():
        source = path.read_text(encoding="utf-8")
        if MANAGER_NAME not in source:
            continue
        relative = path.relative_to(REPO_ROOT).as_posix()
        if not _is_allowed(relative):
            violations.append(relative)
    assert violations == [], f"{MANAGER_NAME} reached from {violations}"
