"""Integrity evidence for the attendance domain's correction path.

    INT-023  - correcting an attendance record preserves the prior value and its actor.

`tests/attendance/` covers a single correction behaviourally. This module is the stage-5 integrity
evidence the applicability map declares for `INT-023`, and it proves the property the obligation is
actually about: the record is append-only history. A first correction and then a second leave *both*
prior states, both actors and both reasons readable, and the live record advances without any stored
history being overwritten. A second, source-level test then asserts that no service rewrites or deletes
a stored correction, with a hostile control so the passing verdict is an assertion that can fail.

The behavioural test runs against real PostgreSQL, where the row-level-secured tables and the service's
own writes are the thing under inspection rather than a mock.
"""

from __future__ import annotations

import ast
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

from domains.attendance import services
from domains.attendance.models import AttendanceCorrection, AttendanceRecord
from tests.attendance.support import (
    attendance_actor,
    seed_class,
    seed_placed_student,
    seed_session,
)
from tests.organization.support import NOW, make_school, tenant_scope

EDIT = "attendance.edit_student_attendance"
MARK = "attendance.mark_student_attendance"
VIEW = "attendance.view_student_attendance"

_SERVICES_PATH = Path(__file__).resolve().parents[2] / "domains" / "attendance" / "services.py"
_HISTORY_MUTATIONS = ("update", "delete", "bulk_update", "save")


def _one_student() -> tuple[object, object]:
    school = make_school(f"att-int-{uuid4().hex[:8]}")
    session = seed_session(school.id)
    school_class = seed_class(school.id)
    student, _enrollment = seed_placed_student(school.id, session, school_class)
    return school, student


def _history(record_id: object) -> list[AttendanceCorrection]:
    return list(
        AttendanceCorrection.objects.filter(record_id=record_id).order_by("corrected_at", "id")
    )


def test_successive_corrections_preserve_every_prior_state_and_actor(django_tx: None) -> None:
    """INT-023: correcting twice keeps both predecessors and both actors; nothing is erased."""
    school, student = _one_student()
    actor = attendance_actor(school.id, (MARK, VIEW, EDIT))
    with tenant_scope(school.id):
        marked = services.mark_manual(actor, student_id=student.id, state_code="present", now=NOW)
        services.correct_attendance(
            actor,
            record_id=marked.record_id,
            state_code="absent",
            reason="Left early, confirmed by the class teacher",
            now=NOW,
        )
        services.correct_attendance(
            actor,
            record_id=marked.record_id,
            state_code="late",
            reason="Arrived before the register closed, confirmed at the gate",
            now=NOW + timedelta(seconds=1),
        )
        history = _history(marked.record_id)
        assert [entry.previous_state.code for entry in history] == ["present", "absent"]
        assert [entry.new_state.code for entry in history] == ["absent", "late"]
        assert all(entry.actor_id == actor.user.id for entry in history)
        assert [entry.reason for entry in history] == [
            "Left early, confirmed by the class teacher",
            "Arrived before the register closed, confirmed at the gate",
        ]
        assert AttendanceRecord.objects.get(id=marked.record_id).state.code == "late"


def _root_names(node: ast.AST) -> set[str]:
    """The bare names a call/attribute chain is built from, e.g. the ``AttendanceCorrection`` in
    ``AttendanceCorrection.objects.filter(...).delete()``."""
    names: set[str] = set()
    current: ast.AST | None = node
    while current is not None:
        if isinstance(current, ast.Name):
            names.add(current.id)
            break
        if isinstance(current, ast.Attribute):
            current = current.value
            continue
        if isinstance(current, ast.Call):
            current = current.func
            continue
        if isinstance(current, ast.Subscript):
            current = current.value
            continue
        break
    return names


def _history_mutation_calls(source: str) -> list[str]:
    """Service calls that mutate a stored correction rather than appending a new one."""
    findings: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Attribute) or node.attr not in _HISTORY_MUTATIONS:
            continue
        if "AttendanceCorrection" in _root_names(node.value):
            findings.append(node.attr)
    return findings


def test_no_service_rewrites_or_deletes_a_stored_correction() -> None:
    """INT-023: the correction path appends; it never mutates or removes stored history."""
    source = _SERVICES_PATH.read_text(encoding="utf-8")
    assert "AttendanceCorrection.objects.create(" in source
    assert _history_mutation_calls(source) == []


def test_the_rewrite_analyst_flags_a_mutating_service() -> None:
    """INT-023: a hostile source that deletes stored history is reported, so the verdict can fail."""
    hostile = "AttendanceCorrection.objects.filter(id=x).delete()\n"
    assert _history_mutation_calls(hostile) == ["delete"]
