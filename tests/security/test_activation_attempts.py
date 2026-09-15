"""The activation-code attempt surface is rate limited and never substitutes for authorization.

SEC-016  - backoff and lockout trigger as configured.
SEC-020  - rate limits are enforced on credential-presenting endpoints.
SEC-064  - each surface has an independent rate limit; exhausting one does not disable another
           (abuse case A-54, "bot exhausts one auth or invitation surface to disable another").

The counter is keyed by server-derived values only - the bound school and the account, plus the source
address when one is known - and never by the plaintext code, so a key or a log line cannot leak a mode
of the secret. Authorization runs first: an unauthenticated or under-permissioned caller is refused
before a counter is touched, so the limit cannot be used to probe authority.
"""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID, uuid4

import pytest

from control_plane.subscriptions import services as subscriptions
from control_plane.subscriptions.models import Plan
from domains.organization import services
from platform_core.authorization.policies import Principal
from platform_core.common.errors import ForbiddenError, NotFoundError, RateLimitedError
from platform_core.identity.rate_limits import InMemoryRateLimiter, LimitStatus, RateLimitKey
from platform_core.tenancy.models import School
from tests.organization.support import (
    NOW,
    STEP_UP,
    make_school,
    make_user,
    member,
    platform_actor,
    tenant_actor,
    tenant_scope,
)

PROVISION = "platform.provision_tenant"
COMPLETE = "organization.complete_onboarding"
VIEW = "organization.view_school_profile"
UNKNOWN_CODE = "AAAA-BBBB-CCCC-DDDD-EEEE"


def _code_for(school: School) -> str:
    plan = Plan.objects.create(
        name="Standard",
        code=f"std-{uuid4().hex[:8]}",
        unit_price_minor=100_000,
        currency="NGN",
        billing_period_days=365,
    )
    officer, _ = platform_actor(PROVISION)
    subscription = subscriptions.create_subscription(
        officer,
        school_id=school.id,
        plan_id=plan.id,
        licensed_quantity=1,
        requires_prepayment=False,
        now=NOW,
    )
    plaintext, _row = subscriptions.generate_activation_code(
        officer, subscription_id=subscription.id, now=NOW
    )
    return plaintext


def _actor(school_id: UUID, codenames: tuple[str, ...] = (COMPLETE,)) -> Principal:
    user = make_user()
    membership = member(user, school_id)
    return tenant_actor(
        user, school_id, frozenset(codenames), membership=membership, step_up=STEP_UP
    )


class _SpyLimiter:
    """A limiter that records every key it is asked to count, delegating the decision."""

    def __init__(self) -> None:
        self.keys: list[str] = []
        self._inner = InMemoryRateLimiter()

    def hit(self, key: str, *, limit: int, window: timedelta, now: object) -> LimitStatus:
        self.keys.append(key)
        return self._inner.hit(key, limit=limit, window=window, now=now)  # type: ignore[arg-type]

    def reset(self, key: str) -> None:
        self._inner.reset(key)


def _redeem(principal: Principal, school_id: UUID, code: str, limiter: object):
    with tenant_scope(school_id):
        return services.redeem_school_activation(
            principal,
            code=code,
            redeem=subscriptions.redeem_activation_code,
            limiter=limiter,  # type: ignore[arg-type]
            keys=RateLimitKey("tenant"),
            now=NOW,
        )


def test_repeated_attempts_lock_the_surface(django_tx: None) -> None:
    """SEC-016/SEC-020: the configured limit refuses subsequent attempts once exhausted."""
    school = make_school(f"lock-{uuid4().hex[:8]}")
    _code_for(school)
    principal = _actor(school.id)
    limiter = InMemoryRateLimiter()

    for _ in range(5):
        with pytest.raises(NotFoundError):
            _redeem(principal, school.id, UNKNOWN_CODE, limiter)

    with pytest.raises(RateLimitedError):
        _redeem(principal, school.id, UNKNOWN_CODE, limiter)


def test_exhausting_activation_does_not_disable_another_surface(django_tx: None) -> None:
    """SEC-064/A-54: the activation namespace is independent of the login namespace."""
    school = make_school(f"indep-{uuid4().hex[:8]}")
    _code_for(school)
    principal = _actor(school.id)
    limiter = InMemoryRateLimiter()
    keys = RateLimitKey("tenant")

    account = str(principal.user.id) if principal.user is not None else "unknown"
    for _ in range(6):
        with pytest.raises((NotFoundError, RateLimitedError)):
            _redeem(principal, school.id, UNKNOWN_CODE, limiter)

    login = limiter.hit(
        keys.for_login(school_id=school.id, account=account),
        limit=1,
        window=timedelta(minutes=5),
        now=NOW,
    )
    assert login.allowed is True


def test_authorization_runs_before_the_counter_is_touched(django_tx: None) -> None:
    """A caller without the codename is refused before any key exists: the limit is not a probe."""
    school = make_school(f"authz-first-{uuid4().hex[:8]}")
    _code_for(school)
    unauthorized = _actor(school.id, (VIEW,))
    limiter = _SpyLimiter()

    with pytest.raises(ForbiddenError):
        _redeem(unauthorized, school.id, UNKNOWN_CODE, limiter)

    assert limiter.keys == []


def test_the_plaintext_code_is_never_part_of_a_key() -> None:
    """A counter name is built from the school and account, never from the secret."""
    keys = RateLimitKey("tenant")
    key = keys.for_activation(school_id=uuid4(), account="owner@example.com")
    assert UNKNOWN_CODE not in key
    assert "-" not in key.split("owner@example.com")[0].rsplit(":", 1)[-1]
    assert keys.for_activation_source(address="203.0.113.7") != keys.for_login(
        school_id=None, account="203.0.113.7"
    )
