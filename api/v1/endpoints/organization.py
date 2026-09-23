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
from ninja import File, Router, Schema, UploadedFile

from control_plane.subscriptions import services as subscription_services
from domains.academics import services as academics_services
from domains.attendance import services as attendance_services
from domains.enrollment import services as enrollment_services
from domains.organization import logo as logo_service
from domains.organization import services
from platform_core.authorization import security_context
from platform_core.common.errors import ForbiddenError, PayloadTooLargeError, UnauthorizedError
from platform_core.identity.authentication import utcnow
from platform_core.identity.rate_limits import RateLimitKey, default_rate_limiter
from platform_core.storage.runtime import binary_store

router = Router(tags=["organization"])

_ACTIVATION_KEYS = RateLimitKey("tenant")


class ActivationIn(Schema):
    code: str


class ProfileIn(Schema):
    name: str | None = None
    official_email: str | None = None
    official_phone: str | None = None
    official_website: str | None = None
    mission_statement: str | None = None
    address_line_1: str | None = None
    address_line_2: str | None = None
    address_locality: str | None = None
    address_region: str | None = None
    address_postal_code: str | None = None
    address_country_code: str | None = None


class BrandingIn(Schema):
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


def _declared_length(request: HttpRequest) -> int | None:
    """The request's own ``Content-Length``, when it declares a usable one."""
    raw = request.META.get("CONTENT_LENGTH", "")
    try:
        value = int(str(raw))
    except (TypeError, ValueError):
        return None
    return value if value >= 0 else None


def _school_payload(school: Any) -> dict[str, Any]:
    return {
        "id": str(school.id),
        "name": school.name,
        "slug": school.slug,
        "status": school.status,
        "official_email": school.official_email,
        "official_phone": school.official_phone,
        "official_website": school.official_website,
        "mission_statement": school.mission_statement,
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
        # The storage key is server-generated and never leaves the server; the client is given the
        # controlled public path instead, so it cannot name or reference another school's object.
        "logo_url": "/branding/logo" if brand.logo_key else "",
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
        mission_statement=payload.mission_statement,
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
    """Create or change the school's branding. Colours are accepted only as canonical ``#rrggbb``.

    The logo is deliberately not a body field: it is changed only through ``/branding/logo``, where the
    server validates the bytes and generates a tenant-bound key the client never chooses.
    """
    brand = services.manage_branding(
        _principal(request),
        now=utcnow(),
        motto=payload.motto,
        primary_colour=payload.primary_colour,
        secondary_colour=payload.secondary_colour,
    )
    return _brand_payload(brand) or {}


@router.post("/branding/logo")
def upload_branding_logo(request: HttpRequest, logo: File[UploadedFile]) -> dict[str, Any]:
    """Upload and bind a school logo through the server-side validated stored-image flow.

    The upload is decoded, bounded and re-encoded before it is stored, so a malformed or polyglot file
    never reaches storage. Authorization is the ordinary tenant branding permission; the key is derived
    from the bound school, not from the filename or any client field.

    Resource bounds are layered: a declared ``Content-Length`` larger than the largest possible logo
    request is refused before anything is read, the file's own declared size is checked next, and the
    read itself never pulls more than the accepted size plus one sentinel byte into memory - so a
    missing or dishonest length cannot force an unbounded read (SEC-038).
    """
    store = binary_store()
    if store is None:
        raise RuntimeError("logo storage is not configured")
    if not logo_service.within_request_bound(_declared_length(request)):
        raise PayloadTooLargeError("logo upload is not a supported image")
    if logo.size > logo_service.max_logo_bytes():
        raise PayloadTooLargeError("logo upload is not a supported image")
    brand = logo_service.upload_school_logo(
        _principal(request),
        data=logo_service.read_logo_upload(logo),
        now=utcnow(),
        storage=store,
    )
    return _brand_payload(brand) or {}


@router.delete("/branding/logo")
def delete_branding_logo(request: HttpRequest) -> dict[str, Any]:
    """Remove the school's logo and the stored object."""
    store = binary_store()
    if store is None:
        raise RuntimeError("logo storage is not configured")
    brand = logo_service.remove_school_logo(
        _principal(request),
        now=utcnow(),
        storage=store,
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


@router.get("/dashboard")
def owner_dashboard(request: HttpRequest) -> dict[str, Any]:
    """The initial operational summary for a bound school, composed from implemented domains only.

    Every metric is produced by the owning domain's authorized read: academics structure behind
    ``academics.view_structure`` and the people counts behind their own read codenames. A metric the
    caller may not read is omitted rather than fabricated or refused, so one unavailable count cannot
    fail the dashboard. The school, its branding and every count come from the bound tenant context, so
    a caller cannot name another school and no cross-tenant aggregate is reachable from here.
    """
    principal = _principal(request)
    now = utcnow()
    profile = services.view_school_profile(principal, now=now)

    structure = None
    try:
        structure = academics_services.overview(principal, now=now)
    except ForbiddenError:
        structure = None

    current_session: Any = None
    current_term: Any = None
    if structure is not None:
        for session in structure.sessions:
            if session.is_current:
                current_session = session
                break
        if current_session is not None:
            try:
                today = now.date()
                for term in academics_services.list_terms(
                    principal, session_id=current_session.id, now=now
                ):
                    if term.starts_on <= today <= term.ends_on:
                        current_term = term
                        break
            except ForbiddenError:
                current_term = None

    counts = enrollment_services.dashboard_counts(principal, now=now)
    attendance = attendance_services.owner_overview(principal, now=now)
    class_count = len(structure.classes) if structure is not None else None
    subject_count = len(structure.subjects) if structure is not None else None
    metrics: list[dict[str, Any]] = []
    for key, label, value in (
        ("students", "Students", counts.students),
        ("staff", "Staff", counts.staff),
        ("guardians", "Guardians", counts.guardians),
        ("classes", "Classes", class_count),
        ("subjects", "Subjects", subject_count),
    ):
        if value is not None:
            metrics.append({"key": key, "label": label, "value": value})
    if attendance is not None:
        # Genuine counts for the school's own local today, produced by the owning domain's authorized
        # summary read. Each state's label is the school's own, and UNMARKED is a real count of students
        # with no record yet, never silently folded into an absent total.
        for code, label, value in attendance.counts:
            metrics.append(
                {"key": f"attendance_{code}", "label": f"Today: {label}", "value": value}
            )
        metrics.append(
            {"key": "attendance_unmarked", "label": "Today: Unmarked", "value": attendance.unmarked}
        )

    attention: list[dict[str, Any]] = []
    if structure is not None and current_session is None:
        attention.append(
            {
                "key": "no_current_session",
                "label": "Set the current academic session",
                "href": "/app/academics/",
            }
        )
    if class_count == 0:
        attention.append(
            {"key": "no_classes", "label": "Add your first class", "href": "/app/academics/"}
        )
    if subject_count == 0:
        attention.append(
            {"key": "no_subjects", "label": "Add your first subject", "href": "/app/academics/"}
        )
    if current_session is not None and counts.students is not None:
        unplaced = enrollment_services.students_without_active_enrollment(
            principal, session_id=current_session.id, now=now
        )
        if unplaced is not None and unplaced > 0:
            attention.append(
                {
                    "key": "students_without_enrollment",
                    "label": (
                        "1 student has no placement this session"
                        if unplaced == 1
                        else f"{unplaced} students have no placement this session"
                    ),
                    "href": "/app/academics/",
                }
            )

    return {
        "school": _school_payload(profile.school),
        "brand": _brand_payload(profile.brand),
        "current_session": (
            {
                "id": str(current_session.id),
                "name": current_session.name,
                "starts_on": current_session.starts_on.isoformat(),
                "ends_on": current_session.ends_on.isoformat(),
            }
            if current_session is not None
            else None
        ),
        "current_term": (
            {
                "id": str(current_term.id),
                "name": current_term.name,
                "starts_on": current_term.starts_on.isoformat(),
                "ends_on": current_term.ends_on.isoformat(),
            }
            if current_term is not None
            else None
        ),
        "metrics": metrics,
        "attention": attention,
    }
