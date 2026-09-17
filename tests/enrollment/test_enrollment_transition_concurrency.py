"""Real-PostgreSQL concurrency evidence for the enrollment placement transition (MEDIUM-1).

The fix that serializes a withdrawal and a promotion of the same source enrollment is a row lock, and
a lock cannot be proven by an interleaving a single-threaded test hopes for. Each case here seeds
*committed* rows, then drives the real service from two threads, each with its own connection and its
own tenant binding, released together by a barrier. The row lock in ``withdraw_student`` /
``_apply_promotion`` is therefore the control under test, not a mock of it.

The committed rows are removed in ``finally`` because they are visible to the whole database, unlike
the transaction-rolled-back ``django_tx`` suites.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from uuid import UUID, uuid4

from django.db import close_old_connections, transaction  # type: ignore[import-untyped]

from domains.academics.models import AcademicSession, SchoolClass
from domains.enrollment import services
from domains.enrollment.models import Enrollment, PromotionRecord, Student
from platform_core.authorization.policies import Principal
from platform_core.common.errors import KernelError, NotFoundError
from platform_core.identity.models import SchoolMembership, User
from platform_core.tenancy.models import School
from tests.organization.support import (
    NOW,
    UNUSABLE,
    tenant_actor,
    tenant_scope,
)

PROMOTE_STUDENTS = "enrollment.promote_students"
WITHDRAW_STUDENT = "enrollment.withdraw_student"

FIRST_SESSION_START = date(2026, 9, 1)
FIRST_SESSION_END = date(2027, 7, 31)
SECOND_SESSION_START = date(2027, 9, 1)
SECOND_SESSION_END = date(2028, 7, 31)
ENROLLED_ON = date(2026, 9, 1)

Action = Callable[[Principal], None]


@dataclass(frozen=True, slots=True)
class Seed:
    school_id: UUID
    user: User
    membership: SchoolMembership
    student_id: UUID
    source_id: UUID
    second_session_id: UUID
    lower_class_id: UUID


def _principal(seed: Seed, codenames: tuple[str, ...]) -> Principal:
    return tenant_actor(
        seed.user,
        seed.school_id,
        frozenset(codenames),
        membership=seed.membership,
    )


def _seed() -> Seed:
    """Commit one school, one staff membership, two sessions, one class and one active placement."""
    school_id = uuid4()
    with transaction.atomic(), tenant_scope(school_id):
        School.objects.create(
            id=school_id,
            name=f"Concurrency {school_id}",
            slug=f"conc-{school_id}",
            status=School.Status.ACTIVE,
        )
        user = User.objects.create(email=f"race-{uuid4().hex}@example.com", password_hash=UNUSABLE)
        membership = SchoolMembership.objects.create(
            user=user,
            school_id=school_id,
            person_type=SchoolMembership.PersonType.STAFF,
            status=SchoolMembership.Status.ACTIVE,
        )
        first_session = AcademicSession.objects.create(
            school_id=school_id,
            name="2026/2027",
            starts_on=FIRST_SESSION_START,
            ends_on=FIRST_SESSION_END,
        )
        second_session = AcademicSession.objects.create(
            school_id=school_id,
            name="2027/2028",
            starts_on=SECOND_SESSION_START,
            ends_on=SECOND_SESSION_END,
        )
        lower = SchoolClass.objects.create(school_id=school_id, name="JSS 1", order_index=1)
        student = Student.objects.create(
            school_id=school_id,
            admission_number=f"ADM-{uuid4().hex[:8]}",
            first_name="Ada",
            last_name="Okafor",
            date_of_birth=date(2013, 5, 1),
        )
        source = Enrollment.objects.create(
            school_id=school_id,
            student=student,
            session=first_session,
            school_class=lower,
            status=Enrollment.Status.ACTIVE,
            enrolled_on=ENROLLED_ON,
        )
    return Seed(
        school_id=school_id,
        user=user,
        membership=membership,
        student_id=student.id,
        source_id=source.id,
        second_session_id=second_session.id,
        lower_class_id=lower.id,
    )


def _cleanup(seed: Seed) -> None:
    with transaction.atomic(), tenant_scope(seed.school_id):
        PromotionRecord.objects.filter(school_id=seed.school_id).delete()
        Enrollment.objects.filter(school_id=seed.school_id).delete()
        Student.objects.filter(school_id=seed.school_id).delete()
        SchoolClass.objects.filter(school_id=seed.school_id).delete()
        AcademicSession.objects.filter(school_id=seed.school_id).delete()
        SchoolMembership.objects.filter(school_id=seed.school_id).delete()
        School.objects.filter(id=seed.school_id).delete()
    User.objects.filter(id=seed.user.id).delete()


def _attempt(
    seed: Seed, codenames: tuple[str, ...], barrier: threading.Barrier, action: Action
) -> tuple[str, str]:
    """Run one transition in its own connection, released with the other contender by ``barrier``."""
    close_old_connections()
    try:
        with transaction.atomic(), tenant_scope(seed.school_id):
            barrier.wait(timeout=10)
            try:
                action(_principal(seed, codenames))
                return ("ok", "")
            except KernelError as exc:
                return (type(exc).__name__, str(exc))
    except BaseException as exc:  # the type name is the evidence
        return (type(exc).__name__, str(exc))
    finally:
        close_old_connections()


def _drive(
    seed: Seed,
    contenders: list[tuple[str, tuple[str, ...], Action]],
) -> dict[str, tuple[str, str]]:
    barrier = threading.Barrier(len(contenders))
    results: dict[str, tuple[str, str]] = {}
    lock = threading.Lock()

    def run(name: str, codenames: tuple[str, ...], action: Action) -> None:
        outcome = _attempt(seed, codenames, barrier, action)
        with lock:
            results[name] = outcome

    threads = [
        threading.Thread(target=run, args=(name, codenames, action))
        for name, codenames, action in contenders
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
        assert not thread.is_alive(), "a transition did not finish; the lock is not being released"
    return results


def _promote_action(seed: Seed) -> Action:
    def action(principal: Principal) -> None:
        services.promote_enrollments(
            principal,
            decisions=[
                services.PromotionDecision(
                    enrollment_id=seed.source_id,
                    outcome=Enrollment.Status.PROMOTED,
                    to_session_id=seed.second_session_id,
                    to_class_id=seed.lower_class_id,
                )
            ],
            now=NOW,
        )

    return action


def _withdraw_action(seed: Seed) -> Action:
    def action(principal: Principal) -> None:
        services.withdraw_student(
            principal, enrollment_id=seed.source_id, reason="family relocated", now=NOW
        )

    return action


def _read(seed: Seed) -> tuple[Enrollment, PromotionRecord | None, Enrollment | None, Student]:
    with transaction.atomic(), tenant_scope(seed.school_id):
        source = Enrollment.objects.get(id=seed.source_id)
        record = PromotionRecord.objects.filter(from_enrollment_id=seed.source_id).first()
        successor = Enrollment.objects.filter(
            student_id=seed.student_id, session_id=seed.second_session_id
        ).first()
        student = Student.objects.get(id=seed.student_id)
    return source, record, successor, student


def test_promotion_and_withdrawal_of_one_enrollment_serialize() -> None:
    """MEDIUM-1(A): a promotion and a withdrawal of the same source cannot both commit, and the
    forbidden combination (source withdrawn + promotion record + active successor) never occurs."""
    seed = _seed()
    try:
        results = _drive(
            seed,
            [
                ("promotion", (PROMOTE_STUDENTS,), _promote_action(seed)),
                ("withdrawal", (WITHDRAW_STUDENT,), _withdraw_action(seed)),
            ],
        )
        assert sorted(status for status, _ in results.values()).count("ok") == 1, results
        assert "IntegrityError" not in {status for status, _ in results.values()}

        source, record, successor, student = _read(seed)
        if source.status == Enrollment.Status.WITHDRAWN:
            assert record is None
            assert successor is None
            assert student.status == Student.Status.INACTIVE
        else:
            assert source.status == Enrollment.Status.PROMOTED
            assert record is not None
            assert successor is not None
            assert successor.status == Enrollment.Status.ACTIVE
            assert student.status == Student.Status.ACTIVE
        assert not (
            source.status == Enrollment.Status.WITHDRAWN
            and record is not None
            and successor is not None
        )
    finally:
        _cleanup(seed)


def test_two_competing_promotions_cannot_create_contradictory_successors() -> None:
    """MEDIUM-1(B): only one promotion of a source commits; there is exactly one successor and one
    record, and the loser is refused with a domain error rather than a driver exception."""
    seed = _seed()
    try:
        results = _drive(
            seed,
            [
                ("promotion_one", (PROMOTE_STUDENTS,), _promote_action(seed)),
                ("promotion_two", (PROMOTE_STUDENTS,), _promote_action(seed)),
            ],
        )
        assert sorted(status for status, _ in results.values()).count("ok") == 1, results
        assert "IntegrityError" not in {status for status, _ in results.values()}
        refused = [status for status, _ in results.values() if status != "ok"]
        assert refused == ["NotFoundError"], results

        source, record, successor, student = _read(seed)
        assert source.status == Enrollment.Status.PROMOTED
        assert record is not None
        assert successor is not None
        with transaction.atomic(), tenant_scope(seed.school_id):
            assert (
                Enrollment.objects.filter(
                    student_id=seed.student_id, session_id=seed.second_session_id
                ).count()
                == 1
            )
        assert student.status == Student.Status.ACTIVE
    finally:
        _cleanup(seed)


def test_retry_after_the_winning_transaction_is_refused_cleanly() -> None:
    """MEDIUM-1(C): once the winning promotion commits, retrying the same decision is a domain
    not-found, not a raw uniqueness IntegrityError escaping as a 500."""
    seed = _seed()
    try:
        principal = _principal(seed, (PROMOTE_STUDENTS,))
        with transaction.atomic(), tenant_scope(seed.school_id):
            services.promote_enrollments(
                principal,
                decisions=[
                    services.PromotionDecision(
                        enrollment_id=seed.source_id,
                        outcome=Enrollment.Status.PROMOTED,
                        to_session_id=seed.second_session_id,
                        to_class_id=seed.lower_class_id,
                    )
                ],
                now=NOW,
            )

        with transaction.atomic(), tenant_scope(seed.school_id):
            try:
                services.promote_enrollments(
                    principal,
                    decisions=[
                        services.PromotionDecision(
                            enrollment_id=seed.source_id,
                            outcome=Enrollment.Status.PROMOTED,
                            to_session_id=seed.second_session_id,
                            to_class_id=seed.lower_class_id,
                        )
                    ],
                    now=NOW,
                )
            except NotFoundError:
                pass
            else:  # pragma: no cover - the retry must be refused
                raise AssertionError("the retried promotion was not refused")

        source, record, successor, _ = _read(seed)
        assert source.status == Enrollment.Status.PROMOTED
        assert record is not None
        assert successor is not None
        with transaction.atomic(), tenant_scope(seed.school_id):
            assert PromotionRecord.objects.filter(from_enrollment_id=seed.source_id).count() == 1
    finally:
        _cleanup(seed)
