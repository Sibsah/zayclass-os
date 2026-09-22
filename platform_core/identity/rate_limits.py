"""Rate-limit policy for authentication surfaces.

These are pure, store-agnostic primitives: ``RateLimitKey`` builds the namespaces the counters live
in, ``LimitStatus`` is the decision, and ``RateLimiter`` is the port a deployment adapter implements.
The kernel never talks to a shared store directly; the adapter belongs to the composition root, so
tests can drive the same service against a deterministic in-memory limiter.

``RateLimitKey`` is re-exported from ``config.ports.identity`` so the public port and the
implementation cannot drift.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol
from uuid import UUID


class RateLimitKey:
    """Tenant-prefixed key builder for auth counters. SMS OTP is not modelled as primary MFA."""

    def __init__(self, prefix: str) -> None:
        self.prefix = prefix

    def for_login(self, *, school_id: UUID | None, account: str) -> str:
        tenant = str(school_id) if school_id is not None else "global"
        return f"{self.prefix}:rl:login:{tenant}:{account}"

    def for_reset(self, *, school_id: UUID | None, account: str) -> str:
        tenant = str(school_id) if school_id is not None else "global"
        return f"{self.prefix}:rl:reset:{tenant}:{account}"

    def for_account(self, *, account: str) -> str:
        """Cross-tenant account key. The same account is limited once regardless of school.

        A per-school key alone can be evaded by changing the school on the login form, so the
        account-wide limit is keyed without a tenant and applied alongside the per-school key.
        """
        return f"{self.prefix}:rl:account:{account}"

    def for_ip(self, *, address: str) -> str:
        """Cross-tenant source-address key. A single attacker rotating schools is still one source."""
        return f"{self.prefix}:rl:ip:{address}"

    def for_mfa(self, *, account: str) -> str:
        """MFA verification is a separate surface from password login (SEC-064)."""
        return f"{self.prefix}:rl:mfa:{account}"

    def for_recovery(self, *, account: str) -> str:
        """Recovery-code use is a separate surface from reset request and reset completion."""
        return f"{self.prefix}:rl:recovery:{account}"

    def for_activation(self, *, school_id: UUID | None, account: str) -> str:
        """Activation-code redemption is its own surface, keyed by the bound school and account.

        A dedicated namespace keeps a burst of failed provisioning codes from locking out login, and
        carries no part of the code itself.
        """
        tenant = str(school_id) if school_id is not None else "global"
        return f"{self.prefix}:rl:activation:{tenant}:{account}"

    def for_activation_source(self, *, address: str) -> str:
        """Cross-tenant source-address key for activation attempts by one origin."""
        return f"{self.prefix}:rl:activation-source:{address}"

    def for_owner_bootstrap(self, *, school_id: UUID | None, account: str) -> str:
        """Opening or advancing a pre-membership owner bootstrap (ADR-0025 section 12).

        Its own namespace keeps a burst against the bootstrap from locking out login, activation or
        password reset, and the key carries no part of the invitation, bootstrap or challenge secret.
        """
        tenant = str(school_id) if school_id is not None else "global"
        return f"{self.prefix}:rl:owner-bootstrap:{tenant}:{account}"

    def for_owner_bootstrap_challenge(self, *, school_id: UUID | None, account: str) -> str:
        """The email-control challenge is a separate surface from opening the bootstrap (SEC-064)."""
        tenant = str(school_id) if school_id is not None else "global"
        return f"{self.prefix}:rl:owner-bootstrap-challenge:{tenant}:{account}"

    def for_owner_bootstrap_source(self, *, address: str) -> str:
        """Cross-tenant source-address key: one origin is one source regardless of the school it names."""
        return f"{self.prefix}:rl:owner-bootstrap-source:{address}"

    def for_staff_claim(self, *, school_id: UUID | None, account: str) -> str:
        """Opening or advancing a pre-membership staff-claim context (PD-064).

        Its own namespace keeps a burst against the claim from locking out login, activation, password
        reset or the owner bootstrap, and the key carries no part of the invitation, claim or challenge
        secret.
        """
        tenant = str(school_id) if school_id is not None else "global"
        return f"{self.prefix}:rl:staff-claim:{tenant}:{account}"

    def for_staff_claim_challenge(self, *, school_id: UUID | None, account: str) -> str:
        """The staff email-control challenge is a separate surface from opening the claim."""
        tenant = str(school_id) if school_id is not None else "global"
        return f"{self.prefix}:rl:staff-claim-challenge:{tenant}:{account}"

    def for_staff_claim_source(self, *, address: str) -> str:
        """Cross-tenant source-address key: one origin is one source regardless of the school it names."""
        return f"{self.prefix}:rl:staff-claim-source:{address}"


@dataclass(frozen=True, slots=True)
class LimitStatus:
    allowed: bool
    remaining: int
    retry_after_seconds: int = 0


class RateLimiter(Protocol):
    def hit(self, key: str, *, limit: int, window: timedelta, now: datetime) -> LimitStatus: ...

    def reset(self, key: str) -> None: ...


@dataclass
class _Counter:
    count: int
    reset_at: datetime


class InMemoryRateLimiter:
    """A deterministic fixed-window limiter for tests and single-process development.

    Production uses a shared-store adapter so the counter is shared across workers; this class exists
    so the authentication service is exercised without that dependency and without timing
    sensitivity.
    """

    def __init__(self) -> None:
        self._counters: dict[str, _Counter] = {}

    def hit(self, key: str, *, limit: int, window: timedelta, now: datetime) -> LimitStatus:
        current = self._counters.get(key)
        if current is None or now >= current.reset_at:
            current = _Counter(count=0, reset_at=now + window)
            self._counters[key] = current
        current.count += 1
        if current.count > limit:
            retry = max(1, int((current.reset_at - now).total_seconds()))
            return LimitStatus(allowed=False, remaining=0, retry_after_seconds=retry)
        return LimitStatus(allowed=True, remaining=limit - current.count)

    def reset(self, key: str) -> None:
        self._counters.pop(key, None)


def utcnow() -> datetime:
    return datetime.now(UTC)


_DEFAULT_LIMITER = InMemoryRateLimiter()


def default_rate_limiter() -> RateLimiter:
    """The process-local limiter used until a shared-store adapter is wired.

    Production needs one counter shared across workers; this accessor is the single seam a deployment
    adapter replaces, so callers do not each construct their own counter set.
    """
    return _DEFAULT_LIMITER
