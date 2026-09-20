"""Boundary wiring for the tenant plane.

`platform_core.tenancy.middleware.TenantMiddleware` is kernel code and may not import this composition
root (ARC-001 rule R7). It binds tenant context and raises a kernel error when a tenant-required route
cannot be resolved. This module supplies the HTTP side of that contract:

* ``BoundTenantMiddleware`` subclasses the kernel middleware and overrides ``render_kernel_error``, so
  a kernel error raised while binding the tenant is rendered at the layer that raised it. An outer
  ``try``/``except`` cannot do this: Django wraps every middleware in
  ``convert_exception_to_response``, so the error becomes a 500 before an outer middleware sees it.
* ``TenantErrorMiddleware`` is the outermost middleware and maps a kernel error raised by a downstream
  view, where Django's exception-middleware path does reach it.

Both render the same envelope and clear the tenant and RLS context on the failure path.
"""

from __future__ import annotations

from django.http import HttpRequest, HttpResponse  # type: ignore[import-untyped]
from django.utils.deprecation import MiddlewareMixin  # type: ignore[import-untyped]

from config.errors import error_response
from platform_core.common.errors import (
    ConflictError,
    ForbiddenError,
    KernelError,
    NotFoundError,
    StepUpRequiredError,
    TenantMismatchError,
    UnauthorizedError,
    UnboundTenantError,
)
from platform_core.tenancy.context import clear_tenant
from platform_core.tenancy.middleware import RLS_APPLIED_ATTR, TenantMiddleware
from platform_core.tenancy.rls import clear_rls

_STATUS: dict[type[KernelError], tuple[int, str, str]] = {
    NotFoundError: (404, "not_found", "Not found"),
    TenantMismatchError: (404, "not_found", "Not found"),
    UnauthorizedError: (401, "unauthorized", "Authentication required"),
    UnboundTenantError: (401, "unauthorized", "Authentication required"),
    ForbiddenError: (403, "forbidden", "Not permitted"),
    StepUpRequiredError: (
        403,
        "step_up_required",
        "Confirm a current authentication code to continue",
    ),
    ConflictError: (409, "conflict", "Conflict"),
}


def render_kernel_error(request: HttpRequest, exc: KernelError) -> HttpResponse:
    """Render a kernel error as the repo JSON envelope and clear the failure-path context."""
    if getattr(request, RLS_APPLIED_ATTR, False):
        clear_rls()
    clear_tenant()
    request.tenant = None
    status, code, message = _STATUS.get(type(exc), (403, "forbidden", "Not permitted"))
    return error_response(code, message, status=status)


class BoundTenantMiddleware(TenantMiddleware):
    """The kernel tenant middleware with the composition root's error rendering."""

    def render_kernel_error(self, request: HttpRequest, exc: KernelError) -> HttpResponse:
        return render_kernel_error(request, exc)


class TenantErrorMiddleware(MiddlewareMixin):  # type: ignore[misc]
    """Translate a kernel error raised by a downstream view into the API envelope."""

    def process_exception(self, request: HttpRequest, exception: Exception) -> HttpResponse | None:
        if isinstance(exception, KernelError):
            return render_kernel_error(request, exception)
        return None
