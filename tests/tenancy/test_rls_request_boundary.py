"""Real-PostgreSQL proof that the tenant RLS binding lives inside the request transaction.

`TenantMiddleware.__call__` opens one transaction for a tenant-required route and applies
``SET LOCAL app.current_school_id`` inside it. This suite drives the middleware with a downstream
handler that runs raw SQL on the runtime application role, so the assertions are made against the
policies the migrations created and the same connection Django serves the request on - not a mock.

Covered here:

- A request bound to School A returns only School A rows.
- A later request bound to School B, on the reused connection, returns only School B rows.
- A platform or tenant-optional request that follows inherits no tenant and sees no rows.
- An exception inside a request rolls the transaction back, so the next request inherits nothing.
- The handler's queries execute while ``current_setting('app.current_school_id')`` names the school.
- A tenant-required route with no resolvable tenant is still refused before the handler runs, and
  leaves no setting behind.

TEN-004: with application scoping out of the picture (raw SQL, no ORM predicate) RLS alone confines
the read. TEN-012: a later request on the reused connection cannot see the previous tenant's rows.
SEC-001: School A cannot access School B.

This is the Prompt-4 foundation correction that makes the accepted transaction-scoped `SET LOCAL`
design (`docs/architecture/03-TENANCY.md` section 6) real under `ATOMIC_REQUESTS = False`.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from uuid import UUID

import pytest
from django.db import connection  # type: ignore[import-untyped]
from django.http import HttpRequest, HttpResponse  # type: ignore[import-untyped]
from django.test import RequestFactory, override_settings

from platform_core.common.errors import UnauthorizedError
from platform_core.tenancy.middleware import TenantMiddleware
from platform_core.tenancy.rls import current_rls_school
from tests.conftest import TwoSchools

BOUNDARY_PATH = "/api/v1/_boundary"
PLATFORM_PATH = "/platform-api/v1/meta"
OPTIONAL_PATH = "/api/v1/meta"

BOUNDARY_URLS = "tests.tenancy._boundary_urls"

Handler = Callable[[HttpRequest], HttpResponse]


def _labels(labels: tuple[str, str]) -> list[str]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT label FROM tenant_probe WHERE label = ANY(%s) ORDER BY label", [list(labels)]
        )
        return [row[0] for row in cursor.fetchall()]


def _recording_handler(labels: tuple[str, str], sink: list[Any]) -> Handler:
    """A handler that records the active RLS setting and the rows it can see."""

    def handle(request: HttpRequest) -> HttpResponse:
        sink.append(("setting", current_rls_school()))
        sink.append(("rows", _labels(labels)))
        return HttpResponse("ok")

    return handle


def _raising_handler(labels: tuple[str, str]) -> Handler:
    def handle(request: HttpRequest) -> HttpResponse:
        _labels(labels)
        raise RuntimeError("handler blew up mid-request")

    return handle


def _request(path: str, school_id: UUID | None) -> HttpRequest:
    request = RequestFactory().get(path)
    if school_id is not None:
        request.active_school_id = school_id
        request.membership_school_ids = {school_id}
    return request


def _dispatch(path: str, school_id: UUID | None, handler: Handler) -> HttpResponse:
    with override_settings(ROOT_URLCONF=BOUNDARY_URLS, TENANT_OPTIONAL_ROUTE_NAMES=frozenset()):
        middleware = TenantMiddleware(get_response=handler)
        return middleware(_request(path, school_id))


def _assert_reuse_isolated(first: list[Any], second: list[Any], seed: TwoSchools) -> None:
    assert first[1] == ("rows", [seed.label_a])
    assert second[1] == ("rows", [seed.label_b])
    assert second[0] == ("setting", str(seed.school_b))


def test_a_tenant_request_sees_only_its_own_school(committed_two_schools: TwoSchools) -> None:
    seed = committed_two_schools
    labels = (seed.label_a, seed.label_b)
    sink: list[Any] = []
    _dispatch(BOUNDARY_PATH, seed.school_a, _recording_handler(labels, sink))
    assert sink[0] == ("setting", str(seed.school_a))
    assert sink[1] == ("rows", [seed.label_a])


def test_a_reused_connection_does_not_carry_the_previous_tenant(
    committed_two_schools: TwoSchools,
) -> None:
    seed = committed_two_schools
    labels = (seed.label_a, seed.label_b)
    first: list[Any] = []
    second: list[Any] = []
    _dispatch(BOUNDARY_PATH, seed.school_a, _recording_handler(labels, first))
    _dispatch(BOUNDARY_PATH, seed.school_b, _recording_handler(labels, second))
    _assert_reuse_isolated(first, second, seed)


def test_a_platform_request_after_a_tenant_request_inherits_nothing(
    committed_two_schools: TwoSchools,
) -> None:
    seed = committed_two_schools
    labels = (seed.label_a, seed.label_b)
    before: list[Any] = []
    after: list[Any] = []
    _dispatch(BOUNDARY_PATH, seed.school_a, _recording_handler(labels, before))
    _dispatch(PLATFORM_PATH, None, _recording_handler(labels, after))
    assert before[1] == ("rows", [seed.label_a])
    assert after[0] == ("setting", None)
    assert after[1] == ("rows", [])


def test_a_tenant_optional_request_inherits_nothing(committed_two_schools: TwoSchools) -> None:
    seed = committed_two_schools
    labels = (seed.label_a, seed.label_b)
    sink: list[Any] = []
    _dispatch(OPTIONAL_PATH, seed.school_a, _recording_handler(labels, sink))
    assert sink[0] == ("setting", None)
    assert sink[1] == ("rows", [])


def test_an_exception_rolls_back_and_leaves_nothing_for_the_next_request(
    committed_two_schools: TwoSchools,
) -> None:
    seed = committed_two_schools
    labels = (seed.label_a, seed.label_b)
    with pytest.raises(RuntimeError, match="blew up"):
        _dispatch(BOUNDARY_PATH, seed.school_a, _raising_handler(labels))
    assert current_rls_school() is None, "the setting survived a rolled-back request"
    after: list[Any] = []
    _dispatch(PLATFORM_PATH, None, _recording_handler(labels, after))
    assert after[0] == ("setting", None)
    assert after[1] == ("rows", [])


def test_the_handler_runs_with_the_setting_already_bound(
    committed_two_schools: TwoSchools,
) -> None:
    seed = committed_two_schools
    observed: list[str | None] = []

    def handle(request: HttpRequest) -> HttpResponse:
        observed.append(current_rls_school())
        return HttpResponse("ok")

    _dispatch(BOUNDARY_PATH, seed.school_a, handle)
    assert observed == [str(seed.school_a)]


def test_a_required_route_without_a_tenant_is_refused_and_leaves_no_setting(
    committed_two_schools: TwoSchools,
) -> None:
    called: list[bool] = []

    def handle(request: HttpRequest) -> HttpResponse:
        called.append(True)
        return HttpResponse("ok")

    with pytest.raises(UnauthorizedError):
        _dispatch(BOUNDARY_PATH, None, handle)
    assert called == [], "the protected handler must not run without a resolved tenant"
    assert current_rls_school() is None
