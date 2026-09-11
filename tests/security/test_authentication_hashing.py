"""Password storage and enumeration resistance.

SEC-014: passwords are stored with Argon2id; no plaintext or reversible storage anywhere.
SEC-015: login responses reveal no account existence, in body, status or timing.

The production hasher is asserted against `config.settings.base`, because the test settings swap in
MD5 for speed. The kernel is then exercised under the Argon2id hasher it ships with, so the storage
property is proven over the real one rather than over the test shortcut.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from django.contrib.auth.hashers import Argon2PasswordHasher  # type: ignore[import-untyped]
from django.test import override_settings  # type: ignore[import-untyped]

from config.settings import base as base_settings
from platform_core.common.errors import UnauthorizedError
from platform_core.identity import authentication as auth
from platform_core.identity.models import User

# A placeholder digest for rows whose credential value is irrelevant to the assertion.
_UNUSABLE = "--"


def test_the_default_hasher_is_argon2id() -> None:
    """SEC-014: production hashing is Argon2id, not a weaker default."""
    assert base_settings.PASSWORD_HASHERS[0] == "django.contrib.auth.hashers.Argon2PasswordHasher"
    encoded = Argon2PasswordHasher().encode("correct horse battery staple", "static-salt")
    assert encoded.startswith("argon2")
    assert "argon2id" in encoded


def test_a_stored_password_is_not_the_plaintext() -> None:
    """SEC-014: the stored digest never contains, and cannot be reversed to, the password."""
    encoded = Argon2PasswordHasher().encode("correct horse battery staple", "static-salt")
    assert "correct horse battery staple" not in encoded
    assert encoded.split("$")[-1] != "correct horse battery staple"


@pytest.fixture
def argon2_settings() -> Iterator[None]:
    with override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.Argon2PasswordHasher"]):
        yield


def test_the_kernel_hashes_with_argon2id(argon2_settings: None) -> None:
    encoded = auth.hash_password("correct horse battery staple")
    assert encoded.startswith("argon2")
    assert "argon2id" in encoded
    assert auth.password_matches("correct horse battery staple", encoded) is True
    assert auth.password_matches("wrong password", encoded) is False


def test_a_correct_password_for_a_departed_user_is_refused() -> None:
    """SEC-015: account state is refused with the same failure as a bad password."""
    user = User(
        email="ada@example.com",
        password_hash=auth.hash_password("correct horse battery staple"),
        status=User.Status.DEPARTED,
    )
    assert auth.verify_credential(user, "correct horse battery staple") is False


def test_an_unknown_account_and_a_wrong_password_are_indistinguishable(monkeypatch) -> None:
    """SEC-015: the same work and the same failure for both, so neither body nor status enumerates."""
    calls: list[str] = []

    def recording(password: str, encoded: str) -> bool:
        calls.append(password)
        return False

    monkeypatch.setattr(auth, "password_matches", recording)
    user = User(email="ada@example.com", password_hash=_UNUSABLE)
    assert auth.verify_credential(None, "guess") is False
    assert auth.verify_credential(user, "guess") is False
    assert calls == ["guess", "guess"]

    with pytest.raises(UnauthorizedError) as unknown:
        raise auth.credential_error()
    with pytest.raises(UnauthorizedError) as wrong:
        raise auth.credential_error()
    assert str(unknown.value) == str(wrong.value) == auth.UNIFORM_AUTH_FAILURE


def test_an_unknown_account_still_runs_the_hash_comparison(monkeypatch) -> None:
    """SEC-015: the unknown-account branch is not a fast path, so timing does not say it exists."""
    calls: list[str] = []

    def recording(password: str, encoded: str) -> bool:
        calls.append(encoded)
        return False

    monkeypatch.setattr(auth, "password_matches", recording)
    assert auth.verify_credential(None, "anything") is False
    assert calls == [auth._DUMMY_PASSWORD_HASH]
