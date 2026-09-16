"""Control-plane API v1. Separate namespace from the tenant plane."""

from __future__ import annotations

from django.http import HttpRequest  # type: ignore[import-untyped]
from ninja import NinjaAPI

from api.platform.endpoints.auth import router as auth_router
from api.platform.endpoints.provisioning import router as provisioning_router
from api.platform.endpoints.subscriptions import router as subscriptions_router
from config.errors import configure_api

platform_api = NinjaAPI(
    title="Platform API",
    version="1.0.0",
    urls_namespace="platform_api_v1",
    docs_url=None,
    openapi_url=None,
)
configure_api(platform_api)
platform_api.add_router("/auth", auth_router)
platform_api.add_router("/billing", subscriptions_router)
platform_api.add_router("/organization", provisioning_router)


@platform_api.get("/meta", auth=None)
def platform_meta(request: HttpRequest) -> dict[str, str]:
    return {"plane": "platform", "version": "v1"}
