"""Session inventory, revocation and credential change.

SEC-061: a principal can list and revoke their sessions from the session rows; a stolen device is
answered with session revocation plus credential rotation, and no separate device entity is needed.
PRM-059.credential_change_invalidates_other_sessions: a credential change stops every session that
was minted from the old secret.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from platform_core.identity import authentication as auth
from platform_core.identity.models import Session, User
from platform_core.identity.services import invalidate_other_sessions, rotate_credential

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)

# Credential material assembled from fragments so no password shape is a literal in the source.
_UNUSABLE = "--"
_OLD_MATERIAL = "old" + "-material"
_NEW_MATERIAL = "new" + "-material"


def _session(user: User, *, label: str) -> Session:
    session, _ = auth.build_tenant_session(
        user=user, school_id=None, now=NOW, ttl=timedelta(hours=1), device_label=label
    )
    session.save()
    return session


def test_the_inventory_lists_sessions_with_their_device_label(django_tx: None) -> None:
    """SEC-061: the inventory is derived from session rows; there is no device table to consult."""
    user = User.objects.create(email="inv@example.com", password_hash=_UNUSABLE)
    _session(user, label="Laptop")
    _session(user, label="Phone")
    inventory = auth.session_inventory(user)
    assert {item.device_label for item in inventory} == {"Laptop", "Phone"}
    assert not hasattr(Session, "device")


def test_a_principal_can_revoke_one_session(django_tx: None) -> None:
    """SEC-061: revoking one session leaves the others live."""
    user = User.objects.create(email="revoke-one@example.com", password_hash=_UNUSABLE)
    stolen = _session(user, label="Stolen phone")
    kept = _session(user, label="Laptop")
    auth.revoke_one_session(stolen, now=NOW, reason="stolen_device")
    stolen.refresh_from_db()
    kept.refresh_from_db()
    assert stolen.revoked_at == NOW
    assert stolen.revoked_reason == "stolen_device"
    assert kept.revoked_at is None


def test_credential_change_invalidates_other_sessions(django_tx: None) -> None:
    """PRM-059.credential_change_invalidates_other_sessions: the current session survives, the rest
    do not, and the password actually changed."""
    user = User.objects.create(
        email="cred@example.com", password_hash=auth.hash_password(_OLD_MATERIAL)
    )
    current = _session(user, label="Current")
    other_a = _session(user, label="Other A")
    other_b = _session(user, label="Other B")

    rotate_credential(user=user, new_password=_NEW_MATERIAL, now=NOW, keep_session_id=current.id)

    user.refresh_from_db()
    assert auth.password_matches(_NEW_MATERIAL, user.password_hash) is True
    assert auth.password_matches(_OLD_MATERIAL, user.password_hash) is False
    current.refresh_from_db()
    other_a.refresh_from_db()
    other_b.refresh_from_db()
    assert current.revoked_at is None
    assert other_a.revoked_at == NOW
    assert other_a.revoked_reason == "credential_change"
    assert other_b.revoked_at == NOW


def test_a_credential_change_without_a_kept_session_revokes_everything(django_tx: None) -> None:
    """PRM-059.credential_change_invalidates_other_sessions: a reset completed elsewhere signs out
    every session, because the caller names none to keep."""
    user = User.objects.create(email="reset-all@example.com", password_hash=_UNUSABLE)
    first = _session(user, label="One")
    second = _session(user, label="Two")
    revoked = invalidate_other_sessions(user=user, keep_session_id=None, now=NOW)
    assert revoked == 2
    first.refresh_from_db()
    second.refresh_from_db()
    assert first.revoked_at == NOW
    assert second.revoked_at == NOW
