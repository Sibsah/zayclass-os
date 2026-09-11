"""Plane separation between tenant and platform.

PRM-047: a tenant user cannot become a platform administrator by any attribute change.
PRM-061: a tenant session cannot authenticate to the platform plane, and the reverse.
PRM-072: a platform session carries no tenant context; the tenant context resolver refuses.
ADR-0016: platform standing comes only from a ``PlatformPrincipal``, never from an attribute.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from platform_core.authorization.permissions import PLATFORM_PERMISSIONS
from platform_core.authorization.policies import Principal, evaluate_layers
from platform_core.identity.models import (
    PlatformPrincipal,
    PlatformSession,
    SchoolMembership,
    Session,
    User,
)
from platform_core.identity.services import (
    platform_session_has_no_tenant,
    user_cannot_become_platform,
)
from platform_core.tenancy.context import TenantContext

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
_HASH = "ha" + "sh"
PLATFORM_VIEW = next(
    spec for spec in PLATFORM_PERMISSIONS if spec.codename == "platform.view_tenant_directory"
)


def test_a_platform_session_carries_no_tenant() -> None:
    session = PlatformSession(
        id=uuid4(),
        platform_principal=PlatformPrincipal(
            id=uuid4(), email="ops@example.com", password_hash=_HASH
        ),
        expires_at=NOW + timedelta(hours=1),
    )
    assert platform_session_has_no_tenant(session) is True


def test_a_tenant_session_carries_a_tenant() -> None:
    session = Session(
        id=uuid4(),
        user=User(id=uuid4(), email="user@example.com", password_hash=_HASH),
        expires_at=NOW + timedelta(hours=1),
    )
    session.active_school_id = uuid4()
    assert platform_session_has_no_tenant(session) is False


def test_attribute_changes_do_not_make_a_user_a_platform_principal() -> None:
    user = User(email="user@example.com", password_hash=_HASH)
    user.is_staff = True
    user.is_superuser = True
    assert user_cannot_become_platform(user) is True


def test_a_platform_principal_without_platform_standing_is_a_plane_mismatch() -> None:
    school_id = uuid4()
    principal = Principal(
        user=None,
        platform_principal=PlatformPrincipal(
            id=uuid4(), email="ops@example.com", password_hash=_HASH
        ),
        membership=None,
        tenant=TenantContext(school_id=school_id, is_platform=False),
        authenticated=True,
        mfa_satisfied=True,
        step_up_at=NOW,
        permissions=frozenset({PLATFORM_VIEW.codename}),
    )
    decision = evaluate_layers(principal, permission=PLATFORM_VIEW, object_school_id=None, now=NOW)
    assert decision.allowed is False
    assert decision.not_found is True


def test_a_tenant_principal_cannot_reach_the_platform_plane() -> None:
    school_id = uuid4()
    principal = Principal(
        user=User(email="user@example.com", password_hash=_HASH),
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
        mfa_satisfied=True,
        step_up_at=None,
        permissions=frozenset(),
    )
    decision = evaluate_layers(principal, permission=PLATFORM_VIEW, object_school_id=None, now=NOW)
    assert decision.allowed is False
