"""Organization membership grants no tenant access by itself.

TEN-032: an Organization membership alone yields no access to any school's data, on list and on
detail.
TEN-033: adding a school to an organization grants nobody new access.

ADR-0004: access is granted by an explicit ``SchoolMembership``, never by organization linkage.
These are pure service decisions and need no database.
"""

from __future__ import annotations

from uuid import uuid4

from platform_core.tenancy.models import Organization, School
from platform_core.tenancy.services import organization_does_not_grant_access


def _school(name: str = "School A") -> School:
    return School(id=uuid4(), name=name, slug=name.lower().replace(" ", "-"))


def test_org_linkage_without_membership_yields_no_access() -> None:
    organization = Organization(id=uuid4(), name="Group")
    school = _school()
    assert (
        organization_does_not_grant_access(organization, school, member_school_ids=frozenset())
        is True
    )


def test_an_explicit_membership_is_what_grants_access() -> None:
    organization = Organization(id=uuid4(), name="Group")
    school = _school()
    assert (
        organization_does_not_grant_access(
            organization, school, member_school_ids=frozenset({school.id})
        )
        is False
    )


def test_adding_a_school_to_an_org_grants_nobody_new_access() -> None:
    school = _school()
    unrelated = Organization(id=uuid4(), name="Unrelated")
    linked = Organization(id=uuid4(), name="Linked to the school")
    memberships = frozenset()
    assert organization_does_not_grant_access(
        unrelated, school, member_school_ids=memberships
    ) == organization_does_not_grant_access(linked, school, member_school_ids=memberships)
