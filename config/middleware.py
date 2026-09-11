"""Request identity and security-header middleware."""

from __future__ import annotations

import uuid

from django.http import HttpRequest, HttpResponse  # type: ignore[import-untyped]
from django.utils.deprecation import MiddlewareMixin  # type: ignore[import-untyped]

from config.errors import error_response, is_api_request
from config.logging import bind_request_ids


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
