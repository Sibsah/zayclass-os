"""Uniform API error envelope. No stack traces or internals reach clients."""

from __future__ import annotations

from typing import Any

from django.http import (  # type: ignore[import-untyped]
    Http404,
    HttpRequest,
    HttpResponse,
    JsonResponse,
)
from ninja import NinjaAPI
from ninja.errors import HttpError, ValidationError

from config.logging import current_request_id
from platform_core.common.errors import KernelError, RateLimitedError

API_PREFIXES = ("/api/", "/platform-api/")
_HTTP_ERROR_CODES = {
    404: ("not_found", "Not found"),
    405: ("method_not_allowed", "Method not allowed"),
    401: ("unauthorized", "Authentication required"),
    403: ("forbidden", "Not permitted"),
    409: ("conflict", "Conflict"),
    429: ("rate_limited", "Too many requests"),
}


def is_api_request(request: HttpRequest) -> bool:
    path = str(getattr(request, "path", ""))
    return path.startswith(API_PREFIXES)


class ApiError(Exception):
    status: int = 400
    code: str = "bad_request"

    def __init__(self, message: str, *, code: str | None = None, status: int | None = None) -> None:
        super().__init__(message)
        if code is not None:
            self.code = code
        if status is not None:
            self.status = status
        self.message = message


class NotFoundError(ApiError):
    status = 404
    code = "not_found"


class UnauthorizedError(ApiError):
    status = 401
    code = "unauthorized"


class ForbiddenError(ApiError):
    status = 403
    code = "forbidden"


class ConflictError(ApiError):
    status = 409
    code = "conflict"


def error_payload(code: str, message: str, *, details: Any = None) -> dict[str, Any]:
    body: dict[str, Any] = {
        "error": {
            "code": code,
            "message": message,
            "request_id": current_request_id(),
        }
    }
    if details is not None:
        body["error"]["details"] = details
    return body


def error_response(
    code: str,
    message: str,
    *,
    status: int,
    details: Any = None,
) -> JsonResponse:
    return JsonResponse(error_payload(code, message, details=details), status=status)


def api_error_handler(request: HttpRequest, exc: ApiError) -> JsonResponse:
    return error_response(exc.code, exc.message, status=exc.status)


def validation_error_handler(request: HttpRequest, exc: ValidationError) -> JsonResponse:
    return error_response(
        "validation_error", "Request failed validation", status=422, details=exc.errors
    )


def unhandled_error_handler(request: HttpRequest, exc: Exception) -> JsonResponse:
    return error_response("internal_error", "An unexpected error occurred", status=500)


def http_error_handler(request: HttpRequest, exc: HttpError) -> JsonResponse:
    code, message = _HTTP_ERROR_CODES.get(exc.status_code, ("bad_request", "Request failed"))
    return error_response(code, message, status=exc.status_code)


def http404_handler(request: HttpRequest, exc: Http404) -> JsonResponse:
    return error_response("not_found", "Not found", status=404)


_KERNEL_STATUS = {
    "not_found": 404,
    "unbound_tenant": 401,
    "unauthorized": 401,
    "forbidden": 403,
    "conflict": 409,
    "payload_too_large": 413,
    "rate_limited": 429,
}


def kernel_error_handler(request: HttpRequest, exc: KernelError) -> JsonResponse:
    """Map a kernel error to the same envelope the tenant middleware uses.

    Service and endpoint code raises ``platform_core.common.errors``; without this handler django-ninja
    would treat it as an unhandled exception and answer 500, hiding a real 401 or 403. The code is
    already generic (``invalid_credentials``, ``not permitted``), so no internal detail is disclosed.
    """
    status = _KERNEL_STATUS.get(exc.code, 403)
    response = error_response(exc.code, str(exc) or "Not permitted", status=status)
    if isinstance(exc, RateLimitedError):
        response["Retry-After"] = str(exc.retry_after_seconds)
    return response


def configure_api(api: NinjaAPI) -> None:
    api.add_exception_handler(ApiError, api_error_handler)  # type: ignore[arg-type]
    api.add_exception_handler(KernelError, kernel_error_handler)  # type: ignore[arg-type]
    api.add_exception_handler(ValidationError, validation_error_handler)  # type: ignore[arg-type]
    api.add_exception_handler(HttpError, http_error_handler)  # type: ignore[arg-type]
    api.add_exception_handler(Http404, http404_handler)
    api.add_exception_handler(Exception, unhandled_error_handler)  # type: ignore[arg-type]


def page_not_found(request: HttpRequest, exception: Exception) -> HttpResponse:
    if is_api_request(request):
        return error_response("not_found", "Not found", status=404)
    from django.views.defaults import (  # type: ignore[import-untyped]
        page_not_found as django_page_not_found,
    )

    return django_page_not_found(request, exception)


def server_error(request: HttpRequest) -> HttpResponse:
    if is_api_request(request):
        return error_response("internal_error", "An unexpected error occurred", status=500)
    from django.views.defaults import server_error as django_server_error

    return django_server_error(request)
