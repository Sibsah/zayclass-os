"""Test-only URLconf for the request-boundary RLS suite.

The suite drives `TenantMiddleware.__call__`, which classifies a route by resolving its view name.
The real tenant plane currently exposes only the tenant-optional `/api/v1/meta` route, so this
module supplies one tenant-required route under the `/api/v1/` prefix. It is never installed by the
application; the tests select it with `override_settings(ROOT_URLCONF=...)`.
"""

from __future__ import annotations

from django.http import HttpRequest, HttpResponse  # type: ignore[import-untyped]
from django.urls import path  # type: ignore[import-untyped]


def boundary_probe(request: HttpRequest) -> HttpResponse:
    return HttpResponse("ok")


urlpatterns = [
    path("api/v1/_boundary", boundary_probe, name="rls-boundary-probe"),
]
