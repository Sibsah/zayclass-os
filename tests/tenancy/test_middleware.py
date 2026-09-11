"""Tenant middleware classification and fail-closed binding.

TEN-009: a tenant identifier in the request cannot override the bound tenant.
TEN-010: a host resolving to School A with a session holding membership only at School B is
rejected, not reconciled.
TEN-013: tenant context is cleared at request end.

Checkpoint 2 is DB-free. Host resolution is stubbed at its database boundary; these tests prove
middleware behaviour, not PostgreSQL isolation (APPLICABILITY.md section 5).
"""

from __future__ import annotations

from unittest import mock
from uuid import uuid4

import pytest
from django.http import HttpResponse
from django.test import RequestFactory, override_settings

from platform_core.common.errors import NotFoundError, UnauthorizedError
from platform_core.tenancy.middleware import TenantMiddleware
from platform_core.tenancy.resolution import resolve_tenant


def _middleware(get_response=None):
    return TenantMiddleware(get_response or (lambda request: HttpResponse()))


@override_settings(TENANT_OPTIONAL_ROUTE_NAMES=frozenset())
def test_a_route_off_the_allowlist_is_tenant_required() -> None:
    assert _middleware()._classify(RequestFactory().get("/api/v1/meta")) == "required"


def test_the_allowlist_is_the_only_opt_out() -> None:
    assert _middleware()._classify(RequestFactory().get("/api/v1/meta")) == "optional"


def test_an_unregistered_api_path_is_left_to_djangos_404() -> None:
    assert _middleware()._classify(RequestFactory().get("/api/v1/missing")) is None


@override_settings(TENANT_OPTIONAL_ROUTE_NAMES=frozenset())
def test_required_route_without_a_tenant_is_refused_before_the_handler() -> None:
    called: list[bool] = []

    def handler(request):
        called.append(True)
        return HttpResponse()

    with (
        mock.patch("platform_core.tenancy.resolution.resolve_school_from_host", return_value=None),
        pytest.raises(UnauthorizedError),
    ):
        _middleware(handler)(RequestFactory().get("/api/v1/meta"))
    assert called == [], "the protected handler must not run after tenant resolution fails"


@override_settings(TENANT_OPTIONAL_ROUTE_NAMES=frozenset())
def test_the_platform_plane_never_acquires_tenant_standing() -> None:
    request = RequestFactory().get("/platform-api/v1/meta")
    _middleware()._bind_platform(request)
    assert request.tenant.is_platform is True
    assert request.tenant.school_id is None


@override_settings(TENANT_OPTIONAL_ROUTE_NAMES=frozenset())
def test_client_supplied_tenant_identifiers_cannot_override_the_bound_tenant() -> None:
    bound = uuid4()
    attacker = uuid4()
    request = RequestFactory().get(
        "/api/v1/meta", {"school_id": str(attacker), "tenant": str(attacker)}
    )
    request.META["HTTP_X_SCHOOL_ID"] = str(attacker)
    request.active_school_id = bound
    request.membership_school_ids = {bound}
    middleware = _middleware()
    with (
        mock.patch("platform_core.tenancy.resolution.resolve_school_from_host", return_value=None),
        mock.patch("platform_core.tenancy.middleware.apply_rls") as apply_rls,
        mock.patch("platform_core.tenancy.middleware.clear_rls"),
    ):
        middleware.process_request(request)
        assert request.tenant.school_id == bound
        apply_rls.assert_called_once_with(bound)
        middleware.process_response(request, HttpResponse())


@override_settings(TENANT_OPTIONAL_ROUTE_NAMES=frozenset())
def test_host_school_with_membership_only_elsewhere_is_rejected() -> None:
    from platform_core.tenancy.models import School

    host_school = School(id=uuid4(), name="School A", slug="school-a")
    other = uuid4()
    with (
        mock.patch(
            "platform_core.tenancy.resolution.resolve_school_from_host", return_value=host_school
        ),
        pytest.raises(NotFoundError),
    ):
        resolve_tenant(
            host="school-a.example.com",
            active_school_id=None,
            membership_school_ids={other},
            is_platform=False,
        )


@override_settings(TENANT_OPTIONAL_ROUTE_NAMES=frozenset())
def test_a_host_and_active_school_disagreement_is_rejected_not_reconciled() -> None:
    from platform_core.tenancy.models import School

    host_school = School(id=uuid4(), name="School A", slug="school-a")
    active = uuid4()
    with (
        mock.patch(
            "platform_core.tenancy.resolution.resolve_school_from_host", return_value=host_school
        ),
        pytest.raises(NotFoundError),
    ):
        resolve_tenant(
            host="school-a.example.com",
            active_school_id=active,
            membership_school_ids={host_school.id, active},
            is_platform=False,
        )


def test_resolution_returns_the_membership_school_when_the_host_is_silent() -> None:
    school_id = uuid4()
    with mock.patch("platform_core.tenancy.resolution.resolve_school_from_host", return_value=None):
        context = resolve_tenant(
            host="localhost",
            active_school_id=school_id,
            membership_school_ids={school_id},
            is_platform=False,
        )
    assert context.school_id == school_id
    assert context.is_platform is False
