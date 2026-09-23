"""School-local time for the attendance domain.

Attendance time is server-authoritative: the official event time is the server's clock, never a browser
timestamp. The *academic date* a record belongs to is the date in the school's own timezone, because a
school in ``Africa/Lagos`` marking at 00:30 local is marking the new day, not the previous UTC day.

``School.timezone`` exists (``platform_core.tenancy.models``) but until this module nothing read it. The
date is derived here, from that field, rather than from a hard-coded zone. A missing or unparseable zone
falls back to UTC and is not treated as the device's zone.
"""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from platform_core.tenancy.models import School

_FALLBACK = "UTC"


def school_timezone(school_id: UUID) -> str:
    """The school's configured IANA timezone, or ``UTC`` when it is unset or unknown."""
    configured = School.objects.filter(id=school_id).values_list("timezone", flat=True).first()
    return str(configured) if configured else _FALLBACK


def resolve_zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(_FALLBACK)


def school_local_datetime(now: datetime, school_id: UUID) -> datetime:
    """``now`` expressed in the school's timezone."""
    return now.astimezone(resolve_zone(school_timezone(school_id)))


def school_local_date(now: datetime, school_id: UUID) -> date:
    """The school-local academic date ``now`` falls on."""
    return school_local_datetime(now, school_id).date()
