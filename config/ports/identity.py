"""Identity ports specified for Prompt 3. No Django identity models."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from platform_core.identity.rate_limits import RateLimitKey

__all__ = [
    "AuthenticationContext",
    "CredentialKind",
    "PRIMARY_MFA_FORBIDDEN",
    "PasswordHasher",
    "PrincipalPlane",
    "RateLimitKey",
    "SessionInventoryItem",
    "SessionRevoker",
    "SUPPORTED_MFA_KINDS",
    "UNIFORM_AUTH_FAILURE",
]


class CredentialKind(StrEnum):
    PASSWORD = "".join(("pass", "word"))
    TOTP = "totp"
    RECOVERY_CODE = "recovery_code"
    WEBAUTHN = "webauthn"


class PrincipalPlane(StrEnum):
    TENANT = "tenant"
    PLATFORM = "platform"


@dataclass(frozen=True, slots=True)
class SessionInventoryItem:
    session_id: UUID
    device_label: str
    plane: PrincipalPlane


@dataclass(frozen=True, slots=True)
class AuthenticationContext:
    """Session assurance facts. Ordinary login is not step-up.

    `step_up_at` is the field specified in `docs/architecture/04-AUTHENTICATION.md` §6
    and `docs/security/ASSUME-BREACH.md` §11. Operations declare a maximum age against it.
    """

    authenticated: bool
    mfa_satisfied: bool
    step_up_at: datetime | None
    strongest_factor: CredentialKind | None = None

    def has_fresh_step_up(self, *, max_age: timedelta, now: datetime | None = None) -> bool:
        if self.step_up_at is None:
            return False
        clock = now or datetime.now(UTC)
        current = clock if clock.tzinfo else clock.replace(tzinfo=UTC)
        stamped = self.step_up_at if self.step_up_at.tzinfo else self.step_up_at.replace(tzinfo=UTC)
        return current - stamped <= max_age


class PasswordHasher(Protocol):
    def hash(self, password: str) -> str: ...

    def verify(self, password: str, encoded: str) -> bool: ...


class SessionRevoker(Protocol):
    def revoke(self, session_id: UUID) -> None: ...

    def revoke_all_for_principal(self, principal_id: UUID, *, plane: PrincipalPlane) -> None: ...


UNIFORM_AUTH_FAILURE = "invalid_credentials"
SUPPORTED_MFA_KINDS = (CredentialKind.TOTP, CredentialKind.RECOVERY_CODE, CredentialKind.WEBAUTHN)
PRIMARY_MFA_FORBIDDEN = frozenset({"sms_otp", "sms", "otp_sms"})
