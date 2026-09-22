"""Tenant-plane staff identity endpoints: invitations, responsibilities, photographs and assignments.

The proprietor-facing half of PD-064 and PD-068. Every handler is thin: it resolves the authenticated
tenant session to a policy principal (or ``None`` for the unauthenticated invitation-acceptance path),
calls exactly one domain service, and serialises the result. No handler queries the ORM, decides a
permission or reads a school id from the body (ARC-006; ADR-0013). The bound school comes from the
resolved tenant context, so an invitation issued for one school cannot be accepted into another
(CRITICAL SECURITY PRINCIPLE).

Invitation verification and acceptance are reachable without a session because a newly invited person
has none; the tenant is resolved from the host, and the domain service is the authority on whether the
token, its expiry and the recipient are valid. The invitation list, issuance, delegation, photographs
and assignments all require an authenticated principal and enforce their codenames in the domain.
"""

from __future__ import annotations

from typing import Any, cast
from uuid import UUID

from django.http import HttpRequest, HttpResponse  # type: ignore[import-untyped]
from ninja import File, Router, Schema, UploadedFile

from domains.academics import services as academics_services
from domains.enrollment import delegation as delegation_service
from domains.enrollment import staff_claim as staff_claim_service
from domains.enrollment import staff_invitations as invitations_service
from domains.enrollment import staff_photos as staff_photos_service
from platform_core.authorization import security_context
from platform_core.common.errors import NotFoundError, UnauthorizedError
from platform_core.identity.authentication import utcnow
from platform_core.storage.runtime import private_image_store

router = Router(tags=["staff-identity"])


class StaffInvitationIn(Schema):
    recipient_email: str
    first_name: str
    last_name: str
    reason: str
    job_title: str = ""
    category: str = "academic"
    employee_number: str = ""
    personal_phone: str = ""
    role_ids: list[UUID] | None = None
    staff_profile_id: UUID | None = None


class StaffInvitationAcceptIn(Schema):
    token: str
    password: str | None = None


class InvitationTokenIn(Schema):
    token: str


class ResponsibilityIn(Schema):
    membership_id: UUID
    role_id: UUID
    reason: str


def _require_session(request: HttpRequest) -> Any:
    session = getattr(request, "auth_session", None)
    if session is None:
        raise UnauthorizedError("Authentication required")
    return session


def _bound_school_id(request: HttpRequest) -> UUID:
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


def _optional_principal(request: HttpRequest) -> Any:
    session = getattr(request, "auth_session", None)
    if session is None:
        return None
    school_id = getattr(request, "active_school_id", None) or getattr(
        getattr(request, "tenant", None), "school_id", None
    )
    if school_id is None:
        return None
    return security_context.tenant_principal_from_session(
        session=session, school_id=school_id, now=utcnow()
    )


def _image_store() -> Any:
    store = private_image_store()
    if store is None:
        raise RuntimeError("staff photo storage is not configured")
    return store


def _invitation_payload(view: invitations_service.StaffInvitationView) -> dict[str, Any]:
    return {
        "invitation_id": str(view.invitation_id),
        "recipient_email": view.recipient_email,
        "first_name": view.first_name,
        "last_name": view.last_name,
        "job_title": view.job_title,
        "category": view.category,
        "expires_at": view.expires_at.isoformat(),
        "responsibilities": list(view.responsibilities),
    }


@router.post("/staff/invitations")
def issue_staff_invitation(request: HttpRequest, payload: StaffInvitationIn) -> dict[str, Any]:
    """Issue a single-use staff invitation. The recipient is named by email, never by a user id."""
    issued = invitations_service.issue_staff_invitation(
        _principal(request),
        recipient_email=payload.recipient_email,
        first_name=payload.first_name,
        last_name=payload.last_name,
        reason=payload.reason,
        now=utcnow(),
        job_title=payload.job_title,
        category=payload.category,
        employee_number=payload.employee_number,
        personal_phone=payload.personal_phone,
        role_ids=list(payload.role_ids or []),
        staff_profile_id=payload.staff_profile_id,
    )
    # The invitation exists at this point. The security email is submitted afterwards and its honest
    # state (ADR-0020: a submission is never a delivery) is reported to the issuer, so the browser can
    # say "email submitted" or "created but the email could not be sent" instead of claiming delivery.
    delivery = staff_claim_service.notify_staff_invitation(
        host=request.get_host(),
        recipient_email=issued.invitation.recipient_email,
        token=issued.token,
        now=utcnow(),
    )
    return {
        "invitation_id": str(issued.invitation.id),
        "recipient_email": issued.invitation.recipient_email,
        "token": issued.token,
        "claim_url": staff_claim_service.staff_claim_link(
            host=request.get_host(), token=issued.token
        ),
        "expires_at": issued.invitation.expires_at.isoformat(),
        "delivery_state": delivery.value,
    }


@router.post("/staff/invitations/verify")
def verify_staff_invitation(request: HttpRequest, payload: InvitationTokenIn) -> dict[str, Any]:
    """Resolve a pending invitation for the acceptance screen. Grants no authority."""
    view = invitations_service.verify_staff_invitation(
        _optional_principal(request), token=payload.token, now=utcnow()
    )
    return _invitation_payload(view)


@router.post("/staff/invitations/accept")
def accept_staff_invitation(
    request: HttpRequest, payload: StaffInvitationAcceptIn
) -> dict[str, Any]:
    """Accept an invitation: bind or create the user, membership, profile and responsibilities."""
    accepted = invitations_service.accept_staff_invitation(
        _optional_principal(request),
        token=payload.token,
        password=payload.password,
        now=utcnow(),
    )
    return {
        "invitation_id": str(accepted.invitation.id),
        "staff_profile_id": str(accepted.staff_profile.id),
        "membership_id": str(accepted.membership.id),
        "created_user": accepted.created_user,
    }


@router.post("/staff/invitations/{invitation_id}/photo")
def set_staff_invitation_photo(
    request: HttpRequest, invitation_id: UUID, file: File[UploadedFile]
) -> dict[str, Any]:
    """Attach the optional initial photograph to a pending invitation, before acceptance."""
    invitation = invitations_service.set_staff_invitation_photo(
        _principal(request),
        invitation_id=invitation_id,
        data=staff_photos_service.read_photo_upload(file),
        now=utcnow(),
        storage=_image_store(),
    )
    return {
        "invitation_id": str(invitation.id),
        "has_photo": bool(invitation.initial_photo_key),
    }


@router.get("/staff/responsibilities/roles")
def list_delegable_roles(request: HttpRequest) -> dict[str, Any]:
    """The roles the principal may actually delegate, for the responsibility picker."""
    roles = delegation_service.list_delegable_roles(_principal(request), now=utcnow())
    return {"roles": [{"id": str(role.id), "name": role.name} for role in roles]}


@router.post("/staff/responsibilities")
def assign_responsibility(request: HttpRequest, payload: ResponsibilityIn) -> dict[str, Any]:
    """Assign one responsibility bundle, enforcing the ADR-0024 ceiling server-side."""
    assignment = delegation_service.assign_responsibility(
        _principal(request),
        membership_id=payload.membership_id,
        role_id=payload.role_id,
        reason=payload.reason,
        now=utcnow(),
    )
    return {"assignment_id": str(assignment.id), "role_id": str(assignment.role_id)}


@router.post("/staff/{staff_profile_id}/photo")
def set_staff_photo(
    request: HttpRequest, staff_profile_id: UUID, file: File[UploadedFile]
) -> dict[str, Any]:
    """Set the canonical staff photograph. The person may update their own; a manager needs the codename."""
    photo = staff_photos_service.set_staff_photo(
        _principal(request),
        staff_profile_id=staff_profile_id,
        data=staff_photos_service.read_photo_upload(file),
        now=utcnow(),
        storage=_image_store(),
    )
    return {
        "content_type": photo.content_type,
        "size_bytes": photo.size_bytes,
        "width": photo.width,
        "height": photo.height,
        "classification": photo.classification,
        "uploaded_at": photo.uploaded_at.isoformat(),
    }


@router.get("/staff/{staff_profile_id}/photo")
def read_staff_photo(request: HttpRequest, staff_profile_id: UUID) -> HttpResponse:
    """Stream the canonical staff photograph after the read rule, or a non-disclosing not-found."""
    result = staff_photos_service.read_staff_photo(
        _principal(request), staff_profile_id=staff_profile_id, now=utcnow(), storage=_image_store()
    )
    if result is None:
        raise NotFoundError("not found")
    data, content_type = result
    response = HttpResponse(data, content_type=content_type)
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@router.get("/staff/{staff_profile_id}/assignments")
def list_staff_assignments(request: HttpRequest, staff_profile_id: UUID) -> dict[str, Any]:
    """The staff member's current subject/class teaching assignments and class supervision."""
    principal = _principal(request)
    now = utcnow()
    teaching = [
        assignment
        for assignment in academics_services.list_teacher_assignments(
            principal, session_id=None, now=now
        )
        if assignment.staff_id == staff_profile_id
    ]
    supervision = [
        assignment
        for assignment in academics_services.list_class_teacher_assignments(
            principal, session_id=None, now=now
        )
        if assignment.staff_id == staff_profile_id
    ]
    return {
        "teaching": [
            {
                "id": str(assignment.id),
                "subject": assignment.subject_class_assignment.subject.name,
                "class": assignment.subject_class_assignment.school_class.name,
                "arm": (
                    assignment.subject_class_assignment.arm.name
                    if assignment.subject_class_assignment.arm_id
                    else None
                ),
                "session": assignment.subject_class_assignment.session.name,
                "term": assignment.term.name if assignment.term_id else None,
            }
            for assignment in teaching
        ],
        "supervision": [
            {
                "id": str(assignment.id),
                "class": assignment.school_class.name,
                "arm": assignment.arm.name if assignment.arm_id else None,
                "session": assignment.session.name,
            }
            for assignment in supervision
        ],
    }
