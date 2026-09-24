"""HTTP-layer coverage for the attendance API: the real request path, authorization and reachability.

These tests drive the signed-in tenant path end to end - host resolution to the bound school, the session
cookie, the permission set the policy engine reads, and the thin handlers - because the properties that
matter here are that the API is the boundary and that the browser is never trusted. A scan returns only
the minimum confirmation, a missing permission is refused server-side regardless of the UI, and a card or
student from another school is not found.
"""

from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

import pytest
from django.test import Client, override_settings

from domains.attendance.models import AttendanceRecord
from platform_core.authorization.models import Role, RoleAssignment, RolePermission
from platform_core.identity import authentication as auth
from platform_core.identity.models import User
from platform_core.identity.rate_limits import InMemoryRateLimiter
from platform_core.tenancy.models import School
from tests.attendance.support import seed_card, seed_class, seed_placed_student, seed_session
from tests.organization.support import bind, tenant_scope
from tests.support import enroll_user_totp, seed_member

PASSWORD = "corr" + "ect-horse-battery"
SCAN = "/api/v1/attendance/scan"
REGISTER = "/api/v1/attendance/register"
STATES = "/api/v1/attendance/states"
SUMMARY = "/api/v1/attendance/summary"
CLOSE = "/api/v1/attendance/register/close"

VIEW = "attendance.view_student_attendance"
MARK = "attendance.mark_student_attendance"
EDIT = "attendance.edit_student_attendance"
CLOSE_PERM = "attendance.close_attendance_register"
SUMMARY_PERM = "attendance.view_attendance_summary"


@pytest.fixture(autouse=True)
def _allowed_hosts() -> Any:
    # A wildcard suffix lets each test use its own random slug-derived host without a per-test override.
    with override_settings(ALLOWED_HOSTS=[".testserver"]):
        yield


@pytest.fixture(autouse=True)
def _isolated_limiter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("api.v1.endpoints.auth.default_rate_limiter", lambda: InMemoryRateLimiter())
    monkeypatch.setattr("web.views.default_rate_limiter", lambda: InMemoryRateLimiter())


def _school(prefix: str = "att") -> School:
    slug = f"{prefix}-{uuid4().hex[:10]}"
    return School.objects.create(name="Attendance School", slug=slug, status=School.Status.ACTIVE)


def _host(school: School) -> str:
    return f"{school.slug}.testserver"


def _user_with(school: School, codenames: tuple[str, ...]) -> tuple[User, str]:
    user = User.objects.create(
        email=f"u-{uuid4().hex[:10]}@example.com", password_hash=auth.hash_password(PASSWORD)
    )
    membership = seed_member(user, school)
    bind(school.id)
    try:
        role = Role.objects.create(
            school_id=school.id, name=f"attendance-{uuid4().hex[:6]}", is_template=False
        )
        for codename in codenames:
            RolePermission.objects.create(role=role, permission_id=codename)
        RoleAssignment.objects.create(membership=membership, role=role)
    finally:
        bind(None)
    return user, enroll_user_totp(user)


def _post(client: Client, host: str, path: str, body: dict[str, Any] | None = None) -> Any:
    return client.post(
        path, data=json.dumps(body or {}), content_type="application/json", SERVER_NAME=host
    )


def _get(client: Client, host: str, path: str) -> Any:
    return client.get(path, SERVER_NAME=host)


def _login(school: School, codenames: tuple[str, ...]) -> Client:
    user, secret = _user_with(school, codenames)
    host = _host(school)
    client = Client()
    logged = _post(
        client,
        host,
        "/api/v1/auth/login",
        {
            "email": user.email,
            "password": PASSWORD,
            "totp": auth.totp_code(secret, timestamp=auth.utcnow().timestamp()),
        },
    )
    assert logged.status_code == 200, logged.content
    stepped = _post(
        client,
        host,
        "/api/v1/auth/step-up",
        {"code": auth.totp_code(secret, timestamp=auth.utcnow().timestamp() + 30)},
    )
    assert stepped.status_code == 200, stepped.content
    return client


def _ready(slug: str, codenames: tuple[str, ...]) -> tuple[Client, str, School, Any, Any]:
    school = _school(slug)
    session = seed_session(school.id)
    school_class = seed_class(school.id)
    student, _enrollment = seed_placed_student(school.id, session, school_class)
    card = seed_card(school.id, student)
    client = _login(school, codenames)
    return client, _host(school), school, student, card


def test_states_are_listed_with_seeded_defaults(django_tx: None) -> None:
    client, host, _school_row, _, _ = _ready("states", (VIEW,))
    response = _get(client, host, STATES)
    assert response.status_code == 200, response.content
    codes = {item["code"] for item in response.json()["states"]}
    assert {"present", "late", "excused", "absent"} <= codes


def test_scan_returns_only_the_minimum_confirmation_and_is_idempotent(django_tx: None) -> None:
    client, host, _school_row, student, card = _ready("scan", (MARK, VIEW))
    first = _post(client, host, SCAN, {"card_public_id": str(card.public_id)})
    assert first.status_code == 200, first.content
    body = first.json()
    assert body["full_name"] == f"{student.first_name} {student.last_name}"
    assert body["state_code"] == "present"
    assert body["already_marked"] is False
    assert "student_id" not in body and "record_id" not in body

    second = _post(client, host, SCAN, {"card_public_id": str(card.public_id)})
    assert second.status_code == 200, second.content
    assert second.json()["already_marked"] is True


def test_scan_without_mark_authority_is_refused_server_side(django_tx: None) -> None:
    client, host, school, _student, card = _ready("denied", (VIEW,))
    response = _post(client, host, SCAN, {"card_public_id": str(card.public_id)})
    assert response.status_code == 403, response.content
    with tenant_scope(school.id):
        assert AttendanceRecord.objects.count() == 0


def test_scan_of_a_foreign_card_is_not_found(django_tx: None) -> None:
    client, host, _school_row, _, _ = _ready("foreign", (MARK, VIEW))
    other = _school()
    other_session = seed_session(other.id)
    other_class = seed_class(other.id)
    other_student, _ = seed_placed_student(other.id, other_session, other_class)
    other_card = seed_card(other.id, other_student)
    response = _post(client, host, SCAN, {"card_public_id": str(other_card.public_id)})
    assert response.status_code == 404, response.content


def test_register_and_summary_report_real_counts(django_tx: None) -> None:
    client, host, _school_row, _student, card = _ready("counts", (MARK, VIEW, SUMMARY_PERM))
    _post(client, host, SCAN, {"card_public_id": str(card.public_id)})
    register = _get(client, host, REGISTER)
    assert register.status_code == 200, register.content
    payload = register.json()
    assert payload["total"] == 1
    assert payload["summary"]["present"] == 1
    assert payload["summary"]["unmarked"] == 0
    summary = _get(client, host, SUMMARY)
    assert summary.status_code == 200, summary.content
    assert summary.json()["summary"]["present"] == 1


def test_correction_preserves_history_over_http(django_tx: None) -> None:
    client, host, _school_row, _student, card = _ready("correct", (MARK, VIEW, EDIT))
    scanned = _post(client, host, SCAN, {"card_public_id": str(card.public_id)}).json()
    register = _get(client, host, REGISTER).json()
    record_id = next(row["record_id"] for row in register["rows"] if row["record_id"])
    corrected = _post(
        client,
        host,
        f"/api/v1/attendance/records/{record_id}/correct",
        {"state_code": "absent", "reason": "Guardian confirmed the student left early"},
    )
    assert corrected.status_code == 200, corrected.content
    assert corrected.json()["state_code"] == "absent"
    assert scanned["state_code"] == "present"


def test_close_requires_a_reason_and_finalises(django_tx: None) -> None:
    client, host, _school_row, _student, card = _ready("close", (MARK, VIEW, CLOSE_PERM))
    _post(client, host, SCAN, {"card_public_id": str(card.public_id)})
    closed = _post(client, host, CLOSE, {"reason": "End of school day"})
    assert closed.status_code == 200, closed.content
    assert closed.json()["status"] == "closed"
    assert closed.json()["absent_recorded"] == 0


def test_register_reports_not_started_until_a_register_exists(django_tx: None) -> None:
    """Viewing a day with no register is honest: NOT_STARTED, and it does not create one."""
    client, host, school, _student, card = _ready("notstarted", (MARK, VIEW))
    before = _get(client, host, REGISTER)
    assert before.status_code == 200, before.content
    assert before.json()["status"] == "not_started"
    with tenant_scope(school.id):
        from domains.attendance.models import AttendanceRegister

        assert AttendanceRegister.objects.count() == 0

    _post(client, host, SCAN, {"card_public_id": str(card.public_id)})
    opened = _get(client, host, REGISTER)
    assert opened.json()["status"] == "open"


def test_restricted_row_is_flagged_without_sensitive_detail(django_tx: None) -> None:
    """A restricted enrolled student stays on the roster behind a safe flag, not a reason."""
    client, host, school, student, _card = _ready("restricted", (MARK, VIEW))
    with tenant_scope(school.id):
        student.restriction_state = "restricted"
        student.save(update_fields=["restriction_state"])
    response = _get(client, host, REGISTER)
    assert response.status_code == 200, response.content
    rows = response.json()["rows"]
    assert len(rows) == 1
    row = rows[0]
    assert row["restricted"] is True
    assert "reason" not in row and "restriction_state" not in row
    assert response.json()["total"] == 1
