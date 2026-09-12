"""Subscription activation-code generation and keyed hashing.

A code is generated from a CSPRNG, carries at least 100 bits of entropy, and is stored only as a keyed
HMAC-SHA256 digest. The plaintext is returned once, at issuance, and is never logged, never serialised
into an audit record and never written to a database column.

The alphabet omits ``I``, ``O``, ``0`` and ``1`` so a code read over the telephone or copied by hand
does not depend on a font. The digest is keyed with ``SECRET_KEY`` for the same reason the recovery
codes are (``platform_core/identity/authentication.py``): a short code with a bare digest is
enumerable offline, and a keyed hash is not.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets

from django.conf import settings  # type: ignore[import-untyped]

# 32 characters, no confusable glyphs. 20 characters carry 100 bits; expressed in five groups of four.
_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_CODE_LENGTH = 20
_GROUP_SIZE = 4


class ActivationCodeError(ValueError):
    """A code could not be generated or normalised."""


def generate_activation_code() -> str:
    """A fresh, human-typeable code. The only time the plaintext should exist."""
    raw = "".join(secrets.choice(_ALPHABET) for _ in range(_CODE_LENGTH))
    return "-".join(raw[i : i + _GROUP_SIZE] for i in range(0, _CODE_LENGTH, _GROUP_SIZE))


def normalize_activation_code(code: str) -> str:
    """Strip separators and case so a user may type ``abcd efgh`` for ``ABCD-EFGH``.

    A character outside the alphabet is preserved rather than silently dropped: a normalised value is
    hashed, and discarding an unexpected character would make two different typed codes collide onto
    one digest. Redemption rejects a code that does not normalise to the expected shape.
    """
    compact = "".join(ch for ch in code.upper() if ch not in "- _\t")
    if len(compact) != _CODE_LENGTH or any(ch not in _ALPHABET for ch in compact):
        raise ActivationCodeError("activation code is not well formed")
    return compact


def activation_code_digest(code: str) -> str:
    """Keyed hash of a normalised code. Never hash the raw, un-normalised string."""
    normalized = normalize_activation_code(code)
    key = str(settings.SECRET_KEY).encode("utf-8")
    return hmac.new(key, normalized.encode("ascii"), hashlib.sha256).hexdigest()
