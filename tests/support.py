"""Shared test seeding helpers kept separate from the TEN-004/TEN-005 RLS-toggle harness.

Several suites need a tenant-owned membership row before they can log in. Writing that row requires the
tenant setting to be bound, because ``school_membership`` is under the row-level-security policy. That is
not the act TEN-004 describes: TEN-004 deliberately disables application scoping in the harness so that
row-level security *alone* is shown to hold, and TEN-005 is its companion. Binding the setting for a
legitimate fixture insert is ordinary test setup.

Keeping the bind here, rather than in the ``apply_rls``/``clear_rls`` toggle, lets each test cite the
obligation it actually proves instead of carrying a TEN-004 annotation it does not satisfy. This module is
not a ``test_*.py`` file, so it is not part of the isolation-suite toggle scan; it uses the same
``set_config`` primitive the database harness uses and never disables the policy.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from django.db import connection  # type: ignore[import-untyped]

from config.cipher import default_secret_cipher
from platform_core.identity import authentication as auth
from platform_core.identity.models import (
    MfaFactor,
    PlatformMfaFactor,
    PlatformPrincipal,
    SchoolMembership,
    User,
)

SETTING = "app.current_school_id"


def bind_tenant(school_id: UUID | None) -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT set_config(%s, %s, true)", [SETTING, str(school_id) if school_id else ""]
        )


def seed_member(
    user: Any, school: Any, *, status: str = SchoolMembership.Status.ACTIVE
) -> SchoolMembership:
    """Create an active membership for ``user`` in ``school`` under a bound tenant."""
    bind_tenant(school.id)
    try:
        return SchoolMembership.objects.create(
            user=user,
            school=school,
            person_type=SchoolMembership.PersonType.STAFF,
            status=status,
        )
    finally:
        bind_tenant(None)


def enroll_platform_totp(principal: PlatformPrincipal) -> str:
    """Attach a confirmed platform TOTP factor and return its plaintext secret for test codes.

    Platform MFA is mandatory at login, so a platform fixture that expects a session must enrol one.
    """
    secret = auth.generate_totp_secret()
    factor = PlatformMfaFactor(
        platform_principal=principal,
        type=PlatformMfaFactor.Type.TOTP,
        confirmed=False,
        secret_encrypted="",
    )
    auth.enroll_totp(factor, secret=secret, cipher=default_secret_cipher())
    factor.save()
    return secret


def enroll_user_totp(user: User) -> str:
    """Attach a confirmed tenant TOTP factor and return its plaintext secret for test codes."""
    secret = auth.generate_totp_secret()
    factor = MfaFactor(user=user, type=MfaFactor.Type.TOTP, confirmed=False, secret_encrypted="")
    auth.enroll_totp(factor, secret=secret, cipher=default_secret_cipher())
    factor.save()
    return secret


def totp_now(secret: str) -> str:
    """A current RFC 6238 code for a secret, computed against the server's clock."""
    return auth.totp_code(secret, timestamp=auth.utcnow().timestamp())
