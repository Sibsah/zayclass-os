"""Request identity and security-header middleware."""

from __future__ import annotations

import uuid

from django.http import HttpRequest, HttpResponse  # type: ignore[import-untyped]
from django.utils.deprecation import MiddlewareMixin  # type: ignore[import-untyped]
from ninja.utils import check_csrf

from config.errors import error_response, is_api_request
from config.logging import bind_request_ids
from platform_core.identity.middleware import bearer_token


class RequestIdMiddleware(MiddlewareMixin):  # type: ignore[misc]
    header_name = "HTTP_X_REQUEST_ID"
    correlation_header = "HTTP_X_CORRELATION_ID"

    def process_request(self, request: HttpRequest) -> None:
        incoming = request.META.get(self.header_name, "").strip()
        request_id = incoming or str(uuid.uuid4())
        correlation = request.META.get(self.correlation_header, "").strip() or request_id
        request.request_id = request_id
        request.correlation_id = correlation
        bind_request_ids(request_id=request_id, correlation_id=correlation)

    def process_response(self, request: HttpRequest, response: HttpResponse) -> HttpResponse:
        request_id = getattr(request, "request_id", "")
        correlation_id = getattr(request, "correlation_id", request_id)
        if request_id:
            response["X-Request-ID"] = request_id
        if correlation_id:
            response["X-Correlation-ID"] = correlation_id
        return response


class SecurityHeadersMiddleware(MiddlewareMixin):  # type: ignore[misc]
    def process_response(self, request: HttpRequest, response: HttpResponse) -> HttpResponse:
        response.setdefault("X-Content-Type-Options", "nosniff")
        response.setdefault("X-Frame-Options", "DENY")
        response.setdefault("Referrer-Policy", "same-origin")
        response.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if "Content-Security-Policy" not in response:
            response["Content-Security-Policy"] = (
                "default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'self'"
            )
        return response


class ApiErrorEnvelopeMiddleware(MiddlewareMixin):  # type: ignore[misc]
    """Replace HTML 404/405 on API prefixes with the JSON envelope."""

    def process_response(self, request: HttpRequest, response: HttpResponse) -> HttpResponse:
        if not is_api_request(request):
            return response
        content_type = response.get("Content-Type", "")
        if content_type.startswith("application/json"):
            return response
        if response.status_code == 404:
            return error_response("not_found", "Not found", status=404)
        if response.status_code == 405:
            return error_response("method_not_allowed", "Method not allowed", status=405)
        return response


class BrowserCsrfMiddleware(MiddlewareMixin):  # type: ignore[misc]
    """Run Django's CSRF check for cookie-authenticated browser requests.

    django-ninja marks every API view ``csrf_exempt`` at the Django middleware layer, and this project
    authenticates browsers with an ambient HttpOnly session cookie, so without this the only CSRF
    defence is ``SameSite=Lax``. The check is Django's own (``ninja.utils.check_csrf`` wraps
    ``CsrfViewMiddleware``), which keeps the referer/origin and double-submit semantics the framework
    already documents instead of inventing a parallel scheme.

    A request that presents ``Authorization: Bearer`` is exempt: a bearer token is not attached
    automatically by a browser, an attacker page cannot set that header cross-origin, and the client
    holds the token deliberately (docs/architecture/04-AUTHENTICATION.md section 5). Browser requests
    are exactly those the ambient cookie exposes to cross-site forgery, and they are checked. Login is
    included, so a cross-site login attempt is refused, and the failure uses the API envelope rather
    than Django's HTML page.
    """

    SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})

    def process_request(self, request: HttpRequest) -> HttpResponse | None:
        if request.method in self.SAFE_METHODS:
            return None
        if not is_api_request(request):
            return None
        if bearer_token(request) is not None:
            return None
        if check_csrf(request) is not None:
            return error_response("csrf_failed", "CSRF verification failed", status=403)
        return None
