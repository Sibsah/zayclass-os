"""Tenant context and scoped managers.

TEN-003: a query through ``objects`` with no tenant bound raises rather than returning rows.
TEN-013: tenant context is cleared at request end, and a subsequent unbound query raises.
TEN-018: every cache key is tenant-prefixed.

Checkpoint 2 is DB-free. These assert application-layer binding behaviour; they make no claim
about PostgreSQL row-level security, which is Checkpoint 3 (see APPLICABILITY.md section 5).
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from django.test import Client

from platform_core.common.errors import UnboundTenantError
from platform_core.tenancy.context import (
    TenantContext,
    bind_tenant,
    cache_key,
    clear_tenant,
    current_tenant,
)
from platform_core.tenancy.models import Campus, TenantProbe


def test_scoped_manager_without_a_bound_tenant_raises() -> None:
    clear_tenant()
    with pytest.raises(UnboundTenantError):
        Campus.objects.all()


def test_scoped_manager_under_platform_context_raises() -> None:
    bind_tenant(TenantContext(school_id=None, is_platform=True))
    try:
        with pytest.raises(UnboundTenantError):
            TenantProbe.objects.all()
    finally:
        clear_tenant()


def test_scoped_manager_filters_to_the_bound_school() -> None:
    school_id = uuid4()
    bind_tenant(TenantContext(school_id=school_id))
    try:
        queryset = Campus.objects.all()
    finally:
        clear_tenant()
    assert queryset.model is Campus
    assert "school_id" in str(queryset.query)


def test_context_is_cleared_after_the_response() -> None:
    from django.http import HttpResponse
    from django.test import RequestFactory

    from platform_core.tenancy.middleware import TenantMiddleware

    middleware = TenantMiddleware(lambda request: HttpResponse())
    request = RequestFactory().get("/api/v1/meta")
    middleware.process_request(request)
    assert current_tenant() is not None
    middleware.process_response(request, HttpResponse())
    assert current_tenant() is None


def test_request_end_clears_context_through_the_middleware_chain() -> None:
    response = Client().get("/api/v1/meta")
    assert response.status_code == 200
    assert current_tenant() is None


def test_an_unbound_query_after_clear_raises() -> None:
    clear_tenant()
    with pytest.raises(UnboundTenantError):
        TenantProbe.objects.all()


def test_cache_key_is_tenant_prefixed() -> None:
    school_id = uuid4()
    assert cache_key("dashboard", school_id=school_id) == f"school:{school_id}:dashboard"


def test_the_same_logical_key_is_distinct_for_each_tenant() -> None:
    """TEN-018: the same logical key must not collide across tenants."""
    school_a, school_b = uuid4(), uuid4()
    key_a = cache_key("dashboard", school_id=school_a)
    key_b = cache_key("dashboard", school_id=school_b)
    assert key_a != key_b
    assert key_a == f"school:{school_a}:dashboard"
    assert key_b == f"school:{school_b}:dashboard"


def test_cache_key_uses_the_bound_tenant() -> None:
    school_id = uuid4()
    bind_tenant(TenantContext(school_id=school_id))
    try:
        assert cache_key("roster") == f"school:{school_id}:roster"
    finally:
        clear_tenant()


def test_cache_key_without_a_tenant_raises() -> None:
    clear_tenant()
    with pytest.raises(UnboundTenantError):
        cache_key("roster")
