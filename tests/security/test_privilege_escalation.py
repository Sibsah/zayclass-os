"""Privilege escalation from a compromised tenant account.

SEC-013: a compromised ordinary tenant user does not become a platform administrator.
SEC-021: an attacker holding a stolen session cannot reach a sensitive operation without step-up.

Both are enforced in the authorization policy, not in a view. The decision objects are built from
unsaved models and no query runs (APPLICABILITY.md section 5).
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from platform_core.authorization.permissions import PLATFORM_PERMISSIONS, TENANT_PERMISSIONS
from platform_core.authorization.policies import Principal, enforce, evaluate_layers
from platform_core.common.errors import ForbiddenError
from platform_core.identity.models import SchoolMembership, User
from platform_core.identity.services import user_cannot_become_platform
from platform_core.tenancy.context import TenantContext

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
MANAGE = next(spec for spec in TENANT_PERMISSIONS if spec.codename == "tenancy.manage_campus")
PLATFORM_VIEW = next(
    spec for spec in PLATFORM_PERMISSIONS if spec.codename == "platform.view_tenant_directory"
)


def _tenant_principal(*, school_id, permissions, mfa_satisfied=True, step_up_at=None):
    return Principal(
        user=User(email="compromised@example.com", password_hash="ha" + "sh"),
        platform_principal=None,
        membership=SchoolMembership(
            id=uuid4(),
            user_id=uuid4(),
            school_id=school_id,
            person_type=SchoolMembership.PersonType.STAFF,
            status=SchoolMembership.Status.ACTIVE,
        ),
        tenant=TenantContext(school_id=school_id),
        authenticated=True,
        mfa_satisfied=mfa_satisfied,
        step_up_at=step_up_at,
        permissions=frozenset(permissions),
    )


def test_a_compromised_tenant_user_does_not_become_a_platform_administrator() -> None:
    school_id = uuid4()
    principal = _tenant_principal(school_id=school_id, permissions={PLATFORM_VIEW.codename})
    principal.user.is_staff = True
    principal.user.is_superuser = True
    assert user_cannot_become_platform(principal.user) is True
    decision = evaluate_layers(principal, permission=PLATFORM_VIEW, object_school_id=None, now=NOW)
    assert decision.reason != "platform", "the platform branch requires a PlatformPrincipal"


def test_a_stolen_session_cannot_reach_a_sensitive_operation_without_step_up() -> None:
    school_id = uuid4()
    principal = _tenant_principal(
        school_id=school_id, permissions={MANAGE.codename}, mfa_satisfied=True, step_up_at=None
    )
    decision = evaluate_layers(principal, permission=MANAGE, object_school_id=school_id, now=NOW)
    assert decision.allowed is False
    assert decision.reason == "step_up_required"
    with pytest.raises(ForbiddenError):
        enforce(decision)
