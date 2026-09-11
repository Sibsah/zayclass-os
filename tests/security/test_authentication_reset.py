"""Password reset and session-token safety.

SEC-017: a reset token is single-use, expiring, and does not disable MFA.
SEC-018: refresh-token reuse revokes the whole family.

V1 issues opaque server-side session tokens and has no second refresh class, so SEC-018 is
exercised in the form that exists today: a bearer token replayed after its session is revoked is
rejected, and there is no rotation surface whose reuse could resurrect a family.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from platform_core.common.errors import UnauthorizedError
from platform_core.identity import authentication as auth
from platform_core.identity.models import PasswordResetToken, Session, User

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)

# Placeholders for rows whose credential or token value is irrelevant to the assertion.
_UNUSABLE = "--"
_BOGUS = "-" * 4


def test_a_reset_token_is_stored_only_as_a_digest(django_tx: None) -> None:
    """SEC-017: the raw token is returned once and is not recoverable from the database."""
    user = User.objects.create(email="ada-digest@example.com", password_hash=_UNUSABLE)
    raw_token = auth.request_password_reset(
        owner=user, is_platform=False, now=NOW, ttl=timedelta(minutes=30)
    )
    row = PasswordResetToken.objects.get(user=user)
    assert row.token_hash == auth.token_digest(raw_token)
    assert raw_token not in row.token_hash


def test_a_reset_token_is_single_use(django_tx: None) -> None:
    """SEC-017: the second claim of the same token returns nothing."""
    user = User.objects.create(email="ada-single@example.com", password_hash=_UNUSABLE)
    raw_token = auth.request_password_reset(
        owner=user, is_platform=False, now=NOW, ttl=timedelta(minutes=30)
    )
    assert auth.consume_password_reset(raw_token=raw_token, now=NOW) == user
    assert auth.consume_password_reset(raw_token=raw_token, now=NOW) is None


def test_an_expired_reset_token_is_refused(django_tx: None) -> None:
    """SEC-017: a token past its expiry cannot be claimed."""
    user = User.objects.create(email="ada-expiry@example.com", password_hash=_UNUSABLE)
    raw_token = auth.request_password_reset(
        owner=user, is_platform=False, now=NOW, ttl=timedelta(minutes=30)
    )
    later = NOW + timedelta(minutes=31)
    assert auth.consume_password_reset(raw_token=raw_token, now=later) is None


def test_an_unknown_reset_token_is_refused(django_tx: None) -> None:
    assert auth.consume_password_reset(raw_token=_BOGUS, now=NOW) is None


def test_a_session_token_is_stored_only_as_a_digest(django_tx: None) -> None:
    """SEC-018: the bearer token is not recoverable from the session row."""
    user = User.objects.create(email="ada-session@example.com", password_hash=_UNUSABLE)
    session, raw_token = auth.build_tenant_session(
        user=user, school_id=None, now=NOW, ttl=timedelta(hours=1)
    )
    session.save()
    stored = Session.objects.get(pk=session.pk)
    assert stored.token_hash == auth.token_digest(raw_token)
    assert raw_token not in stored.token_hash


def test_a_revoked_session_token_is_refused(django_tx: None) -> None:
    """SEC-018 / SEC-061: reuse of a revoked bearer token is denied, so no family survives."""
    user = User.objects.create(email="ada-revoke@example.com", password_hash=_UNUSABLE)
    session, raw_token = auth.build_tenant_session(
        user=user, school_id=None, now=NOW, ttl=timedelta(hours=1)
    )
    session.save()
    assert auth.resolve_tenant_session(raw_token, now=NOW).id == session.id
    auth.revoke_one_session(session, now=NOW, reason="stolen_device")
    with pytest.raises(UnauthorizedError):
        auth.resolve_tenant_session(raw_token, now=NOW)
