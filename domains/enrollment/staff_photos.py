"""Staff photographs: the one canonical, private, tenant-bound image of a staff member (PD-068).

PD-068 fixes exactly one Staff photograph, owned by the Staff person rather than by a role or a
teaching post. It is ``SC-2`` CONFIDENTIAL and is not public: the bytes are written through a
domain-owned byte port, the client receives no stable URL, and the only path to the bytes is an
authorized API read that re-checks the caller can reach *this* staff member. Intake is the same
control the Student portrait and the ``SC-1`` logo path use - decode, bound the dimensions and pixels,
re-encode through the codec, SVG refused - and a replacement supersedes the previous row rather than
deleting it (ADR-0017), so exactly one current photograph exists however many responsibilities the
person holds.

Two callers may manage a staff photograph:

* the staff member themselves, updating their own portrait from their account area, proven by the
  profile's ``user`` being the acting principal's user - no codename is needed for a person to change
  their own photograph; and
* a manager holding ``staff.manage_profile``, the same authority that edits the employment record, for
  any staff member in the bound school.

Reading follows the same split: the person themselves, or a staff principal holding
``staff.view_directory`` for the directory and profile surfaces.
"""

from __future__ import annotations

from datetime import datetime
from typing import Protocol, cast
from uuid import UUID, uuid4

from django.db import transaction  # type: ignore[import-untyped]

from domains.enrollment import events
from domains.enrollment.events import SecurityEventSink
from domains.enrollment.models import StaffPhoto, StaffProfile
from domains.enrollment.photos import (
    max_photo_bytes,
    read_photo_upload,
    validate_student_photo,
)
from domains.enrollment.policies import authorize_tenant, require_staff_plane
from domains.enrollment.services import STAFF_MANAGE_PROFILE, _find
from platform_core.authorization.policies import Principal
from platform_core.common.errors import NotFoundError
from platform_core.storage.keys import tenant_object_key
from platform_core.tenancy.context import require_tenant

_PHOTO_DOMAIN = "staff-photo"


class StaffPhotoStorage(Protocol):
    """The byte store a staff photograph needs: put, read, remove. Structurally the student port."""

    def put(self, key: str, data: bytes, content_type: str) -> int: ...

    def get(self, key: str, content_type: str) -> bytes: ...

    def remove(self, key: str) -> None: ...


def is_self(principal: Principal, profile: StaffProfile) -> bool:
    """True when the acting principal is the staff member the profile belongs to."""
    return principal.user is not None and principal.user.id == profile.user_id


def require_staff_photo_read(principal: Principal, profile: StaffProfile, *, now: datetime) -> None:
    """The person reads their own photograph; anyone else needs the staff-directory authority."""
    require_staff_plane(principal)
    if is_self(principal, profile):
        return
    authorize_tenant(
        principal, "staff.view_directory", object_school_id=require_tenant().school_id, now=now
    )


def require_staff_photo_manage(
    principal: Principal, profile: StaffProfile, *, now: datetime
) -> None:
    """The person manages their own photograph; anyone else needs ``staff.manage_profile``."""
    require_staff_plane(principal)
    if is_self(principal, profile):
        return
    authorize_tenant(
        principal, STAFF_MANAGE_PROFILE, object_school_id=require_tenant().school_id, now=now
    )


def _profile(staff_profile_id: UUID) -> StaffProfile:
    return _find(StaffProfile, staff_profile_id)


def set_staff_photo(
    principal: Principal,
    *,
    staff_profile_id: UUID,
    data: bytes,
    now: datetime,
    storage: StaffPhotoStorage,
    events_sink: SecurityEventSink | None = None,
) -> StaffPhoto:
    """Store a new canonical photograph and supersede the previous one.

    The new object is written before the row so a failure leaves at most an unreferenced object, which
    is removed if the row write fails; the previous row is marked superseded in the same transaction and
    its object is kept because the record of what was on file is part of the person's history.
    """
    school_id = require_tenant().school_id
    profile = _profile(staff_profile_id)
    require_staff_photo_manage(principal, profile, now=now)
    validated = validate_student_photo(data)

    key = tenant_object_key(_PHOTO_DOMAIN, uuid4(), f"passport.{validated.extension}")
    storage.put(key, validated.data, validated.content_type)
    actor_id = principal.user.id if principal.user is not None else None
    try:
        with transaction.atomic():
            current = cast(
                "StaffPhoto | None",
                StaffPhoto.objects.filter(staff_profile_id=profile.id, superseded_at__isnull=True)
                .select_for_update()
                .first(),
            )
            if current is not None:
                current.superseded_at = now
                current.superseded_by = actor_id
                current.save(update_fields=["superseded_at", "superseded_by"])
            photo: StaffPhoto = StaffPhoto.objects.create(
                school_id=school_id,
                staff_profile_id=profile.id,
                object_key=key,
                content_type=validated.content_type,
                size_bytes=len(validated.data),
                width=validated.width,
                height=validated.height,
                uploaded_by=actor_id,
                uploaded_at=now,
            )
    except BaseException:
        storage.remove(key)
        raise
    events.emit(
        events_sink,
        events.STAFF_PHOTO_SET,
        occurred_at=now,
        school_id=school_id,
        actor_kind="tenant",
        actor_id=actor_id,
        entity_id=photo.id,
    )
    return photo


def current_staff_photo(staff_profile_id: UUID) -> StaffPhoto | None:
    """The staff member's current photograph row, or nothing. Tenant-scoped; no authorization here."""
    return cast(
        "StaffPhoto | None",
        StaffPhoto.objects.filter(
            staff_profile_id=staff_profile_id, superseded_at__isnull=True
        ).first(),
    )


def read_staff_photo(
    principal: Principal, *, staff_profile_id: UUID, now: datetime, storage: StaffPhotoStorage
) -> tuple[bytes, str] | None:
    """Read the current photograph bytes after the object rule, or nothing when none is set.

    The bytes are returned for the caller to stream; this module never mints a public URL. The read
    authority runs first, so a caller without it sees a uniform not-found and learns nothing about
    whether a photograph exists.
    """
    profile = _profile(staff_profile_id)
    require_staff_photo_read(principal, profile, now=now)
    photo = current_staff_photo(staff_profile_id)
    if photo is None:
        return None
    try:
        return storage.get(photo.object_key, photo.content_type), photo.content_type
    except (OSError, ValueError) as exc:
        raise NotFoundError("not found") from exc


__all__ = [
    "StaffPhotoStorage",
    "current_staff_photo",
    "is_self",
    "max_photo_bytes",
    "read_photo_upload",
    "read_staff_photo",
    "require_staff_photo_manage",
    "require_staff_photo_read",
    "set_staff_photo",
]
