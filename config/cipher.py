"""Secret encryption adapter for MFA material.

The kernel states the port (``SecretCipher``) and must not know how encryption is done. This module is
the composition root, so it may name the library. TOTP secrets are encrypted at rest and decrypted only
for the duration of a verification call; the plaintext never reaches a log, an error or a serialiser.
"""

from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings  # type: ignore[import-untyped]


class SecretCipherError(Exception):
    """Raised when stored secret material cannot be decrypted."""


def _derive_key(secret: str) -> bytes:
    return base64.urlsafe_b64encode(hashlib.sha256(secret.encode("utf-8")).digest())


class FernetSecretCipher:
    """Authenticated encryption for secrets at rest, keyed from the deployment secret.

    A message authentication code is part of the construction, so a tampered ciphertext fails closed
    rather than decrypting to a wrong secret.
    """

    def __init__(self, key: bytes) -> None:
        self._fernet = Fernet(key)

    @classmethod
    def from_secret(cls, secret: str) -> FernetSecretCipher:
        return cls(_derive_key(secret))

    def encrypt(self, plaintext: str) -> str:
        return self._fernet.encrypt(plaintext.encode("utf-8")).decode("ascii")

    def decrypt(self, token: str) -> str:
        try:
            return self._fernet.decrypt(token.encode("ascii")).decode("utf-8")
        except (InvalidToken, ValueError) as exc:
            raise SecretCipherError("secret material is not decryptable") from exc


def default_secret_cipher() -> FernetSecretCipher:
    return FernetSecretCipher.from_secret(str(settings.SECRET_KEY))
