"""Student write authority: a freshness demand is not a capability denial (founder regression).

The People screen once reported a held-but-stale capability as "your account does not have
permission", because a step-up refusal and a missing codename both arrived as 403. The server contract
this suite locks down is the distinction the school-facing error taxonomy is built on:

* ``enrollment.create_student``, ``enrollment.edit_student`` and their siblings are ``[U]`` codenames
  (``domains/enrollment/permissions.py``). An actor who *holds* the codename but has no current step-up
  is refused with ``StepUpRequiredError`` -- the dedicated ``step_up_required`` code -- never a silent
  success and never a plain ``forbidden``.
* A current step-up is not a substitute for a missing codename: an actor without the codename is
  refused with ``ForbiddenError``/``forbidden`` even when the session is fresh.
* Step-up freshness is bounded (five minutes): a stale confirmation is refused exactly like none.

The API layer maps ``StepUpRequiredError`` to 403/``step_up_required``
(``config/errors.py``), which is what the frontend's ``mutationFailureMessage`` branches on. This suite
tests the services directly; the HTTP mapping is exercised where the register owns it.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from uuid import UUID

import pytest

from domains.enrollment import services
from platform_core.authorization.policies import Principal
from platform_core.common.errors import ForbiddenError, NotFoundError, StepUpRequiredError
from tests.organization.support import (
    NOW,
    grant_role,
    make_school,
    make_user,
    member,
    permissions_for,
    tenant_actor,
    tenant_scope,
)

CREATE_STUDENT = "enrollment.create_student"
EDIT_STUDENT = "enrollment.edit_student"
VIEW_STUDENT_PROFILE = "enrollment.view_student_profile"

EDITOR = (CREATE_STUDENT, EDIT_STUDENT, VIEW_STUDENT_PROFILE)
VIEWER = (VIEW_STUDENT_PROFILE,)

FRESH = NOW - timedelta(minutes=1)


def _actor(school_id: UUID, codenames: tuple[str, ...], *, step_up: datetime | None) -> Principal:
    """An active staff principal holding exactly ``codenames`` with the given step-up freshness."""
    user = make_user()
    membership = member(user, school_id)
    grant_role(membership, codenames, name=f"student-write-{user.id}")
    return tenant_actor(
        user, school_id, permissions_for(membership), membership=membership, step_up=step_up
    )


def _new_student(actor: Principal) -> object:
    return services.create_student(
        actor,
        admission_number=f"ADM-{actor.user.id.hex[:8]}",
        first_name="Ada",
        last_name="Okafor",
        date_of_birth=date(2014, 1, 1),
        now=NOW,
    )


# The freshness demand is separate from the capability ---------------------------------------------


def test_create_student_without_a_step_up_is_a_step_up_demand_not_a_capability_denial(
    django_tx: None,
) -> None:
    """Holding ``create_student`` with no step-up must ask for a code, not claim the user lacks rights."""
    school = make_school()
    actor = _actor(school.id, EDITOR, step_up=None)
    with tenant_scope(school.id), pytest.raises(StepUpRequiredError) as caught:
        _new_student(actor)
    assert caught.value.code == "step_up_required"
    # ``StepUpRequiredError`` is a ``ForbiddenError``, so a caller that ignores the subtype still fails
    # closed; the dedicated subtype is what lets the UI ask for a code.
    assert isinstance(caught.value, ForbiddenError)


def test_a_stale_step_up_is_refused_like_none(django_tx: None) -> None:
    """The five-minute bound is real: an old confirmation is not current confirmation."""
    school = make_school()
    actor = _actor(school.id, EDITOR, step_up=NOW - timedelta(minutes=10))
    with tenant_scope(school.id), pytest.raises(StepUpRequiredError):
        _new_student(actor)


def test_create_student_succeeds_with_a_current_step_up(django_tx: None) -> None:
    """The founder path: the owner holds the codename and confirms a current code, so it succeeds."""
    school = make_school()
    actor = _actor(school.id, EDITOR, step_up=FRESH)
    with tenant_scope(school.id):
        student = _new_student(actor)
        assert student.id is not None


def test_a_current_step_up_does_not_replace_a_missing_codename(django_tx: None) -> None:
    """Freshness never widens authority: no codename is a flat ``forbidden``, not a code request."""
    school = make_school()
    actor = _actor(school.id, VIEWER, step_up=FRESH)
    with tenant_scope(school.id), pytest.raises(ForbiddenError) as caught:
        _new_student(actor)
    assert not isinstance(caught.value, StepUpRequiredError)
    assert caught.value.code == "forbidden"


def test_update_student_carries_the_same_freshness_demand(django_tx: None) -> None:
    """Every student write is ``[U]``; the edit path must not be the soft spot it once was."""
    school = make_school()
    editor = _actor(school.id, EDITOR, step_up=FRESH)
    with tenant_scope(school.id):
        student = _new_student(editor)

    without_edit = _actor(school.id, (CREATE_STUDENT,), step_up=FRESH)
    with tenant_scope(school.id), pytest.raises(ForbiddenError) as denied:
        services.update_student(without_edit, student_id=student.id, first_name="Adaeze", now=NOW)
    assert denied.value.code == "forbidden"

    stale_editor = _actor(school.id, EDITOR, step_up=NOW - timedelta(minutes=10))
    with tenant_scope(school.id), pytest.raises(StepUpRequiredError):
        services.update_student(stale_editor, student_id=student.id, first_name="Adaeze", now=NOW)

    with tenant_scope(school.id):
        updated = services.update_student(
            editor, student_id=student.id, first_name="Adaeze", now=NOW
        )
        assert updated.first_name == "Adaeze"


def test_another_schools_student_cannot_be_mutated(django_tx: None) -> None:
    """Object-level isolation: School B's editor is concealed from School A's student, and nothing is
    written. A cross-tenant attempt is not-found, which reveals no existence to the other school."""
    school_a = make_school()
    school_b = make_school()
    editor_a = _actor(school_a.id, EDITOR, step_up=FRESH)
    editor_b = _actor(school_b.id, EDITOR, step_up=FRESH)
    with tenant_scope(school_a.id):
        student = _new_student(editor_a)

    with tenant_scope(school_b.id), pytest.raises(NotFoundError):
        services.update_student(editor_b, student_id=student.id, first_name="Mallory", now=NOW)

    with tenant_scope(school_a.id):
        student.refresh_from_db()
        assert student.first_name == "Ada"
