"""Tenant-plane organization endpoints: activation, identity, branding and onboarding completion.

Every handler is thin: it resolves the authenticated tenant session to a policy principal through the
kernel security-context builder, calls exactly one service, and serialises the result. No handler does
an ORM query, opens a transaction, decides a permission or reads a school id from the body. The bound
school comes from the resolved tenant context, never from the request, so a caller cannot name another
school's data.

Route classification: none of these routes is named in ``settings.TENANT_OPTIONAL_ROUTE_NAMES``, so all
are tenant-required by default and fail closed when no active school can be resolved. The school is
resolved on the host (or the session's active school), and the RLS setting is bound before any handler
runs.
"""

from __future__ import annotations

from typing import Any, cast
from uuid import UUID

from django.http import HttpRequest  # type: ignore[import-untyped]
from ninja import Router, Schema

from control_plane.subscriptions import services as subscription_services
from domains.organization import services
from platform_core.authorization import security_context
from platform_core.common.errors import UnauthorizedError
from platform_core.identity.authentication import utcnow
from platform_core.identity.rate_limits import RateLimitKey, default_rate_limiter

router = Router(tags=["organization"])

_ACTIVATION_KEYS = RateLimitKey("tenant")


class ActivationIn(Schema):
    code: str


class ProfileIn(Schema):
    name: str | None = None
    official_email: str | None = None
    official_phone: str | None = None
    official_website: str | None = None
    address_line_1: str | None = None
    address_line_2: str | None = None
    address_locality: str | None = None
    address_region: str | None = None
    address_postal_code: str | None = None
    address_country_code: str | None = None


class BrandingIn(Schema):
    logo_key: str | None = None
    motto: str | None = None
    primary_colour: str | None = None
    secondary_colour: str | None = None


def _require_session(request: HttpRequest) -> Any:
    session = getattr(request, "auth_session", None)
    if session is None:
        raise UnauthorizedError("Authentication required")
    return session


def _bound_school_id(request: HttpRequest) -> UUID:
    """The bound school, read from the resolved tenant context and never from the request body."""
    school_id = getattr(request, "active_school_id", None) or getattr(
        getattr(request, "tenant", None), "school_id", None
    )
    if school_id is None:
        raise UnauthorizedError("Authentication required")
    return cast(UUID, school_id)


def _principal(request: HttpRequest) -> Any:
    return security_context.tenant_principal_from_session(
        session=_require_session(request), school_id=_bound_school_id(request), now=utcnow()
    )


def _school_payload(school: Any) -> dict[str, Any]:
    return {
        "id": str(school.id),
        "name": school.name,
        "slug": school.slug,
        "status": school.status,
        "official_email": school.official_email,
        "official_phone": school.official_phone,
        "official_website": school.official_website,
        "address_line_1": school.address_line_1,
        "address_line_2": school.address_line_2,
        "address_locality": school.address_locality,
        "address_region": school.address_region,
        "address_postal_code": school.address_postal_code,
        "address_country_code": school.address_country_code,
    }


def _brand_payload(brand: Any) -> dict[str, Any] | None:
    if brand is None:
        return None
    return {
        "logo_key": brand.logo_key,
        "motto": brand.motto,
        "primary_colour": brand.primary_colour,
        "secondary_colour": brand.secondary_colour,
    }


@router.get("/activation")
def activation_status(request: HttpRequest) -> dict[str, Any]:
    """Read the bound school's activation state without re-redeeming anything."""
    view = services.activation_view(_principal(request), now=utcnow())
    return {
        "school_id": str(view.school.id),
        "status": view.school.status,
        "onboarding": view.onboarding,
        "active": view.active,
        "can_redeem": view.can_redeem,
    }


@router.post("/activation")
def redeem_activation(request: HttpRequest, payload: ActivationIn) -> dict[str, Any]:
    """Redeem a School Activation Code for the bound school and enter onboarding.

    The code is used once and never echoed back. Its plaintext is not logged, not a rate-limit key and
    not part of any error: an invalid, expired, revoked, already-used or wrong-school code is the same
    refusal.
    """
    outcome = services.redeem_school_activation(
        _principal(request),
        code=payload.code,
        redeem=subscription_services.redeem_activation_code,
        limiter=default_rate_limiter(),
        keys=_ACTIVATION_KEYS,
        now=utcnow(),
        source_address=str(request.META.get("REMOTE_ADDR", "")),
    )
    return {
        "school_id": str(outcome.school.id),
        "status": outcome.school.status,
        "already_onboarded": outcome.already_onboarded,
    }


@router.get("/profile")
def get_profile(request: HttpRequest) -> dict[str, Any]:
    """The school's institutional identity and its branding as configured."""
    profile = services.view_school_profile(_principal(request), now=utcnow())
    return {"school": _school_payload(profile.school), "brand": _brand_payload(profile.brand)}


@router.patch("/profile")
def update_profile(request: HttpRequest, payload: ProfileIn) -> dict[str, Any]:
    """Change the school's canonical identity and contact data.

    The slug is not accepted and is never derived from the name, so the tenant-resolution identity does
    not move when the display name does.
    """
    school = services.configure_school(
        _principal(request),
        now=utcnow(),
        name=payload.name,
        official_email=payload.official_email,
        official_phone=payload.official_phone,
        official_website=payload.official_website,
        address_line_1=payload.address_line_1,
        address_line_2=payload.address_line_2,
        address_locality=payload.address_locality,
        address_region=payload.address_region,
        address_postal_code=payload.address_postal_code,
        address_country_code=payload.address_country_code,
    )
    return _school_payload(school)


@router.get("/branding")
def get_branding(request: HttpRequest) -> dict[str, Any]:
    """The bound school's own branding. It never reads or writes the platform brand."""
    profile = services.view_school_profile(_principal(request), now=utcnow())
    return {"brand": _brand_payload(profile.brand)}


@router.put("/branding")
def update_branding(request: HttpRequest, payload: BrandingIn) -> dict[str, Any]:
    """Create or change the school's branding. Colours are accepted only as canonical ``#rrggbb``."""
    brand = services.manage_branding(
        _principal(request),
        now=utcnow(),
        logo_key=payload.logo_key,
        motto=payload.motto,
        primary_colour=payload.primary_colour,
        secondary_colour=payload.secondary_colour,
    )
    return _brand_payload(brand) or {}


@router.post("/onboarding/complete")
def complete_onboarding(request: HttpRequest) -> dict[str, Any]:
    """Finish onboarding: the bound school leaves its pre-active state for Active.

    Refused for any state that has already left onboarding, so a past-due, suspended or cancelled
    school is never reactivated here.
    """
    school = services.complete_onboarding(_principal(request), now=utcnow())
    return {"school_id": str(school.id), "status": school.status}
