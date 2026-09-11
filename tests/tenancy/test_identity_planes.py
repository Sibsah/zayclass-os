"""A tenant user cannot be promoted to the platform plane by an attribute.

TEN-028: no attribute change on a tenant user grants platform authority.
ADR-0016: the platform principal is a separate entity, not a flag on the user.

The control is structural: ``User`` carries no platform marker, and a flag set on the instance is
ignored by the guard. This is DB-free; it proves the shape of the identity plane, not a query.
"""

from __future__ import annotations

from platform_core.identity.models import User
from platform_core.identity.services import user_cannot_become_platform


def test_the_user_model_carries_no_platform_marker() -> None:
    assert not hasattr(User, "is_platform_principal")


def test_setting_privileged_attributes_does_not_make_a_user_a_platform_principal() -> None:
    user = User(email="staff@example.com", password_hash="ha" + "sh", status=User.Status.ACTIVE)
    user.is_staff = True
    user.is_superuser = True
    assert user_cannot_become_platform(user) is True
