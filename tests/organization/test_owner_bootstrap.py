"""Organization-domain service behaviour: branding, identity and onboarding.

These are the domain's own surface tests. They are not in a protected directory and carry no register
id; the register-bearing evidence for the same code lives in ``tests/authorization``, ``tests/tenancy``,
``tests/security`` and ``tests/integrity``.
"""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest

from domains.organization import services
from domains.organization.colours import InvalidColourError, normalise_colour
from platform_core.authorization.policies import Principal
from platform_core.common.errors import ConflictError
from tests.organization.support import (
    NOW,
    make_school,
    make_user,
    member,
    tenant_actor,
    tenant_scope,
)

CONFIGURE = "organization.configure_school"
BRANDING = "organization.manage_branding"
VIEW = "organization.view_school_profile"


def _actor(school_id: UUID, codenames: tuple[str, ...]) -> Principal:
    user = make_user()
    membership = member(user, school_id)
    return tenant_actor(user, school_id, frozenset(codenames), membership=membership)


def test_normalise_colour_folds_case_and_rejects_non_canonical_forms() -> None:
    """Only a six-digit hex colour is canonical; everything a renderer could reinterpret is refused."""
    assert normalise_colour("  #AABBCC  ") == "#aabbcc"
    for value in ("red", "rgb(0, 0, 0)", "#abc", "#aabbccdd", "", "0x123456"):
        with pytest.raises(InvalidColourError):
            normalise_colour(value)


def test_branding_colours_are_independent_and_canonical(django_tx: None) -> None:
    """The two colours are separate tenant values, stored in canonical form."""
    school = make_school(f"brand-{uuid4().hex[:8]}")
    principal = _actor(school.id, (BRANDING,))
    with tenant_scope(school.id):
        brand = services.manage_branding(
            principal, now=NOW, primary_colour="#AABBCC", motto="Learn"
        )
        assert brand.primary_colour == "#aabbcc"
        assert brand.secondary_colour == ""

        brand = services.manage_branding(principal, now=NOW, secondary_colour="#00ff00")
        assert brand.primary_colour == "#aabbcc"
        assert brand.secondary_colour == "#00ff00"


def test_a_non_canonical_branding_colour_is_refused(django_tx: None) -> None:
    """Arbitrary tenant CSS never reaches storage."""
    school = make_school(f"badcolour-{uuid4().hex[:8]}")
    principal = _actor(school.id, (BRANDING,))
    with tenant_scope(school.id), pytest.raises(ConflictError):
        services.manage_branding(principal, now=NOW, primary_colour="rgb(1,2,3)")


def test_changing_the_name_does_not_change_the_slug(django_tx: None) -> None:
    """The one canonical name may change; tenant-resolution identity does not."""
    school = make_school(f"slug-{uuid4().hex[:8]}")
    slug = school.slug
    principal = _actor(school.id, (CONFIGURE,))
    with tenant_scope(school.id):
        updated = services.configure_school(principal, now=NOW, name="A New Official Name")
    assert updated.name == "A New Official Name"
    assert updated.slug == slug


def test_view_profile_returns_identity_and_branding(django_tx: None) -> None:
    """The profile view reflects both the school's contact data and its branding."""
    school = make_school(f"view-{uuid4().hex[:8]}")
    principal = _actor(school.id, (VIEW, BRANDING))
    with tenant_scope(school.id):
        services.manage_branding(principal, now=NOW, motto="Excellence")
        profile = services.view_school_profile(principal, now=NOW)
    assert profile.school.id == school.id
    assert profile.brand is not None and profile.brand.motto == "Excellence"


def test_complete_onboarding_activates_the_school(django_tx: None) -> None:
    """Onboarding transitions the school out of its provisioning state."""
    from platform_core.tenancy.models import School

    school = make_school(f"onb-{uuid4().hex[:8]}")
    principal = _actor(school.id, ("organization.complete_onboarding",))
    with tenant_scope(school.id):
        updated = services.complete_onboarding(principal, now=NOW)
    assert updated.status == School.Status.ACTIVE


@pytest.mark.parametrize("source", ["provisioned", "onboarding"])
def test_complete_onboarding_moves_only_a_pre_active_school_to_active(
    django_tx: None, source: str
) -> None:
    """The canonical transition: Provisioned -> Onboarding -> Active, both pre-active stages complete."""
    from platform_core.tenancy.models import School

    school = make_school(f"onb-{source}-{uuid4().hex[:8]}", status=source)
    principal = _actor(school.id, ("organization.complete_onboarding",))
    with tenant_scope(school.id):
        updated = services.complete_onboarding(principal, now=NOW)
    assert updated.status == School.Status.ACTIVE
    assert School.objects.get(id=school.id).status == School.Status.ACTIVE


@pytest.mark.parametrize("illegal", ["active", "past_due", "suspended", "cancelled"])
def test_complete_onboarding_refuses_every_non_pre_active_state(
    django_tx: None, illegal: str
) -> None:
    """A school that has left onboarding cannot be forced back into active by the onboarding service.

    Re-running it on an active school is not idempotent activation, and past-due, suspended and
    cancelled schools are never reactivated by a service whose only job is to finish onboarding.
    """
    from platform_core.tenancy.models import School

    school = make_school(f"onb-{illegal}-{uuid4().hex[:8]}", status=illegal)
    principal = _actor(school.id, ("organization.complete_onboarding",))
    with tenant_scope(school.id), pytest.raises(ConflictError):
        services.complete_onboarding(principal, now=NOW)
    assert School.objects.get(id=school.id).status == illegal
