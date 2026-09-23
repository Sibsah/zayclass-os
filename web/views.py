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

from domains.enrollment import staff_claim as staff_claim_service
from domains.organization import bootstrap as bootstrap_service
from domains.organization.colours import (
    InvalidColourError,
    darken_until_readable,
    normalise_colour,
    readable_foreground,
    shade,
)
from domains.organization.logo import public_branding_for_host, school_logo_for_host
from platform_core.branding import platform_brand
from platform_core.common.errors import KernelError
from platform_core.identity.authentication import utcnow
from platform_core.identity.owner_bootstrap import bootstrap_cookie_name, set_bootstrap_cookie
from platform_core.identity.rate_limits import RateLimitKey, default_rate_limiter
from platform_core.storage.runtime import binary_store

TENANT_ME = "/api/v1/auth/me"
TENANT_LOGIN = "/api/v1/auth/login"
TENANT_LOGOUT = "/api/v1/auth/logout"
TENANT_SESSIONS = "/api/v1/auth/sessions"
TENANT_STEP_UP = "/api/v1/auth/step-up"
TENANT_MFA_ENROLL = "/api/v1/auth/mfa/enroll"
TENANT_MFA_VERIFY = "/api/v1/auth/mfa/enroll/verify"
TENANT_MFA_RECOVERY = "/api/v1/auth/mfa/recovery-codes"
TENANT_MFA_DISABLE = "/api/v1/auth/mfa/disable"
TENANT_CREDENTIAL_CHANGE = "/api/v1/auth/password/change"
TENANT_ACTIVATION = "/api/v1/organization/activation"
TENANT_PROFILE = "/api/v1/organization/profile"
TENANT_BRANDING = "/api/v1/organization/branding"
TENANT_ONBOARDING_COMPLETE = "/api/v1/organization/onboarding/complete"
TENANT_DASHBOARD = "/api/v1/organization/dashboard"
TENANT_STUDENT_IDENTITY = "/api/v1/enrollment"
TENANT_ATTENDANCE = "/api/v1/attendance"
TENANT_ACADEMICS_OVERVIEW = "/api/v1/academics/overview"
TENANT_ACADEMICS_SESSIONS = "/api/v1/academics/sessions"
TENANT_ACADEMICS_TERMS = "/api/v1/academics/terms"
TENANT_ACADEMICS_CLASSES = "/api/v1/academics/classes"
TENANT_ACADEMICS_SUBJECTS = "/api/v1/academics/subjects"
PLATFORM_ME = "/platform-api/v1/auth/me"
PLATFORM_LOGIN = "/platform-api/v1/auth/login"
PLATFORM_LOGOUT = "/platform-api/v1/auth/logout"
PLATFORM_STEP_UP = "/platform-api/v1/auth/step-up"
PLATFORM_MFA_ENROLL = "/platform-api/v1/auth/mfa/enroll"
PLATFORM_MFA_VERIFY = "/platform-api/v1/auth/mfa/enroll/verify"
PLATFORM_MFA_RECOVERY = "/platform-api/v1/auth/mfa/recovery-codes"
PLATFORM_MFA_DISABLE = "/platform-api/v1/auth/mfa/disable"

CLAIM_PATH = "/claim"
CLAIM_STATUS = "/api/v1/owner-bootstrap/status"
CLAIM_EMAIL_CHALLENGE = "/api/v1/owner-bootstrap/email-challenge"
CLAIM_ACCOUNT = "/api/v1/owner-bootstrap/account"
CLAIM_ACCOUNT_MFA = "/api/v1/owner-bootstrap/account/mfa"
CLAIM_AUTHENTICATE = "/api/v1/owner-bootstrap/authenticate"
CLAIM_MFA = "/api/v1/owner-bootstrap/mfa"
CLAIM_ACCEPT = "/api/v1/owner-bootstrap/accept"

# The staff-invitation claim journey (PD-064). Its own clean path and its own API namespace, separate
# from the owner bootstrap so the two pre-membership flows and their cookies cannot be confused.
STAFF_CLAIM_PATH = "/claim/staff"
STAFF_CLAIM_OPEN = "/api/v1/enrollment/staff/invitations/claim/open"
STAFF_CLAIM_STATUS = "/api/v1/enrollment/staff/invitations/claim/status"
STAFF_CLAIM_EMAIL_CHALLENGE = "/api/v1/enrollment/staff/invitations/claim/email-challenge"
STAFF_CLAIM_ACCOUNT = "/api/v1/enrollment/staff/invitations/claim/account"
STAFF_CLAIM_ACCOUNT_MFA = "/api/v1/enrollment/staff/invitations/claim/account/mfa"
STAFF_CLAIM_AUTHENTICATE = "/api/v1/enrollment/staff/invitations/claim/authenticate"
STAFF_CLAIM_MFA = "/api/v1/enrollment/staff/invitations/claim/mfa"
STAFF_CLAIM_ACCEPT = "/api/v1/enrollment/staff/invitations/claim/accept"

# One namespace for the browser exchange, matching the API's own bootstrap limiter (ADR-0025 section 12).
_CLAIM_KEYS = RateLimitKey("tenant")

# The focused People and Academics workspaces. A focus is presentational only: it selects which
# already-delivered section a page renders, and the API authorizes every read and write regardless of
# which page the browser is on (docs/architecture/05-AUTHORIZATION.md).
PEOPLE_FOCUS_TITLES = {
    "students": "Students",
    "guardians": "Parents and guardians",
    "staff": "Staff",
}
ACADEMICS_FOCUS_TITLES = {
    "sessions": "Sessions & terms",
    "classes": "Classes & arms",
    "subjects": "Subjects",
    "departments": "Departments",
    "teaching-assignments": "Teaching assignments",
}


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


LOGO_PATH = "/branding/logo"


def _canonical_or_empty(value: str) -> str:
    """The stored colour as canonical ``#rrggbb``, or nothing when it is absent or not canonical.

    A value that is not canonical is dropped rather than echoed, so nothing a renderer sees can be
    anything but a fixed-format colour. Colours are validated at the boundary; this is defence in depth
    for a row written before that rule existed.
    """
    try:
        return normalise_colour(value)
    except InvalidColourError:
        return ""


def _theme_tokens(primary: str, secondary: str) -> dict[str, str]:
    """The CSS custom properties a school's colours resolve to, from validated canonical inputs.

    Only the brand's own tokens are derived: the accent, a darker pressed state, an ink that stays
    readable on a light surface, a readable foreground on the accent, a light tint for featured rows,
    and the secondary with its foreground. Surface, text and status colours are left alone, so a
    school's colours do not repaint every surface. A derived token is presentation-only and never
    stored.
    """
    tokens: dict[str, str] = {}
    if primary:
        tokens["primary"] = primary
        tokens["primaryStrong"] = shade(primary, 0.72)
        tokens["primaryInk"] = darken_until_readable(primary)
        tokens["primaryContrast"] = readable_foreground(primary)
        tokens["primaryTint"] = shade(primary, 1.85)
    if secondary:
        tokens["secondary"] = secondary
        tokens["secondaryContrast"] = readable_foreground(secondary)
    return tokens


def _school_payload(request: HttpRequest) -> dict[str, Any] | None:
    """The host-resolved school's public presentation values, or nothing on an unknown host.

    The host selects which school's public branding is shown; it is not a credential. The same call
    runs for the signed-out login page and the signed-in shell, and it returns presentation values
    only - never a membership, a permission or a session.
    """
    resolved = public_branding_for_host(request.get_host())
    if resolved is None:
        return None
    primary = _canonical_or_empty(resolved.primary_colour)
    secondary = _canonical_or_empty(resolved.secondary_colour)
    return {
        "id": str(resolved.school_id),
        "name": resolved.school_name,
        "slug": resolved.slug,
        "motto": resolved.motto,
        "primaryColour": primary,
        "secondaryColour": secondary,
        "theme": _theme_tokens(primary, secondary),
        "logoUrl": LOGO_PATH if resolved.has_logo else "",
    }


def _base_context(request: HttpRequest, *, page: str, tenant: bool = True) -> dict[str, Any]:
    # The platform plane is never the school's page. A platform sign-in or control-plane shell served on
    # a school's own host must not inherit that school's colours, logo or name, so the host-resolved
    # school is dropped for a platform page. Branding is presentation only; this is about whose app it
    # looks like, not an authority boundary, which the API enforces independently.
    school = _school_payload(request) if tenant else None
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


def _tenant_bootstrap(context: dict[str, Any]) -> dict[str, Any]:
    """Add the endpoint names and paths every signed-in tenant workspace shares.

    The bootstrap carries no credential and no authorization decision: it names the API routes the
    client calls, and ``meUrl`` is the one read that resolves the caller's own permissions live.
    """
    context["bootstrap"].update(
        {
            "plane": "tenant",
            "meUrl": TENANT_ME,
            "loginUrl": TENANT_LOGIN,
            "logoutUrl": TENANT_LOGOUT,
            "stepUpUrl": TENANT_STEP_UP,
            "mfaEnrollUrl": TENANT_MFA_ENROLL,
            "mfaVerifyUrl": TENANT_MFA_VERIFY,
            "mfaRecoveryUrl": TENANT_MFA_RECOVERY,
            "mfaDisableUrl": TENANT_MFA_DISABLE,
            "passwordChangeUrl": TENANT_CREDENTIAL_CHANGE,
            "loginPath": "/login",
            "shellPath": "/app/",
            "onboardingPath": "/onboarding",
            "activationUrl": TENANT_ACTIVATION,
            "studentIdentityUrl": TENANT_STUDENT_IDENTITY,
            "studentCardPath": "/app/students/card/",
            "attendanceUrl": TENANT_ATTENDANCE,
        }
    )
    return context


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
            "activationUrl": TENANT_ACTIVATION,
            "loginPath": "/login",
            "shellPath": "/app/",
            "onboardingPath": "/onboarding",
        }
    )
    return render(request, "web/tenant_login.html", context)


def _claim_redirect() -> HttpResponse:
    """A clean-URL redirect for a consumed one-time link.

    The secret is not echoed anywhere: the response carries only ``Location: /claim`` and a
    ``no-referrer`` policy, so the invitation or challenge secret cannot survive in the address bar, a
    history entry, or the ``Referer`` of the next request (ADR-0025 section 8).
    """
    response = HttpResponse(status=303)
    response["Location"] = CLAIM_PATH
    response["Referrer-Policy"] = "no-referrer"
    return response


def tenant_claim(request: HttpRequest) -> HttpResponse:
    """The human entry point for an owner invitation (ADR-0025).

    An invitation link carries a one-time secret in its query string. The server exchanges it here for
    the purpose-limited bootstrap cookie and then redirects to this route with a clean URL, so the
    secret is gone before any page, subresource or navigation can leak it. Possession of the invitation
    establishes the bootstrap and nothing else: no tenant session, no membership, no role assignment,
    no ``PLATFORM_PRINCIPAL`` and no email-control assertion. With no invitation in the request this
    renders the journey frame, which the progressive client fills from the bootstrap's status endpoint.
    """
    invitation = str(request.GET.get("invitation", "") or "")
    if invitation:
        return _open_claim(request, invitation)
    return _render_claim(request)


def _open_claim(request: HttpRequest, invitation: str) -> HttpResponse:
    response = _claim_redirect()
    try:
        opened = bootstrap_service.open_bootstrap(
            host=request.get_host(),
            invitation_token=invitation,
            now=utcnow(),
            limiter=default_rate_limiter(),
            keys=_CLAIM_KEYS,
            source_address=str(request.META.get("REMOTE_ADDR", "")),
        )
    except KernelError:
        # Every refusal (unknown, expired, revoked, superseded, wrong host) is the same generic
        # outcome: no cookie, and a redirect to the clean URL, which then shows the inactive state.
        return response
    set_bootstrap_cookie(response, opened.token)
    return response


def tenant_claim_verify_email(request: HttpRequest) -> HttpResponse:
    """Consume an emailed email-control link and redirect to the clean claim URL.

    The challenge is a different secret in a different row from the invitation and is single use, so
    following the link advances email-control assurance but still establishes no authority. A bad,
    expired or replayed challenge sets no cookie and looks like any other missing link.
    """
    response = _claim_redirect()
    bootstrap_token = str(request.GET.get("bootstrap", "") or "")
    challenge = str(request.GET.get("challenge", "") or "")
    if not bootstrap_token or not challenge:
        return response
    try:
        rotated = bootstrap_service.verify_email_challenge(
            host=request.get_host(),
            bootstrap_token=bootstrap_token,
            challenge_token=challenge,
            now=utcnow(),
        )
    except KernelError:
        return response
    set_bootstrap_cookie(response, rotated.token)
    return response


def _render_claim(request: HttpRequest) -> HttpResponse:
    context = _base_context(request, page="tenant-claim")
    context["claim_active"] = bool(request.COOKIES.get(bootstrap_cookie_name(), ""))
    context["bootstrap"].update(
        {
            "plane": "tenant",
            "claimActive": context["claim_active"],
            "claimStatusUrl": CLAIM_STATUS,
            "claimEmailChallengeUrl": CLAIM_EMAIL_CHALLENGE,
            "claimAccountUrl": CLAIM_ACCOUNT,
            "claimAccountMfaUrl": CLAIM_ACCOUNT_MFA,
            "claimAuthenticateUrl": CLAIM_AUTHENTICATE,
            "claimMfaUrl": CLAIM_MFA,
            "claimAcceptUrl": CLAIM_ACCEPT,
            "loginPath": "/login",
        }
    )
    response = render(request, "web/tenant_claim.html", context)
    response["Referrer-Policy"] = "no-referrer"
    return response


def _staff_claim_redirect() -> HttpResponse:
    """A clean-URL redirect for a consumed staff claim link, matching the owner claim's handling."""
    response = HttpResponse(status=303)
    response["Location"] = STAFF_CLAIM_PATH
    response["Referrer-Policy"] = "no-referrer"
    return response


def tenant_staff_claim(request: HttpRequest) -> HttpResponse:
    """The human entry point for a staff invitation (PD-064).

    An invitation link carries a one-time secret in its query string. The server exchanges it here for
    the purpose-limited claim cookie and then redirects to this route with a clean URL, so the secret is
    gone before any page, subresource or navigation can leak it. Possession of the invitation establishes
    the claim and nothing else. With no invitation in the request this renders the journey frame, which
    the progressive client fills from the claim's status endpoint; if the person has only a code, the
    frame offers the manual entry the client posts to the claim-open endpoint.
    """
    invitation = str(request.GET.get("invitation", "") or "")
    if invitation:
        return _open_staff_claim(request, invitation)
    return _render_staff_claim(request)


def _open_staff_claim(request: HttpRequest, invitation: str) -> HttpResponse:
    response = _staff_claim_redirect()
    try:
        opened = staff_claim_service.open_staff_claim(
            host=request.get_host(),
            invitation_token=invitation,
            now=utcnow(),
            limiter=default_rate_limiter(),
            keys=_CLAIM_KEYS,
            source_address=str(request.META.get("REMOTE_ADDR", "")),
        )
    except KernelError:
        # Every refusal (unknown, expired, revoked, superseded, wrong host) is the same generic outcome:
        # no cookie, and a redirect to the clean URL, which then shows the inactive state.
        return response
    staff_claim_service.set_staff_claim_cookie(response, opened.token)
    return response


def tenant_staff_claim_verify_email(request: HttpRequest) -> HttpResponse:
    """Consume an emailed staff email-control link and redirect to the clean claim URL.

    The challenge is a different secret in a different row from the invitation and is single use, so
    following the link advances email-control assurance but still establishes no authority.
    """
    response = _staff_claim_redirect()
    claim_token = str(request.GET.get("claim", "") or "")
    challenge = str(request.GET.get("challenge", "") or "")
    if not claim_token or not challenge:
        return response
    try:
        rotated = staff_claim_service.verify_staff_email_challenge(
            host=request.get_host(),
            claim_token=claim_token,
            challenge_token=challenge,
            now=utcnow(),
        )
    except KernelError:
        return response
    staff_claim_service.set_staff_claim_cookie(response, rotated.token)
    return response


def _render_staff_claim(request: HttpRequest) -> HttpResponse:
    context = _base_context(request, page="tenant-staff-claim")
    claim_active = bool(request.COOKIES.get(staff_claim_service.staff_claim_cookie_name(), ""))
    context["claim_active"] = claim_active
    context["bootstrap"].update(
        {
            "plane": "tenant",
            "claimActive": claim_active,
            "claimOpenUrl": STAFF_CLAIM_OPEN,
            "claimStatusUrl": STAFF_CLAIM_STATUS,
            "claimEmailChallengeUrl": STAFF_CLAIM_EMAIL_CHALLENGE,
            "claimAccountUrl": STAFF_CLAIM_ACCOUNT,
            "claimAccountMfaUrl": STAFF_CLAIM_ACCOUNT_MFA,
            "claimAuthenticateUrl": STAFF_CLAIM_AUTHENTICATE,
            "claimMfaUrl": STAFF_CLAIM_MFA,
            "claimAcceptUrl": STAFF_CLAIM_ACCEPT,
            "loginPath": "/login",
        }
    )
    response = render(request, "web/tenant_staff_claim.html", context)
    response["Referrer-Policy"] = "no-referrer"
    return response


def tenant_shell(request: HttpRequest) -> HttpResponse:
    """The authenticated tenant dashboard. The server renders the frame; the client resolves authority."""
    context = _base_context(request, page="tenant-shell")
    _tenant_bootstrap(context)
    context["bootstrap"]["dashboardUrl"] = TENANT_DASHBOARD
    return render(request, "web/tenant_shell.html", context)


def tenant_account(request: HttpRequest) -> HttpResponse:
    """Account and security: the sessions, two-factor lifecycle and effective capabilities.

    These diagnostics used to sit on the operational dashboard. They are moved here so the daily
    school command centre shows school information, not engineering detail, while the security-session
    capability is retained in full and still enforced by the API.
    """
    context = _base_context(request, page="tenant-account")
    _tenant_bootstrap(context)
    context["bootstrap"]["sessionsUrl"] = TENANT_SESSIONS
    return render(request, "web/tenant_account.html", context)


def _focused_context(
    request: HttpRequest, *, page: str, focus: str, titles: dict[str, str]
) -> dict[str, Any]:
    """Build the context for a focused workspace, refusing an unknown focus.

    A focus is presentation only. An unrecognised value falls back to the unfiltered workspace rather
    than rendering an empty or invented section.
    """
    context = _base_context(request, page=page)
    _tenant_bootstrap(context)
    context["focus"] = focus if focus in titles else ""
    context["focus_title"] = titles.get(focus, "")
    return context


def tenant_academics(request: HttpRequest, focus: str = "") -> HttpResponse:
    """The academic configuration workspace, optionally focused on one concept.

    The server renders the frame; the client resolves authority and fills the section the focus names.
    Every decision the screen presents is re-authorized by the API against the bound school, so hiding
    or disabling a control here is convenience and never a control.
    """
    context = _focused_context(
        request, page="tenant-academics", focus=focus, titles=ACADEMICS_FOCUS_TITLES
    )
    return render(request, "web/tenant_academics.html", context)


def tenant_people(request: HttpRequest, focus: str = "") -> HttpResponse:
    """The People workspace, optionally focused on Students, Guardians or Staff.

    The server renders the frame; the client resolves authority from the same session and permission
    set the shell already fetched. Every read and write is re-authorized by the API against the bound
    school, so hiding a control here is convenience and never a control.
    """
    context = _focused_context(
        request, page="tenant-people", focus=focus, titles=PEOPLE_FOCUS_TITLES
    )
    return render(request, "web/tenant_people.html", context)


def tenant_student_card(request: HttpRequest) -> HttpResponse:
    """One student's ID card workspace: portrait, authoritative identity and card lifecycle.

    The page carries a student reference the client resolves from the query string, and nothing else
    that is authoritative. The client fills the card from the student-identity API, which re-checks the
    caller's authority against the bound school and the student on every read and write, so a crafted
    query string reaches no data a real read would refuse.
    """
    context = _base_context(request, page="tenant-student-card")
    _tenant_bootstrap(context)
    return render(request, "web/tenant_student_card.html", context)


def tenant_attendance(request: HttpRequest) -> HttpResponse:
    """The daily student attendance workspace: a card scanner and the day's register.

    The page carries endpoint names and the CSRF proof only. The client resolves the caller's authority
    from the same session the shell uses, and the attendance API re-checks the mark, edit, close or
    summary codename against the bound school on every call, so hiding a control here is convenience
    and never a control.
    """
    context = _base_context(request, page="tenant-attendance")
    _tenant_bootstrap(context)
    return render(request, "web/tenant_attendance.html", context)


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
            "brandingLogoUrl": TENANT_BRANDING + "/logo",
            "onboardingCompleteUrl": TENANT_ONBOARDING_COMPLETE,
            "academicsOverviewUrl": TENANT_ACADEMICS_OVERVIEW,
            "academicsSessionsUrl": TENANT_ACADEMICS_SESSIONS,
            "academicsTermsUrl": TENANT_ACADEMICS_TERMS,
            "academicsClassesUrl": TENANT_ACADEMICS_CLASSES,
            "academicsSubjectsUrl": TENANT_ACADEMICS_SUBJECTS,
            "stepUpUrl": TENANT_STEP_UP,
            "loginPath": "/login",
            "shellPath": "/app/",
        }
    )
    return render(request, "web/tenant_onboarding.html", context)


def platform_login(request: HttpRequest) -> HttpResponse:
    context = _base_context(request, page="platform-login", tenant=False)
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
    context = _base_context(request, page="platform-shell", tenant=False)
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
    school when one exists and from the platform brand otherwise. The response varies on the host and
    carries a per-host cache key, so a shared cache can never serve School A's manifest to School B
    (Prompt 8 section 11). The school's own logo is referenced only when one is configured; otherwise
    the default platform icons are used rather than an invented school identity.
    """
    brand = platform_brand()
    resolved = public_branding_for_host(request.get_host())
    if resolved is not None:
        name = f"{resolved.school_name} — {brand.display_name}"
        short_name = resolved.school_name[:30]
        theme_colour = (
            _canonical_or_empty(resolved.primary_colour) or brand.theme_colour or "#0f766e"
        )
        icons = list(_platform_icons())
        if resolved.has_logo:
            icons.insert(
                0,
                {
                    "src": LOGO_PATH,
                    "sizes": "any",
                    "purpose": "any",
                },
            )
    else:
        name = brand.display_name
        short_name = brand.short_name or brand.display_name
        theme_colour = brand.theme_colour or "#0f766e"
        icons = list(_platform_icons())
    manifest = {
        "name": name,
        "short_name": short_name[:30],
        "scope": "/",
        "start_url": "/app/",
        "display": "standalone",
        "background_color": "#ffffff",
        "theme_color": theme_colour,
        "icons": icons,
    }
    response = JsonResponse(manifest, content_type="application/manifest+json")
    response["Cache-Control"] = "public, max-age=300"
    response["Vary"] = "Host"
    return response


def _platform_icons() -> list[dict[str, str]]:
    return [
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
    ]


def tenant_logo(request: HttpRequest) -> HttpResponse:
    """Serve the host-resolved school's public logo through the controlled SC-1 path.

    ``SC-1`` branding is public by design, but it is served through this origin-scoped route rather
    than a bucket listing: the school comes from the host, the object key never appears in a URL, and
    an unknown host, an unconfigured school or a missing object is a plain 404. ``Vary: Host`` keeps a
    shared cache from serving one school's logo for another's origin.
    """
    store = binary_store()
    if store is None:
        return HttpResponse(status=404)
    resolved = school_logo_for_host(request.get_host(), store)
    if resolved is None:
        return HttpResponse(status=404)
    body, content_type = resolved
    response = HttpResponse(body, content_type=content_type)
    response["Cache-Control"] = "public, max-age=300"
    response["Vary"] = "Host"
    response["X-Content-Type-Options"] = "nosniff"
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
