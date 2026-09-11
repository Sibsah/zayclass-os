"""Root URL configuration. Health is unversioned; APIs are versioned by plane."""

from __future__ import annotations

from django.urls import include, path  # type: ignore[import-untyped]

from api.platform.api import platform_api
from api.v1.api import tenant_api
from config.health import liveness, readiness

urlpatterns = [
    path("health/live", liveness, name="health-live"),
    path("health/ready", readiness, name="health-ready"),
    path("api/v1/", tenant_api.urls),
    path("platform-api/v1/", platform_api.urls),
    path("", include("web.urls")),
]

handler404 = "config.errors.page_not_found"
handler500 = "config.errors.server_error"
