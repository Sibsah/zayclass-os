"""Authentication security limits survive a tenant switch.

SEC-020: rate limits are enforced on authentication endpoints.
SEC-016: progressive backoff and lockout trigger as configured.
SEC-061:SEC-064: each authentication surface has an independent limit.
TEN-018: every cache key is tenant-prefixed.

A limiter keyed only by school can be evaded by changing the school on the login form, so the
per-school key is paired with an account-wide and a source-address key that carry no tenant. These
assertions are the contract of the identity port; the authentication service that applies them is
Prompt 5, which is why the SEC rows remain SPECIFIED in the applicability map.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from config.ports.identity import RateLimitKey
from platform_core.common.errors import RateLimitedError
from platform_core.identity.authentication import (
    AuthPolicy,
    consume_login_attempt,
    consume_surface_attempt,
)
from platform_core.identity.rate_limits import InMemoryRateLimiter

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def _schools() -> tuple[UUID, UUID]:
    return uuid4(), uuid4()


def test_the_per_school_login_key_differs_by_school() -> None:
    """TEN-018: the per-school bucket is tenant-prefixed, so it cannot collide across schools."""
    limiter = RateLimitKey("app")
    school_a, school_b = _schools()
    assert limiter.for_login(school_id=school_a, account="ada") != limiter.for_login(
        school_id=school_b, account="ada"
    )


def test_the_account_key_is_identical_across_schools() -> None:
    """SEC-020: changing the school does not reset the account-wide limit."""
    limiter = RateLimitKey("app")
    school_a, school_b = _schools()
    account_key = limiter.for_account(account="ada")
    assert account_key == "app:rl:account:ada"
    assert str(school_a) not in account_key
    assert str(school_b) not in account_key
    assert account_key == limiter.for_account(account="ada")


def test_the_account_key_is_not_a_school_scoped_key() -> None:
    """SEC-020: the account bucket is independent of any per-school bucket."""
    limiter = RateLimitKey("app")
    school_a, _ = _schools()
    assert limiter.for_account(account="ada") != limiter.for_login(
        school_id=school_a, account="ada"
    )


def test_the_source_address_key_is_not_tenant_scoped() -> None:
    """SEC-020: one attacker rotating schools from one address is still one source."""
    limiter = RateLimitKey("app")
    assert limiter.for_ip(address="203.0.113.7") == "app:rl:ip:203.0.113.7"


def test_login_and_reset_limits_are_independent_surfaces() -> None:
    """SEC-061:SEC-064: exhausting login must not disable password reset."""
    limiter = RateLimitKey("app")
    school_a, _ = _schools()
    login = limiter.for_login(school_id=school_a, account="ada")
    reset = limiter.for_reset(school_id=school_a, account="ada")
    assert login != reset


def test_mfa_and_recovery_are_independent_surfaces() -> None:
    """SEC-064: MFA verification and recovery-code use are separate surfaces."""
    limiter = RateLimitKey("app")
    school_a, _ = _schools()
    assert (
        len(
            {
                limiter.for_login(school_id=school_a, account="ada"),
                limiter.for_reset(school_id=school_a, account="ada"),
                limiter.for_mfa(account="ada"),
                limiter.for_recovery(account="ada"),
            }
        )
        == 4
    )


def test_the_account_limit_locks_out_after_the_configured_number() -> None:
    """SEC-016: the account-wide counter refuses once the configured limit is exceeded."""
    limiter = InMemoryRateLimiter()
    keys = RateLimitKey("app")
    for _ in range(3):
        consume_login_attempt(limiter, keys, account="ada", now=NOW, policy=_policy(3))
    with pytest.raises(RateLimitedError) as error:
        consume_login_attempt(limiter, keys, account="ada", now=NOW, policy=_policy(3))
    assert error.value.retry_after_seconds >= 1


def test_exhausting_login_does_not_disable_the_mfa_surface() -> None:
    """SEC-064: a bot that exhausts login cannot thereby disable MFA verification or recovery."""
    limiter = InMemoryRateLimiter()
    keys = RateLimitKey("app")
    for _ in range(2):
        consume_login_attempt(limiter, keys, account="ada", now=NOW, policy=_policy(2))
    with pytest.raises(RateLimitedError):
        consume_login_attempt(limiter, keys, account="ada", now=NOW, policy=_policy(2))
    consume_surface_attempt(
        limiter,
        keys.for_mfa(account="ada"),
        limit=2,
        window=timedelta(minutes=5),
        now=NOW,
        surface="mfa",
    )
    consume_surface_attempt(
        limiter,
        keys.for_recovery(account="ada"),
        limit=2,
        window=timedelta(minutes=5),
        now=NOW,
        surface="recovery",
    )


def _policy(account_login_limit: int):
    return AuthPolicy(account_login_limit=account_login_limit)
