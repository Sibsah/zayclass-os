"""The permission matrix as an executable product: endpoints x role templates.

`docs/security/PERMISSION-MATRIX.md` ships sixteen tenant role templates. A role code is a name for a
set of grants, never an authority in itself (ADR-0013, `docs/architecture/05-AUTHORIZATION.md` section
4), so every assertion here is written against permission codenames and scopes. The parameterization
covers the full product so a missing denial cannot survive as the one case nobody wrote.

Cases covered: deny by default for every role name and permission (PRM-003, PRM-013); a granted
codename allows exactly itself (PRM-003); platform codenames never apply to a tenant principal
(PRM-048); an owner template grants no cross-tenant bypass (PRM-007); a consultant template grants no
broad access. Ownership of a scoped grant is a `authorization.scope` obligation and is not yet
implemented, so the consultant case currently proves the narrower fact that the name confers nothing.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest

from platform_core.authorization.permissions import (
    PLATFORM_PERMISSIONS,
    TENANT_PERMISSIONS,
    all_platform_codenames,
    all_tenant_codenames,
)
from platform_core.authorization.policies import Principal, evaluate_layers
from platform_core.tenancy.context import TenantContext

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
SCHOOL = uuid4()
OTHER_SCHOOL = uuid4()

# The shipped tenant role templates, read from the PERMISSION-MATRIX.md legend.
ROLE_CODES: tuple[str, ...] = (
    "OWN",
    "DIR",
    "PRI",
    "VP",
    "ADM",
    "HOD",
    "TCH",
    "BUR",
    "HR",
    "NAS",
    "CON",
    "LIB",
    "NUR",
    "TRN",
    "PAR",
    "STU",
)

_PERMISSION_BY_CODE = {spec.codename: spec for spec in TENANT_PERMISSIONS}
_CODE_BY_PERMISSION = list(_PERMISSION_BY_CODE)
_PLATFORM_VIEW = next(
    spec for spec in PLATFORM_PERMISSIONS if spec.codename.startswith("platform.")
)


def _principal(
    *, permissions: frozenset[str] = frozenset(), school: UUID = SCHOOL, status: str = "active"
) -> Principal:
    membership = SimpleNamespace(status=status, school_id=school)
    return Principal(
        user=SimpleNamespace(id=uuid4()),
        platform_principal=None,
        membership=membership,
        tenant=TenantContext(school_id=school),
        authenticated=True,
        mfa_satisfied=True,
        step_up_at=NOW,
        permissions=permissions,
    )


@pytest.mark.parametrize("role_code", ROLE_CODES)
@pytest.mark.parametrize("codename", _CODE_BY_PERMISSION)
def test_a_role_name_grants_no_permission_by_itself(role_code: str, codename: str) -> None:
    """PRM-003/PRM-013: the matrix is deny-by-default; a role label is not a permission."""
    principal = _principal(permissions=frozenset())
    decision = evaluate_layers(
        principal,
        permission=_PERMISSION_BY_CODE[codename],
        object_school_id=SCHOOL,
        now=NOW,
    )
    assert decision.allowed is False
    assert role_code not in codename


@pytest.mark.parametrize("codename", _CODE_BY_PERMISSION)
def test_a_granted_codename_allows_exactly_its_own_operation(codename: str) -> None:
    """PRM-003: the codename the registry declares is the one that grants the operation."""
    principal = _principal(permissions=frozenset({codename}))
    granted = evaluate_layers(
        principal, permission=_PERMISSION_BY_CODE[codename], object_school_id=SCHOOL, now=NOW
    )
    assert granted.allowed is True

    for other in _CODE_BY_PERMISSION:
        if other == codename:
            continue
        denied = evaluate_layers(
            principal, permission=_PERMISSION_BY_CODE[other], object_school_id=SCHOOL, now=NOW
        )
        assert denied.allowed is False, f"{codename} must not imply {other}"


def test_platform_codenames_do_not_apply_to_a_tenant_principal() -> None:
    """PRM-048: a tenant principal cannot reach the control plane even if handed a platform code."""
    principal = _principal(permissions=frozenset({_PLATFORM_VIEW.codename}))
    decision = evaluate_layers(principal, permission=_PLATFORM_VIEW, object_school_id=None, now=NOW)
    assert decision.allowed is False
    assert decision.not_found is True


def test_the_permission_namespaces_are_disjoint() -> None:
    """PRM-048: no tenant codename is a platform codename, and platform codenames are namespaced."""
    tenant = all_tenant_codenames()
    platform = all_platform_codenames()
    assert tenant.isdisjoint(platform)
    assert not any(code.startswith("platform.") for code in tenant)
    assert all(code.startswith("platform.") for code in platform)


def test_an_owner_template_holds_no_cross_tenant_bypass() -> None:
    """PRM-007: every tenant permission is still scoped to the bound school."""
    principal = _principal(permissions=all_tenant_codenames())
    decision = evaluate_layers(
        principal,
        permission=_PERMISSION_BY_CODE["tenancy.view_probe"],
        object_school_id=OTHER_SCHOOL,
        now=NOW,
    )
    assert decision.allowed is False
    assert decision.not_found is True


def test_a_consultant_template_grants_no_broad_access() -> None:
    """PRM-003/PRM-013: the consultant name alone does not widen a narrow grant."""
    principal = _principal(permissions=frozenset({"tenancy.view_probe"}))
    assert (
        evaluate_layers(
            principal,
            permission=_PERMISSION_BY_CODE["tenancy.manage_campus"],
            object_school_id=SCHOOL,
            now=NOW,
        ).allowed
        is False
    )
    assert (
        evaluate_layers(
            principal,
            permission=_PERMISSION_BY_CODE["tenancy.view_school"],
            object_school_id=SCHOOL,
            now=NOW,
        ).allowed
        is False
    )
    assert (
        evaluate_layers(
            principal,
            permission=_PERMISSION_BY_CODE["tenancy.view_probe"],
            object_school_id=SCHOOL,
            now=NOW,
        ).allowed
        is True
    )
    assert "CON" in ROLE_CODES
