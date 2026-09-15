"""Initial-owner invitation token generation and keyed hashing.

The invitation secret follows the same pattern PD-043 requires of School Activation Codes rather than
reinventing it: the plaintext is CSPRNG-generated with at least 128 bits of entropy, is returned once at
issuance, and is stored only as a keyed HMAC-SHA256 digest. It is never logged, never written to an
audit record and never persisted in a database column. The digest is keyed with ``SECRET_KEY`` for the
reason ``control_plane/subscriptions/codes.py`` states: a bearer token with a bare digest is enumerable
offline, and a keyed hash is not.

The token itself is a URL-safe string, not the twenty-character activation code: it is delivered by
link and never typed by a human, so the activation code's unambiguous alphabet and grouped presentation
do not apply. The trust properties -- CSPRNG, keyed digest, constant-time comparison, single use,
expiry, revocation -- are the same and are enforced by the invitation service, not by the format.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets

from django.conf import settings  # type: ignore[import-untyped]

# 32 random bytes carry 256 bits, comfortably above the 100-bit floor the activation code sets.
_TOKEN_BYTES = 32


class InvitationTokenError(ValueError):
    """A token could not be generated or hashed."""


def generate_invitation_token() -> str:
    """A fresh, high-entropy token. The only moment the plaintext should exist."""
    return secrets.token_urlsafe(_TOKEN_BYTES)


def invitation_token_digest(token: str) -> str:
    """Keyed hash of an invitation token. Callers store this and discard the plaintext."""
    if not token:
        raise InvitationTokenError("invitation token is empty")
    key = str(settings.SECRET_KEY).encode("utf-8")
    return hmac.new(key, token.encode("utf-8"), hashlib.sha256).hexdigest()


def digests_match(left: str, right: str) -> bool:
    """Constant-time comparison of two stored digests."""
    return hmac.compare_digest(left, right)
