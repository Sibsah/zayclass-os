"""Shared helpers for the academics-domain unit and integration suites.

The suites run against the real schema as the runtime application role, so an actor is built the way
the request path builds one: an active staff membership plus a school-owned role carrying the
codenames the service under test demands. The helpers that need a bound tenant -
``member``, ``grant_role`` and ``permissions_for`` - live in ``tests.organization.support`` and are
reused here rather than duplicated. Nothing in this module mocks or bypasses the policy layer.
"""

from __future__ import annotations

from uuid import UUID, uuid4

from platform_core.authorization.policies import Principal
from tests.organization.support import (
    grant_role,
    make_user,
    member,
    permissions_for,
    tenant_actor,
)

MANAGE_DEPARTMENT = "academics.manage_department"
MANAGE_SESSION_AND_TERM = "academics.manage_session_and_term"
MANAGE_CLASS = "academics.manage_class"
MANAGE_SUBJECT = "academics.manage_subject"
ASSIGN_TEACHER = "academics.assign_teacher"
VIEW = "academics.view_structure"

ALL_CODENAMES = (
    MANAGE_DEPARTMENT,
    MANAGE_SESSION_AND_TERM,
    MANAGE_CLASS,
    MANAGE_SUBJECT,
    ASSIGN_TEACHER,
    VIEW,
)


def academics_actor(school_id: UUID, codenames: tuple[str, ...] = ALL_CODENAMES) -> Principal:
    """A tenant staff principal holding exactly ``codenames`` in ``school_id``."""
    user = make_user()
    membership = member(user, school_id)
    grant_role(membership, codenames, name=f"academics-{uuid4().hex[:8]}")
    return tenant_actor(user, school_id, permissions_for(membership), membership=membership)
