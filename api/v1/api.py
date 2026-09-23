"""Tenant-plane API v1."""

from __future__ import annotations

from django.http import HttpRequest  # type: ignore[import-untyped]
from ninja import NinjaAPI

from api.v1.endpoints.academics import router as academics_router
from api.v1.endpoints.attendance import router as attendance_router
from api.v1.endpoints.auth import router as auth_router
from api.v1.endpoints.documents import router as documents_router
from api.v1.endpoints.enrollment import router as enrollment_router
from api.v1.endpoints.organization import router as organization_router
from api.v1.endpoints.owner_bootstrap import router as owner_bootstrap_router
from api.v1.endpoints.staff_claim import router as staff_claim_router
from api.v1.endpoints.staff_identity import router as staff_identity_router
from api.v1.endpoints.student_identity import router as student_identity_router
from config.errors import configure_api

tenant_api = NinjaAPI(
    title="Tenant API",
    version="1.0.0",
    urls_namespace="tenant_api_v1",
    docs_url=None,
    openapi_url=None,
)
configure_api(tenant_api)
tenant_api.add_router("/auth", auth_router)
tenant_api.add_router("/organization", organization_router)
tenant_api.add_router("/academics", academics_router)
tenant_api.add_router("/attendance", attendance_router)
tenant_api.add_router("/enrollment", enrollment_router)
tenant_api.add_router("/enrollment", student_identity_router)
tenant_api.add_router("/enrollment", staff_claim_router)
tenant_api.add_router("/enrollment", staff_identity_router)
tenant_api.add_router("/documents", documents_router)
tenant_api.add_router("/owner-bootstrap", owner_bootstrap_router)


@tenant_api.get("/meta", auth=None)
def tenant_meta(request: HttpRequest) -> dict[str, str]:
    return {"plane": "tenant", "version": "v1"}
