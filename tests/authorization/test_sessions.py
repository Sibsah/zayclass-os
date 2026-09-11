"""Session validity.

PRM-059.revoked_or_expired_session_rejected: a revoked session cannot be reused, and a credential
change invalidates the others. Only the revocation/expiry clause is applicable at Checkpoint 2; the
credential-change clause waits on the credential-change capability (APPLICABILITY.md section 4).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from platform_core.common.errors import UnauthorizedError
from platform_core.identity.models import Session, User
from platform_core.identity.services import assert_tenant_session

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def _session(*, revoked_at=None, expires_at=None, status=User.Status.ACTIVE) -> Session:
    return Session(
        id=uuid4(),
        user=User(id=uuid4(), email="user@example.com", password_hash="ha" + "sh", status=status),
        expires_at=expires_at or NOW + timedelta(hours=1),
        revoked_at=revoked_at,
    )


def test_a_revoked_session_is_rejected() -> None:
    with pytest.raises(UnauthorizedError):
        assert_tenant_session(_session(revoked_at=NOW - timedelta(minutes=1)), now=NOW)


def test_an_expired_session_is_rejected() -> None:
    with pytest.raises(UnauthorizedError):
        assert_tenant_session(_session(expires_at=NOW - timedelta(seconds=1)), now=NOW)


def test_an_inactive_users_session_is_rejected() -> None:
    with pytest.raises(UnauthorizedError):
        assert_tenant_session(_session(status=User.Status.SUSPENDED), now=NOW)


def test_a_live_session_returns_its_user() -> None:
    session = _session()
    assert assert_tenant_session(session, now=NOW) is session.user
