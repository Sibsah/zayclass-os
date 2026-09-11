"""Tenant-plane middleware. Binds tenant context and fails closed on tenant-required routes.

This module is part of the kernel, so it does not import the `config` composition root
(ARC-001 rule R7). It binds context and raises a kernel error on failure; the HTTP mapping of those
errors belongs to the boundary and lives in `config/tenancy.py`, which wraps this middleware.

Classification is explicit and default-deny for *registered* tenant-plane routes. A resolved route is
tenant-optional only when its view name is listed in ``settings.TENANT_OPTIONAL_ROUTE_NAMES``. The
allowlist is the only opt-out, so a newly added route is tenant-required unless someone writes it into
settings; it cannot silently become tenant-optional (ADR-0003,
``docs/architecture/03-TENANCY.md`` section 5).

A path that resolves to no route at all is left to Django's own 404: there is no protected handler to
run, and inventing a tenant error there would turn a routine 404 into a tenant-existence oracle.

Tenant-required processing runs inside one database transaction, opened here, and the RLS setting is
applied inside it (``docs/architecture/03-TENANCY.md`` section 6: "The setting is applied with
``SET LOCAL`` inside the request transaction, so it cannot leak across pooled connections"). A
transaction-scoped setting is discarded the moment that transaction ends, on commit or on rollback,
so a later request on a reused connection cannot inherit the tenant that came before. Opening the
transaction here, around the whole downstream handler, is what makes the `SET LOCAL` binding real:
under autocommit a lone `SET LOCAL` is discarded immediately and the handler would run unscoped.
"""

from __future__ import annotations

from typing import Final, Literal

from django.conf import settings  # type: ignore[import-untyped]
from django.db import transaction  # type: ignore[import-untyped]
from django.http import HttpRequest, HttpResponse  # type: ignore[import-untyped]
from django.urls import Resolver404, resolve  # type: ignore[import-untyped]
from django.utils.deprecation import MiddlewareMixin  # type: ignore[import-untyped]

from platform_core.common.errors import KernelError, UnboundTenantError
from platform_core.tenancy.context import TenantContext, bind_tenant, clear_tenant
from platform_core.tenancy.resolution import resolve_tenant
from platform_core.tenancy.rls import apply_rls, clear_rls

PLATFORM_API_PREFIX: Final = "/platform-api/"
TENANT_API_PREFIX: Final = "/api/"

RLS_APPLIED_ATTR: Final = "_tenant_rls_applied"

Classification = Literal["optional", "required"]


def tenant_optional_route_names() -> frozenset[str]:
    names: frozenset[str] = getattr(settings, "TENANT_OPTIONAL_ROUTE_NAMES", frozenset())
    return frozenset(names)


class TenantMiddleware(MiddlewareMixin):  # type: ignore[misc]
    def __call__(self, request: HttpRequest) -> HttpResponse:
        """Open the request transaction for tenant-required routes, binding RLS inside it.

        Every other plane is left to ``MiddlewareMixin`` and the request phase handlers below. The
        transaction spans the entire downstream handler, so every protected query it performs runs
        while ``app.current_school_id`` is set. On any exit - success, kernel error, or unexpected
        exception - the transaction ends, which discards the transaction-local setting; the bound
        context variable is cleared in ``finally`` so it cannot ride along on the thread.
        """
        if not self._is_tenant_required(request):
            return super().__call__(request)
        try:
            with transaction.atomic():
                self._bind_tenant_required(request)
                try:
                    return self.get_response(request)
                finally:
                    clear_tenant()
        except KernelError as exc:
            clear_tenant()
            return self.render_kernel_error(request, exc)

    def render_kernel_error(self, request: HttpRequest, exc: KernelError) -> HttpResponse:
        """Boundary hook for a kernel error raised while binding the tenant.

        The kernel may not render the HTTP envelope, which belongs to the composition root
        (ARC-001 rule R7), so the default re-raises and a bare kernel fails closed. The root
        subclasses this middleware and overrides the method; the reason it is a method rather than an
        outer ``try``/``except`` is that Django's ``convert_exception_to_response`` turns any error
        crossing a middleware boundary into a 500 before an outer middleware can see it.
        """
        raise exc

    def process_request(self, request: HttpRequest) -> HttpResponse | None:
        path = str(getattr(request, "path", ""))
        if path.startswith(PLATFORM_API_PREFIX):
            return self._bind_platform(request)
        if not path.startswith(TENANT_API_PREFIX):
            return None
        classification = self._classify(request)
        if classification is None:
            return None
        if classification == "optional":
            return self._bind_tenant_optional(request)
        return self._bind_tenant_required(request)

    def _is_tenant_required(self, request: HttpRequest) -> bool:
        path = str(getattr(request, "path", ""))
        if path.startswith(PLATFORM_API_PREFIX) or not path.startswith(TENANT_API_PREFIX):
            return False
        return self._classify(request) == "required"

    def process_response(self, request: HttpRequest, response: HttpResponse) -> HttpResponse:
        if getattr(request, RLS_APPLIED_ATTR, False):
            clear_rls()
        clear_tenant()
        return response

    def _classify(self, request: HttpRequest) -> Classification | None:
        try:
            match = resolve(request.path_info)
        except Resolver404:
            return None
        if match.view_name in tenant_optional_route_names():
            return "optional"
        return "required"

    def _bind_platform(self, request: HttpRequest) -> HttpResponse | None:
        """The control plane gets platform standing, never tenant standing."""
        context = TenantContext(school_id=None, is_platform=True)
        bind_tenant(context)
        request.tenant = context
        return None

    def _bind_tenant_optional(self, request: HttpRequest) -> HttpResponse | None:
        context = TenantContext(school_id=None, is_platform=False)
        bind_tenant(context)
        request.tenant = context
        return None

    def _bind_tenant_required(self, request: HttpRequest) -> HttpResponse | None:
        context = resolve_tenant(
            host=request.get_host(),
            active_school_id=getattr(request, "active_school_id", None),
            membership_school_ids=set(getattr(request, "membership_school_ids", set())),
            is_platform=False,
        )
        bind_tenant(context)
        school_id = context.school_id
        if school_id is None:
            clear_tenant()
            raise UnboundTenantError("tenant-required route resolved without a school")
        apply_rls(school_id)
        setattr(request, RLS_APPLIED_ATTR, True)
        request.tenant = context
        return None
