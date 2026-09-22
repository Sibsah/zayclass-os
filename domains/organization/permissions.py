"""Organization domain permission declarations (ADR-0013).

Every permission is declared in the owning domain's ``permissions.py``; the kernel registry composes
these declarations at startup (``AppConfig.ready``). The canonical set is fixed by
``docs/security/PERMISSION-MATRIX.md`` sections 2 and 2.1, which is the authority this module mirrors.

Sensitivity mapping is from the matrix markers: ``[M]`` (MFA to hold) is ``is_sensitive`` and ``[U]``
(step-up to exercise) is ``requires_step_up``. ``view_school_profile`` is ordinary. The campus scope is
``campus``; every other operation acts on the school-wide object and is ``none``.
"""

from __future__ import annotations

from datetime import timedelta

from platform_core.authorization.permissions import PermissionSpec

# The kernel keeps a five-minute fresh-auth window for step-up operations; organization follows it so
# operator expectations do not depend on which domain owns the codename.
STEP_UP_MAX_AGE = timedelta(minutes=5)


def _step_up(codename: str, *, scope_kind: str, description: str) -> PermissionSpec:
    return PermissionSpec(
        codename,
        domain="organization",
        scope_kind=scope_kind,
        is_sensitive=True,
        requires_step_up=True,
        step_up_max_age=STEP_UP_MAX_AGE,
        description=description,
    )


ORGANIZATION_PERMISSIONS: tuple[PermissionSpec, ...] = (
    PermissionSpec(
        "organization.view_school_profile",
        domain="organization",
        scope_kind="none",
        is_delegable=True,
        description=(
            "Read the school's institutional identity, official contact data and branding as "
            "configured"
        ),
    ),
    _step_up(
        "organization.configure_school",
        scope_kind="none",
        description=(
            "Create or change the school's institutional identity and official contact data "
            "(canonical name, official email, official phone, official website, address)"
        ),
    ),
    _step_up(
        "organization.manage_campus",
        scope_kind="campus",
        description="Create or mutate campuses",
    ),
    _step_up(
        "organization.manage_branding",
        scope_kind="none",
        description="Create or change presentation branding (logo, motto, colours)",
    ),
    _step_up(
        "organization.complete_onboarding",
        scope_kind="none",
        description="Complete onboarding and transition the school out of its onboarding state",
    ),
)
