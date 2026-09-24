"""Behaviour of the daily student attendance services against real PostgreSQL.

Every call goes through the real policy layer: an actor is an active staff membership plus a school-owned
role carrying exactly the codenames the service demands, and the tenant is bound with the same GUC a
request binds. The database invariants these tests exercise are the ones the registers name: INT-023
(correction preserves the prior value and its actor), the one-row-per-student-per-day unique constraint,
and the tenant boundary that makes a foreign card, student or register resolve to nothing (TEN-001).
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from django.db import IntegrityError, transaction  # type: ignore[import-untyped]

from domains.attendance import services
from domains.attendance.models import (
    AttendanceCorrection,
    AttendanceRecord,
    AttendanceRegister,
    AttendanceState,
)
from platform_core.common.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    StepUpRequiredError,
)
from tests.attendance.support import (
    attendance_actor,
    seed_card,
    seed_class,
    seed_placed_student,
    seed_session,
)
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

MARK = "attendance.mark_student_attendance"
VIEW = "attendance.view_student_attendance"
EDIT = "attendance.edit_student_attendance"
CLOSE = "attendance.close_attendance_register"
SUMMARY = "attendance.view_attendance_summary"


def _school_with_students(count: int = 1) -> tuple[object, object, list]:
    school = make_school(f"att-{uuid4().hex[:8]}")
    session = seed_session(school.id)
    school_class = seed_class(school.id)
    students = [
        seed_placed_student(school.id, session, school_class, first_name=f"S{i}")
        for i in range(count)
    ]
    return school, school_class, students


def test_scan_marks_present_and_is_idempotent(django_tx: None) -> None:
    """A card scan marks the active student present once; a repeat scan returns the same row."""
    school, _, [(student, _)] = _school_with_students()
    card = seed_card(school.id, student)
    actor = attendance_actor(school.id, (MARK, VIEW))

    with tenant_scope(school.id):
        first = services.scan_and_mark(actor, card_public_id=str(card.public_id), now=NOW)
        assert first.already_marked is False
        assert first.full_name == student.first_name + " " + student.last_name
        assert first.state_code == "present"
        assert first.marked_at == NOW
        assert first.source == AttendanceRecord.Source.QR

        second = services.scan_and_mark(actor, card_public_id=str(card.public_id), now=NOW)
        assert second.already_marked is True
        assert second.state_code == "present"
        assert AttendanceRecord.objects.filter(student_id=student.id).count() == 1


def test_scan_of_a_revoked_card_is_not_found(django_tx: None) -> None:
    school, _, [(student, _)] = _school_with_students()
    revoked = seed_card(school.id, student, status="revoked")
    actor = attendance_actor(school.id, (MARK, VIEW))
    with tenant_scope(school.id):
        with pytest.raises(NotFoundError):
            services.scan_and_mark(actor, card_public_id=str(revoked.public_id), now=NOW)
        assert AttendanceRecord.objects.count() == 0


def test_scan_of_a_malformed_code_is_not_found(django_tx: None) -> None:
    """A garbage code is a card the school does not have, not a server error."""
    school, _, _ = _school_with_students()
    actor = attendance_actor(school.id, (MARK, VIEW))
    with tenant_scope(school.id), pytest.raises(NotFoundError):
        services.scan_and_mark(actor, card_public_id="not-a-uuid", now=NOW)


def test_scan_requires_mark_authority(django_tx: None) -> None:
    """Holding only the read codename is not authority to mark."""
    school, _, [(student, _)] = _school_with_students()
    card = seed_card(school.id, student)
    actor = attendance_actor(school.id, (VIEW,))
    with tenant_scope(school.id):
        with pytest.raises(ForbiddenError):
            services.scan_and_mark(actor, card_public_id=str(card.public_id), now=NOW)
        assert AttendanceRecord.objects.count() == 0


def test_card_from_another_school_resolves_to_nothing(django_tx: None) -> None:
    school_a, _, _ = _school_with_students()
    school_b, _, [(student_b, _)] = _school_with_students()
    card_b = seed_card(school_b.id, student_b)
    actor_a = attendance_actor(school_a.id, (MARK, VIEW))
    with tenant_scope(school_a.id), pytest.raises(NotFoundError):
        services.scan_and_mark(actor_a, card_public_id=str(card_b.public_id), now=NOW)


def test_card_of_an_inactive_student_is_refused(django_tx: None) -> None:
    school, _, [(student, _)] = _school_with_students()
    with tenant_scope(school.id):
        student.status = "inactive"
        student.save(update_fields=["status"])
    card = seed_card(school.id, student)
    actor = attendance_actor(school.id, (MARK, VIEW))
    with tenant_scope(school.id), pytest.raises(ForbiddenError):
        services.scan_and_mark(actor, card_public_id=str(card.public_id), now=NOW)


def test_manual_mark_records_the_chosen_state(django_tx: None) -> None:
    school, _, [(student, _)] = _school_with_students()
    actor = attendance_actor(school.id, (MARK, VIEW))
    with tenant_scope(school.id):
        result = services.mark_manual(
            actor, student_id=student.id, state_code="absent", now=NOW, note="reported ill"
        )
        assert result.state_code == "absent"
        assert result.source == AttendanceRecord.Source.MANUAL
        assert result.already_marked is False


def test_manual_mark_of_an_unknown_state_is_not_found(django_tx: None) -> None:
    school, _, [(student, _)] = _school_with_students()
    actor = attendance_actor(school.id, (MARK, VIEW))
    with tenant_scope(school.id), pytest.raises(NotFoundError):
        services.mark_manual(actor, student_id=student.id, state_code="teleported", now=NOW)


def test_manual_mark_of_a_foreign_student_id_is_not_found(django_tx: None) -> None:
    """A caller cannot reach another school's student by naming its id (TEN-009)."""
    school_a, _, _ = _school_with_students()
    school_b, _, [(student_b, _)] = _school_with_students()
    actor_a = attendance_actor(school_a.id, (MARK, VIEW))
    with tenant_scope(school_a.id), pytest.raises(NotFoundError):
        services.mark_manual(actor_a, student_id=student_b.id, state_code="present", now=NOW)


def test_correction_preserves_history_and_actor(django_tx: None) -> None:
    """INT-023: a correction records the previous state and the actor; it never erases them."""
    school, _, [(student, _)] = _school_with_students()
    actor = attendance_actor(school.id, (MARK, VIEW, EDIT))
    with tenant_scope(school.id):
        marked = services.mark_manual(actor, student_id=student.id, state_code="present", now=NOW)
        corrected = services.correct_attendance(
            actor,
            record_id=marked.record_id,
            state_code="absent",
            reason="Left early, confirmed by the class teacher",
            now=NOW,
        )
        assert corrected.state.code == "absent"
        history = AttendanceCorrection.objects.filter(record_id=marked.record_id)
        assert history.count() == 1
        correction = history.get()
        assert correction.previous_state.code == "present"
        assert correction.new_state.code == "absent"
        assert correction.actor_id == actor.user.id
        assert correction.reason

        with pytest.raises(ConflictError):
            services.correct_attendance(
                actor,
                record_id=marked.record_id,
                state_code="absent",
                reason="no change",
                now=NOW,
            )


def test_correction_requires_edit_authority(django_tx: None) -> None:
    school, _, [(student, _)] = _school_with_students()
    actor = attendance_actor(school.id, (MARK, VIEW))
    with tenant_scope(school.id):
        marked = services.mark_manual(actor, student_id=student.id, state_code="present", now=NOW)
        with pytest.raises(ForbiddenError):
            services.correct_attendance(
                actor, record_id=marked.record_id, state_code="absent", reason="try", now=NOW
            )


def test_correction_requires_a_reason(django_tx: None) -> None:
    school, _, [(student, _)] = _school_with_students()
    actor = attendance_actor(school.id, (MARK, VIEW, EDIT))
    with tenant_scope(school.id):
        marked = services.mark_manual(actor, student_id=student.id, state_code="present", now=NOW)
        with pytest.raises(ConflictError):
            services.correct_attendance(
                actor, record_id=marked.record_id, state_code="absent", reason="   ", now=NOW
            )


def test_unmarked_is_the_absence_of_a_record_not_an_absent_row(django_tx: None) -> None:
    """Marking one of three students leaves two unmarked, not two absent."""
    school, _, students = _school_with_students(3)
    actor = attendance_actor(school.id, (MARK, VIEW, SUMMARY))
    with tenant_scope(school.id):
        services.mark_manual(actor, student_id=students[0][0].id, state_code="present", now=NOW)
        summary = services.attendance_summary(actor, academic_date=NOW.date(), now=NOW)
        assert summary.expected == 3
        assert summary.present == 1
        assert summary.absent == 0
        assert summary.marked == 1
        assert summary.unmarked == 2
        assert AttendanceRecord.objects.count() == 1


def test_counts_derive_from_the_semantic_flags_not_the_state_name(django_tx: None) -> None:
    """A school-configured state counts as present because of its flag, not its label."""
    school, _, [(student, _)] = _school_with_students()
    actor = attendance_actor(school.id, (MARK, VIEW, SUMMARY))
    with tenant_scope(school.id):
        services.ensure_default_states()
        AttendanceState.objects.create(
            school_id=school.id,
            code="arrived-by-taxi",
            label="Arrived by taxi",
            order_index=5,
            counts_as_present=True,
        )
        services.mark_manual(actor, student_id=student.id, state_code="arrived-by-taxi", now=NOW)
        summary = services.attendance_summary(actor, academic_date=NOW.date(), now=NOW)
        assert summary.present == 1
        assert summary.absent == 0
        assert any(code == "arrived-by-taxi" for code, _, _ in summary.counts)


def test_close_converts_only_the_unmarked_to_absent(django_tx: None) -> None:
    """Closure is the only path from UNMARKED to ABSENT, and it leaves marked students alone."""
    school, _, students = _school_with_students(2)
    actor = attendance_actor(school.id, (MARK, VIEW, CLOSE))
    with tenant_scope(school.id):
        services.mark_manual(actor, student_id=students[0][0].id, state_code="present", now=NOW)
        register, absent_recorded = services.close_register(
            actor, academic_date=NOW.date(), reason="End of school day", now=NOW
        )
        assert absent_recorded == 1
        assert register.status == AttendanceRegister.Status.CLOSED
        assert AttendanceRecord.objects.count() == 2
        assert AttendanceRecord.objects.get(student_id=students[0][0].id).state.code == "present"
        closed = AttendanceRecord.objects.get(student_id=students[1][0].id)
        assert closed.state.code == "absent"
        assert closed.source == AttendanceRecord.Source.CLOSURE

        with pytest.raises(ConflictError):
            services.close_register(actor, academic_date=NOW.date(), reason="again", now=NOW)


def test_marking_after_close_is_refused(django_tx: None) -> None:
    school, _, [(student, _)] = _school_with_students()
    card = seed_card(school.id, student)
    actor = attendance_actor(school.id, (MARK, VIEW, CLOSE))
    with tenant_scope(school.id):
        services.close_register(actor, academic_date=NOW.date(), reason="closed", now=NOW)
        with pytest.raises(ConflictError):
            services.scan_and_mark(actor, card_public_id=str(card.public_id), now=NOW)


def test_close_requires_step_up(django_tx: None) -> None:
    """Closure is sensitive: a fresh step-up is required, not only the codename."""
    school, _, _ = _school_with_students()
    user = make_user()
    membership = member(user, school.id)
    grant_role(membership, (CLOSE,), name=f"closer-{uuid4().hex[:6]}")
    actor = tenant_actor(
        user,
        school.id,
        permissions_for(membership),
        membership=membership,
        step_up=None,
    )
    with tenant_scope(school.id), pytest.raises(StepUpRequiredError):
        services.close_register(actor, academic_date=NOW.date(), reason="no step-up", now=NOW)


def test_summary_requires_summary_authority(django_tx: None) -> None:
    school, _, _ = _school_with_students()
    actor = attendance_actor(school.id, (VIEW,))
    with tenant_scope(school.id), pytest.raises(ForbiddenError):
        services.attendance_summary(actor, academic_date=NOW.date(), now=NOW)


def test_register_view_is_bounded_and_tenant_scoped(django_tx: None) -> None:
    school, school_class, students = _school_with_students(3)
    actor = attendance_actor(school.id, (MARK, VIEW))
    with tenant_scope(school.id):
        services.mark_manual(actor, student_id=students[0][0].id, state_code="present", now=NOW)
        view = services.register_view(
            actor,
            academic_date=NOW.date(),
            now=NOW,
            class_id=school_class.id,
            offset=0,
            limit=2,
        )
        assert view.total == 3
        assert len(view.rows) == 2
        assert view.offset == 0
        assert view.limit == 2
        assert view.summary.expected == 3
        assert view.summary.present == 1
        assert view.summary.unmarked == 2
        assert any(row.record_id is None for row in view.rows)


def test_one_record_per_student_per_day_is_enforced_by_the_database(django_tx: None) -> None:
    """The unique constraint, not an application check, is the concurrency guarantee."""
    school, _, [(student, _)] = _school_with_students()
    actor = attendance_actor(school.id, (MARK, VIEW))
    with tenant_scope(school.id):
        result = services.mark_manual(actor, student_id=student.id, state_code="present", now=NOW)
        record = AttendanceRecord.objects.get(id=result.record_id)
        state = AttendanceState.objects.get(school_id=school.id, code="late")
        with pytest.raises(IntegrityError), transaction.atomic():
            AttendanceRecord.objects.create(
                school_id=school.id,
                register_id=record.register_id,
                student_id=student.id,
                enrollment_id=record.enrollment_id,
                state=state,
                source=AttendanceRecord.Source.MANUAL,
                marked_at=NOW,
            )


def test_register_status_is_not_started_then_open_then_closed(django_tx: None) -> None:
    """A day with no register is NOT_STARTED; viewing does not create one; marking opens it."""
    school, _, [(student, _)] = _school_with_students()
    actor = attendance_actor(school.id, (MARK, VIEW, CLOSE))
    with tenant_scope(school.id):
        assert services.register_view(actor, academic_date=NOW.date(), now=NOW).status == (
            "not_started"
        )
        assert AttendanceRegister.objects.count() == 0

        services.mark_manual(actor, student_id=student.id, state_code="present", now=NOW)
        assert services.register_view(actor, academic_date=NOW.date(), now=NOW).status == "open"
        assert AttendanceRegister.objects.count() == 1

        services.close_register(actor, academic_date=NOW.date(), reason="End of day", now=NOW)
        assert services.register_view(actor, academic_date=NOW.date(), now=NOW).status == "closed"


def test_restricted_enrolled_student_stays_on_the_roster_behind_a_safe_flag(
    django_tx: None,
) -> None:
    """Canonical enrollment keeps a restricted student expected; only a reason-free flag is shown."""
    school, _, [(student, _)] = _school_with_students()
    actor = attendance_actor(school.id, (MARK, VIEW))
    with tenant_scope(school.id):
        student.restriction_state = "restricted"
        student.save(update_fields=["restriction_state"])

        view = services.register_view(actor, academic_date=NOW.date(), now=NOW)
        assert view.total == 1
        assert len(view.rows) == 1
        row = view.rows[0]
        assert row.restricted is True
        # The safe indicator is a boolean; no restriction reason or state travels through attendance.
        assert not hasattr(row, "restriction_reason")
        assert not hasattr(row, "restriction_state")


def test_marking_a_restricted_student_is_refused(django_tx: None) -> None:
    """Manual marking must not become a side channel around the restriction policy."""
    school, _, [(student, _)] = _school_with_students()
    card = seed_card(school.id, student)
    actor = attendance_actor(school.id, (MARK, VIEW))
    with tenant_scope(school.id):
        student.restriction_state = "restricted"
        student.save(update_fields=["restriction_state"])

        with pytest.raises(ForbiddenError):
            services.mark_manual(actor, student_id=student.id, state_code="present", now=NOW)
        with pytest.raises(ForbiddenError):
            services.scan_and_mark(actor, card_public_id=str(card.public_id), now=NOW)
        assert AttendanceRecord.objects.count() == 0


def test_tombstoned_student_is_absent_from_the_roster(django_tx: None) -> None:
    """Tombstoning removes the student from the expected roster entirely."""
    school, _, [(student, _)] = _school_with_students()
    actor = attendance_actor(school.id, (MARK, VIEW))
    with tenant_scope(school.id):
        student.restriction_state = "tombstoned"
        student.save(update_fields=["restriction_state"])
        view = services.register_view(actor, academic_date=NOW.date(), now=NOW)
        assert view.total == 0
        assert view.rows == ()
