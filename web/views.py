"""Application shell views.

Each view builds a small JSON bootstrap payload and renders a template. The payload names the API
endpoints the shell will call; it never contains a credential or an authorization decision. Permission
awareness is resolved live from ``/auth/me`` so the navigation cannot drift from backend authority.
"""

from __future__ import annotations

from typing import Any

from django.conf import settings  # type: ignore[import-untyped]
from django.http import HttpRequest, HttpResponse, JsonResponse  # type: ignore[import-untyped]
from django.middleware.csrf import get_token  # type: ignore[import-untyped]
from django.shortcuts import render  # type: ignore[import-untyped]

from platform_core.branding import platform_brand
from platform_core.tenancy.services import school_identity_for_host

TENANT_ME = "/api/v1/auth/me"
TENANT_LOGIN = "/api/v1/auth/login"
TENANT_LOGOUT = "/api/v1/auth/logout"
TENANT_SESSIONS = "/api/v1/auth/sessions"
TENANT_STEP_UP = "/api/v1/auth/step-up"
TENANT_MFA_ENROLL = "/api/v1/auth/mfa/enroll"
TENANT_MFA_VERIFY = "/api/v1/auth/mfa/enroll/verify"
TENANT_MFA_RECOVERY = "/api/v1/auth/mfa/recovery-codes"
TENANT_MFA_DISABLE = "/api/v1/auth/mfa/disable"
TENANT_ACTIVATION = "/api/v1/organization/activation"
TENANT_PROFILE = "/api/v1/organization/profile"
TENANT_BRANDING = "/api/v1/organization/branding"
TENANT_ONBOARDING_COMPLETE = "/api/v1/organization/onboarding/complete"
PLATFORM_ME = "/platform-api/v1/auth/me"
PLATFORM_LOGIN = "/platform-api/v1/auth/login"
PLATFORM_LOGOUT = "/platform-api/v1/auth/logout"
PLATFORM_STEP_UP = "/platform-api/v1/auth/step-up"
PLATFORM_MFA_ENROLL = "/platform-api/v1/auth/mfa/enroll"
PLATFORM_MFA_VERIFY = "/platform-api/v1/auth/mfa/enroll/verify"
PLATFORM_MFA_RECOVERY = "/platform-api/v1/auth/mfa/recovery-codes"
PLATFORM_MFA_DISABLE = "/platform-api/v1/auth/mfa/disable"


def _brand_payload() -> dict[str, str]:
    brand = platform_brand()
    return {
        "productName": brand.display_name,
        "shortName": brand.short_name or brand.display_name,
        "tagline": brand.tagline,
        "supportEmail": brand.support_email,
        "themeColour": brand.theme_colour,
        "privacyPolicyUrl": brand.privacy_policy_url,
        "termsUrl": brand.terms_url,
    }


def _school_payload(request: HttpRequest) -> dict[str, str] | None:
    school = school_identity_for_host(request.get_host())
    if school is None:
        return None
    return {"id": str(school.id), "name": school.name, "slug": school.slug}


def _base_context(request: HttpRequest, *, page: str) -> dict[str, Any]:
    school = _school_payload(request)
    return {
        "page": page,
        "brand": platform_brand(),
        "school": school,
        "bootstrap": {
            "page": page,
            "brand": _brand_payload(),
            "school": school,
            "staticUrl": str(settings.STATIC_URL),
            # A CSRF token is not a credential: it is the per-session double-submit value the page
            # embeds so the module can send it in X-CSRFToken. It is the only token the HTML exposes,
            # and the session token stays in its HttpOnly cookie (docs/architecture/04-AUTHENTICATION.md
            # section 10). Calling get_token also makes CsrfViewMiddleware set the csrf cookie.
            "csrfToken": get_token(request),
        },
    }


def home(request: HttpRequest) -> HttpResponse:
    """A minimal landing page. It exists so the origin is not a bare 404; it holds no data."""
    return render(request, "web/home.html", _base_context(request, page="home"))


def tenant_login(request: HttpRequest) -> HttpResponse:
    """The tenant sign-in shell. The school is resolved from the host for display only.

    An unknown host renders the same generic form as a known one, so the page is not a host
    enumeration oracle; the backend applies the same rule to the credential itself.
    """
    context = _base_context(request, page="tenant-login")
    context["bootstrap"].update(
        {
            "plane": "tenant",
            "meUrl": TENANT_ME,
            "loginUrl": TENANT_LOGIN,
            "logoutUrl": TENANT_LOGOUT,
            "loginPath": "/login",
            "shellPath": "/app/",
        }
    )
    return render(request, "web/tenant_login.html", context)


def tenant_shell(request: HttpRequest) -> HttpResponse:
    """The authenticated tenant shell. The server renders the frame; the client resolves authority."""
    context = _base_context(request, page="tenant-shell")
    context["bootstrap"].update(
        {
            "plane": "tenant",
            "meUrl": TENANT_ME,
            "loginUrl": TENANT_LOGIN,
            "logoutUrl": TENANT_LOGOUT,
            "sessionsUrl": TENANT_SESSIONS,
            "stepUpUrl": TENANT_STEP_UP,
            "mfaEnrollUrl": TENANT_MFA_ENROLL,
            "mfaVerifyUrl": TENANT_MFA_VERIFY,
            "mfaRecoveryUrl": TENANT_MFA_RECOVERY,
            "mfaDisableUrl": TENANT_MFA_DISABLE,
            "loginPath": "/login",
            "shellPath": "/app/",
        }
    )
    return render(request, "web/tenant_shell.html", context)


def tenant_onboarding(request: HttpRequest) -> HttpResponse:
    """The school onboarding wizard shell. It authenticates nobody and binds no tenant.

    The wizard moves a freshly provisioned school through activation, information, branding and review
    to Active. The page carries only endpoint names and the CSRF proof; the API resolves the bound school
    from the session and enforces every permission and lifecycle rule independently, so hiding or
    disabling any control here is convenience and never a control.
    """
    context = _base_context(request, page="tenant-onboarding")
    context["bootstrap"].update(
        {
            "plane": "tenant",
            "meUrl": TENANT_ME,
            "activationUrl": TENANT_ACTIVATION,
            "profileUrl": TENANT_PROFILE,
            "brandingUrl": TENANT_BRANDING,
            "onboardingCompleteUrl": TENANT_ONBOARDING_COMPLETE,
            "loginPath": "/login",
            "shellPath": "/app/",
        }
    )
    return render(request, "web/tenant_onboarding.html", context)


def platform_login(request: HttpRequest) -> HttpResponse:
    context = _base_context(request, page="platform-login")
    context["bootstrap"].update(
        {
            "plane": "platform",
            "meUrl": PLATFORM_ME,
            "loginUrl": PLATFORM_LOGIN,
            "logoutUrl": PLATFORM_LOGOUT,
            "loginPath": "/platform/login",
            "shellPath": "/platform/",
        }
    )
    return render(request, "web/platform_login.html", context)


def platform_shell(request: HttpRequest) -> HttpResponse:
    context = _base_context(request, page="platform-shell")
    context["bootstrap"].update(
        {
            "plane": "platform",
            "meUrl": PLATFORM_ME,
            "loginUrl": PLATFORM_LOGIN,
            "logoutUrl": PLATFORM_LOGOUT,
            "stepUpUrl": PLATFORM_STEP_UP,
            "mfaEnrollUrl": PLATFORM_MFA_ENROLL,
            "mfaVerifyUrl": PLATFORM_MFA_VERIFY,
            "mfaRecoveryUrl": PLATFORM_MFA_RECOVERY,
            "mfaDisableUrl": PLATFORM_MFA_DISABLE,
            "loginPath": "/platform/login",
            "shellPath": "/platform/",
        }
    )
    return render(request, "web/platform_shell.html", context)


def web_manifest(request: HttpRequest) -> JsonResponse:
    """A per-origin web app manifest (BRANDING).

    A PWA install is per-origin and per-tenant, so the manifest is generated from the host-resolved
    school when one exists and from the platform brand otherwise. School-specific icons and theme
    colours arrive with onboarding's ``SchoolBrand``; until then the default icon and platform theme
    colour are used, not an invented school identity.
    """
    brand = platform_brand()
    school = school_identity_for_host(request.get_host())
    name = f"{school.name} — {brand.display_name}" if school is not None else brand.display_name
    short_name = school.name if school is not None else (brand.short_name or brand.display_name)
    manifest = {
        "name": name,
        "short_name": short_name[:30],
        "scope": "/",
        "start_url": "/app/",
        "display": "standalone",
        "background_color": "#ffffff",
        "theme_color": brand.theme_colour or "#0f766e",
        "icons": [
            {
                "src": str(settings.STATIC_URL) + "web/icons/icon.svg",
                "sizes": "any",
                "type": "image/svg+xml",
                "purpose": "any",
            },
            {
                "src": str(settings.STATIC_URL) + "web/icons/maskable.svg",
                "sizes": "any",
                "type": "image/svg+xml",
                "purpose": "maskable",
            },
        ],
    }
    response = JsonResponse(manifest, content_type="application/manifest+json")
    response["Cache-Control"] = "private, max-age=300"
    return response


def service_worker(request: HttpRequest) -> HttpResponse:
    """Serve the conservative service worker from the origin root so its scope is the whole site."""
    response = render(
        request,
        "web/service-worker.js",
        {"static_url": str(settings.STATIC_URL)},
        content_type="application/javascript",
    )
    response["Cache-Control"] = "no-cache"
    return response
