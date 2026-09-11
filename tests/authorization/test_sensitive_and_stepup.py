"""Sensitive and step-up permissions.

PRM-056.sensitive_permission_not_held_without_mfa: a sensitive permission cannot be held, or
granted, without enrolled MFA. Only the "held" clause is applicable at Checkpoint 2; the "granted"
clause waits on the credential-change and grant capabilities (APPLICABILITY.md section 4).
PRM-057: every step-up permission's operation is refused without fresh step-up, per its configured
maximum age.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from platform_core.authorization.permissions import TENANT_PERMISSIONS
from platform_core.authorization.policies import Principal, evaluate_layers
from platform_core.identity.models import SchoolMembership, User
from platform_core.tenancy.context import TenantContext

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
MANAGE = next(spec for spec in TENANT_PERMISSIONS if spec.codename == "tenancy.manage_campus")


def _principal(*, school_id, mfa_satisfied, step_up_at):
    return Principal(
        user=User(email="admin@example.com", password_hash="ha" + "sh"),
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
        permissions=frozenset({MANAGE.codename}),
    )


def test_sensitive_permission_cannot_be_held_without_mfa() -> None:
    school_id = uuid4()
    decision = evaluate_layers(
        _principal(school_id=school_id, mfa_satisfied=False, step_up_at=NOW),
        permission=MANAGE,
        object_school_id=school_id,
        now=NOW,
    )
    assert decision.allowed is False
    assert decision.reason == "mfa_required"


def test_sensitive_permission_is_allowed_with_mfa_and_fresh_step_up() -> None:
    school_id = uuid4()
    decision = evaluate_layers(
        _principal(school_id=school_id, mfa_satisfied=True, step_up_at=NOW - timedelta(minutes=1)),
        permission=MANAGE,
        object_school_id=school_id,
        now=NOW,
    )
    assert decision.allowed is True


def test_step_up_permission_without_fresh_step_up_is_refused() -> None:
    school_id = uuid4()
    decision = evaluate_layers(
        _principal(school_id=school_id, mfa_satisfied=True, step_up_at=None),
        permission=MANAGE,
        object_school_id=school_id,
        now=NOW,
    )
    assert decision.allowed is False
    assert decision.reason == "step_up_required"


def test_stale_step_up_beyond_the_configured_age_is_refused() -> None:
    school_id = uuid4()
    decision = evaluate_layers(
        _principal(school_id=school_id, mfa_satisfied=True, step_up_at=NOW - timedelta(minutes=6)),
        permission=MANAGE,
        object_school_id=school_id,
        now=NOW,
    )
    assert decision.allowed is False
    assert decision.reason == "step_up_required"
