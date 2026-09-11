"""List-detail parity for the session collection.

PRM-016: every id the collection endpoint returns is admitted by the detail predicate.
PRM-017: no object appears in the collection whose detail route would deny it, including objects
belonging to another principal.
PRM-018: the collection length (the only count the endpoint exposes) obeys the same policy as the
collection itself, so a summary cannot leak a row the listing would hide.

TEN-004: the test seeds membership rows by binding the tenant, which is the RLS toggle the isolation
suite is permitted to use.
"""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

import pytest
from django.test import Client, override_settings

from platform_core.common.errors import NotFoundError
from platform_core.identity import authentication as auth
from platform_core.identity import session_services
from platform_core.identity.models import SchoolMembership, User
from platform_core.identity.rate_limits import InMemoryRateLimiter
from platform_core.tenancy.models import School
from platform_core.tenancy.rls import apply_rls, clear_rls

_GOOD = "corr" + "ect-horse-battery"
_ALLOWED = ["testserver"]


@pytest.fixture(autouse=True)
def _isolated(monkeypatch: pytest.MonkeyPatch) -> Any:
    fresh = InMemoryRateLimiter()
    monkeypatch.setattr("api.v1.endpoints.auth.default_rate_limiter", lambda: fresh)
    with override_settings(ALLOWED_HOSTS=_ALLOWED):
        yield


def _school() -> School:
    return School.objects.create(name="School", slug="testserver", status=School.Status.ACTIVE)


def _user(email: str) -> User:
    return User.objects.create(email=email, password_hash=auth.hash_password(_GOOD))


def _member(user: User, school: School) -> None:
    apply_rls(school.id)
    try:
        SchoolMembership.objects.create(
            user=user,
            school=school,
            person_type=SchoolMembership.PersonType.STAFF,
            status=SchoolMembership.Status.ACTIVE,
        )
    finally:
        clear_rls()


def _extra_session(user: User, school: School, label: str) -> Any:
    session, _ = auth.build_tenant_session(
        user=user,
        school_id=school.id,
        now=auth.utcnow(),
        ttl=timedelta(hours=1),
        device_label=label,
    )
    session.save()
    return session


def _login(client: Client, email: str) -> Any:
    return client.post(
        "/api/v1/auth/login",
        data=json.dumps({"email": email, "password": _GOOD}),
        content_type="application/json",
        SERVER_NAME="testserver",
    )


def test_the_collection_returns_only_the_callers_sessions(django_tx: None) -> None:
    """PRM-016/PRM-017: another principal's session never enters the caller's collection."""
    school = _school()
    caller = _user("caller@example.com")
    other = _user("other@example.com")
    _member(caller, school)
    _member(other, school)
    mine = _extra_session(caller, school, "Caller laptop")
    theirs = _extra_session(other, school, "Other laptop")
    client = Client()
    assert _login(client, "caller@example.com").status_code == 200

    listing = client.get("/api/v1/auth/sessions")
    assert listing.status_code == 200
    ids = {row["id"] for row in listing.json()["sessions"]}

    assert str(mine.id) in ids
    assert str(theirs.id) not in ids

    for row in listing.json()["sessions"]:
        assert str(session_services.own_session(caller, row["id"]).id) == row["id"]
    with pytest.raises(NotFoundError):
        session_services.own_session(caller, theirs.id)


def test_the_collection_count_matches_the_policy_governed_rows(django_tx: None) -> None:
    """PRM-018: the number of rows returned equals the rows the same policy admits."""
    school = _school()
    caller = _user("caller@example.com")
    other = _user("other@example.com")
    _member(caller, school)
    _member(other, school)
    _extra_session(caller, school, "Caller laptop")
    _extra_session(caller, school, "Caller phone")
    _extra_session(other, school, "Other laptop")
    client = Client()
    assert _login(client, "caller@example.com").status_code == 200

    listing = client.get("/api/v1/auth/sessions")
    assert listing.status_code == 200
    returned = listing.json()["sessions"]

    governed = session_services.inventory_for(caller)
    assert len(returned) == len(governed)
    assert {row["id"] for row in returned} == {str(row.id) for row in governed}
    assert all(row.user_id == caller.id for row in governed)
