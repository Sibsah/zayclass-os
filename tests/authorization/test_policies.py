"""The seven authorization layers, evaluated as a pure decision.

PRM-002: a principal with no relevant role assignment is refused even holding the permission by
another route.
PRM-003: a principal lacking the required codename is refused, and the codename checked is the one
the registry declares.
PRM-006: an operation illegal in the current workflow state is refused even with permission and
scope.
PRM-007: a cross-tenant or unrelated object returns not-found; a permission failure on a visible
object returns forbidden.

These call ``evaluate_layers`` directly. No query runs: memberships and users are unsaved model
instances and the decision is arithmetic over them (APPLICABILITY.md section 5).
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from platform_core.authorization.permissions import (
    TENANT_PERMISSIONS,
    all_tenant_codenames,
)
from platform_core.authorization.policies import Principal, enforce, evaluate_layers
from platform_core.common.errors import (
    ForbiddenError,
    NotFoundError,
    StepUpRequiredError,
    UnauthorizedError,
)
from platform_core.identity.models import SchoolMembership, User
from platform_core.tenancy.context import TenantContext

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
VIEW = next(spec for spec in TENANT_PERMISSIONS if spec.codename == "tenancy.view_school")


def _membership(school_id):
    return SchoolMembership(
        id=uuid4(),
        user_id=uuid4(),
        school_id=school_id,
        person_type=SchoolMembership.PersonType.STAFF,
        status=SchoolMembership.Status.ACTIVE,
    )


def _principal(*, school_id, permissions, membership=None, object_owner=None):
    return Principal(
        user=User(email="staff@example.com", password_hash="ha" + "sh"),
        platform_principal=None,
        membership=membership,
        tenant=TenantContext(school_id=school_id),
        authenticated=True,
        mfa_satisfied=True,
        step_up_at=None,
        permissions=frozenset(permissions),
    )


def test_principal_with_no_role_assignment_is_refused_even_holding_the_codename() -> None:
    school_id = uuid4()
    decision = evaluate_layers(
        _principal(school_id=school_id, permissions={VIEW.codename}, membership=None),
        permission=VIEW,
        object_school_id=school_id,
        now=NOW,
    )
    assert decision.allowed is False
    assert decision.reason == "inactive"


def test_missing_codename_is_refused() -> None:
    school_id = uuid4()
    decision = evaluate_layers(
        _principal(school_id=school_id, permissions=frozenset(), membership=_membership(school_id)),
        permission=VIEW,
        object_school_id=school_id,
        now=NOW,
    )
    assert decision.allowed is False
    assert decision.reason == "forbidden"


def test_a_different_codename_does_not_satisfy_the_required_one() -> None:
    school_id = uuid4()
    decision = evaluate_layers(
        _principal(
            school_id=school_id,
            permissions={"tenancy.manage_campus"},
            membership=_membership(school_id),
        ),
        permission=VIEW,
        object_school_id=school_id,
        now=NOW,
    )
    assert decision.allowed is False
    assert (
        VIEW.codename in all_tenant_codenames()
    ), "the required codename must be a registry codename"


def test_an_illegal_workflow_state_is_refused_even_with_permission_and_scope() -> None:
    school_id = uuid4()
    decision = evaluate_layers(
        _principal(
            school_id=school_id,
            permissions={VIEW.codename},
            membership=_membership(school_id),
        ),
        permission=VIEW,
        object_school_id=school_id,
        now=NOW,
        workflow_ok=False,
    )
    assert decision.allowed is False
    assert decision.reason == "workflow"


def test_a_cross_tenant_object_returns_not_found() -> None:
    school_id = uuid4()
    decision = evaluate_layers(
        _principal(
            school_id=school_id,
            permissions={VIEW.codename},
            membership=_membership(school_id),
        ),
        permission=VIEW,
        object_school_id=uuid4(),
        now=NOW,
    )
    assert decision.allowed is False
    assert decision.not_found is True


def test_a_permission_failure_on_a_visible_object_returns_forbidden() -> None:
    school_id = uuid4()
    decision = evaluate_layers(
        _principal(school_id=school_id, permissions=frozenset(), membership=_membership(school_id)),
        permission=VIEW,
        object_school_id=school_id,
        now=NOW,
    )
    assert decision.allowed is False
    assert decision.not_found is False


def test_enforce_maps_not_found_to_404_and_forbidden_to_403() -> None:
    from platform_core.authorization.policies import deny

    try:
        enforce(deny(not_found=True))
    except NotFoundError:
        pass
    else:  # pragma: no cover - the assertion below is the real check
        raise AssertionError("a cross-tenant decision must not be enforced as forbidden")

    try:
        enforce(deny(not_found=False, reason="forbidden"))
    except ForbiddenError:
        pass
    else:  # pragma: no cover
        raise AssertionError("a visible-object denial must not be enforced as not-found")

    try:
        enforce(deny(reason="unauthenticated"))
    except UnauthorizedError:
        pass
    else:  # pragma: no cover
        raise AssertionError("an unauthenticated decision must be enforced as 401")


def test_enforce_distinguishes_a_missing_step_up_from_a_permission_denial() -> None:
    """A held permission whose freshness requirement is unmet is not a generic "not permitted" 403.

    The client can only offer the accepted step-up flow if the response distinguishes the two, so the
    denial raised here carries its own ``step_up_required`` code rather than collapsing to ``forbidden``.
    """
    from platform_core.authorization.policies import deny

    denial = deny(not_found=False, reason="step_up_required")
    with pytest.raises(StepUpRequiredError) as raised:
        enforce(denial)
    assert raised.value.code == "step_up_required"
