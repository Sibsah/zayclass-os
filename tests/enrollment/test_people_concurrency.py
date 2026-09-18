"""Real-PostgreSQL concurrency evidence for the single primary guardian contact (MEDIUM-1).

The one-primary-per-student rule is a partial unique index
(``guardian_relationship_one_primary_per_student``), not application-time bookkeeping. A race between
two staff members each promoting a different guardian to primary contact can only be proven against the
real index: the loser must be refused with a domain ``ConflictError`` (mapped to 409) and must never
surface as a raw ``IntegrityError`` escaping as a 500.

Each case seeds *committed* rows, then drives the real ``link_guardian`` service from two threads, each
with its own connection, its own tenant binding and its own principal, released together by a barrier.
The committed rows are removed in ``finally`` because they are visible to the whole database, unlike the
transaction-rolled-back ``django_tx`` suites.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from uuid import UUID, uuid4

from django.db import close_old_connections, transaction  # type: ignore[import-untyped]

from domains.enrollment import services
from domains.enrollment.models import Guardian, GuardianRelationship, Student
from platform_core.authorization.policies import Principal
from platform_core.common.errors import KernelError
from platform_core.identity.models import SchoolMembership, User
from platform_core.tenancy.models import School
from tests.organization.support import NOW, UNUSABLE, tenant_actor, tenant_scope

MANAGE_RELATIONSHIP = "enrollment.manage_guardian_relationship"

Action = Callable[[Principal], None]


@dataclass(frozen=True, slots=True)
class Seed:
    school_id: UUID
    user: User
    membership: SchoolMembership
    student_id: UUID
    guardian_ids: tuple[UUID, UUID]


def _seed() -> Seed:
    """Commit one school, one staff membership, one student and two guardians."""
    school_id = uuid4()
    with transaction.atomic(), tenant_scope(school_id):
        School.objects.create(
            id=school_id,
            name=f"Primary race {school_id}",
            slug=f"primary-{school_id}",
            status=School.Status.ACTIVE,
        )
        user = User.objects.create(email=f"race-{uuid4().hex}@example.com", password_hash=UNUSABLE)
        membership = SchoolMembership.objects.create(
            user=user,
            school_id=school_id,
            person_type=SchoolMembership.PersonType.STAFF,
            status=SchoolMembership.Status.ACTIVE,
        )
        student = Student.objects.create(
            school_id=school_id,
            admission_number=f"ADM-{uuid4().hex[:8]}",
            first_name="Ada",
            last_name="Okafor",
            date_of_birth=date(2013, 5, 1),
        )
        first = Guardian.objects.create(school_id=school_id, full_name="First Guardian")
        second = Guardian.objects.create(school_id=school_id, full_name="Second Guardian")
    return Seed(
        school_id=school_id,
        user=user,
        membership=membership,
        student_id=student.id,
        guardian_ids=(first.id, second.id),
    )


def _cleanup(seed: Seed) -> None:
    with transaction.atomic(), tenant_scope(seed.school_id):
        GuardianRelationship.objects.filter(school_id=seed.school_id).delete()
        Guardian.objects.filter(school_id=seed.school_id).delete()
        Student.objects.filter(school_id=seed.school_id).delete()
        SchoolMembership.objects.filter(school_id=seed.school_id).delete()
        School.objects.filter(id=seed.school_id).delete()
    User.objects.filter(id=seed.user.id).delete()


def _attempt(seed: Seed, barrier: threading.Barrier, guardian_id: UUID) -> tuple[str, str]:
    """Promote one guardian to primary contact in its own connection, released by ``barrier``."""
    close_old_connections()
    try:
        with transaction.atomic(), tenant_scope(seed.school_id):
            barrier.wait(timeout=10)
            principal = tenant_actor(
                seed.user,
                seed.school_id,
                frozenset({MANAGE_RELATIONSHIP}),
                membership=seed.membership,
            )
            try:
                services.link_guardian(
                    principal,
                    student_id=seed.student_id,
                    guardian_id=guardian_id,
                    relationship="Parent",
                    reason="primary contact for pickups",
                    is_primary_contact=True,
                    now=NOW,
                )
                return ("ok", "")
            except KernelError as exc:
                return (type(exc).__name__, str(exc))
    except BaseException as exc:  # the type name is the evidence
        return (type(exc).__name__, str(exc))
    finally:
        close_old_connections()


def test_competing_primary_contacts_cannot_both_commit() -> None:
    """Only one of two simultaneous primary-contact promotions commits; the loser is a domain conflict.

    The single active primary is the database partial index under test, and it must be enforced without
    the application having to lock the student first.
    """
    seed = _seed()
    try:
        barrier = threading.Barrier(2)
        results: dict[str, tuple[str, str]] = {}
        lock = threading.Lock()

        def run(label: str, guardian_id: UUID) -> None:
            outcome = _attempt(seed, barrier, guardian_id)
            with lock:
                results[label] = outcome

        threads = [
            threading.Thread(target=run, args=(label, guardian_id))
            for label, guardian_id in zip(("first", "second"), seed.guardian_ids, strict=True)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
            assert not thread.is_alive(), "a contender did not finish; the index is not releasing"

        statuses = sorted(status for status, _ in results.values())
        assert statuses.count("ok") == 1, results
        assert "IntegrityError" not in statuses, results
        assert set(statuses) == {"ConflictError", "ok"}, results

        with transaction.atomic(), tenant_scope(seed.school_id):
            primaries = GuardianRelationship.objects.filter(
                student_id=seed.student_id,
                is_primary_contact=True,
                is_active=True,
            )
            assert primaries.count() == 1
    finally:
        _cleanup(seed)
