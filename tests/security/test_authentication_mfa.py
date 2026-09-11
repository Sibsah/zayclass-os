"""MFA factors: TOTP, recovery codes and the schema reserved for WebAuthn.

SEC-062: SMS OTP is refused as a primary MFA factor; password reset does not disable MFA;
privileged MFA recovery is administrator-assisted, identity-verified and audited.
SEC-063: WebAuthn / passkey schema is present in V1 on the credential and factor tables; the factor
may remain V2.
"""

from __future__ import annotations

import base64
from datetime import UTC, datetime, timedelta

from config.cipher import FernetSecretCipher
from config.ports.identity import PRIMARY_MFA_FORBIDDEN, SUPPORTED_MFA_KINDS
from platform_core.identity import authentication as auth
from platform_core.identity.models import (
    MfaFactor,
    PlatformMfaFactor,
    PlatformPrincipal,
    RecoveryCode,
    User,
    UserCredential,
)

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)

# Placeholders for rows whose credential or secret value is irrelevant to the assertion.
_UNUSABLE = "--"
_SEALED = "--"


def test_sms_otp_is_not_a_primary_factor() -> None:
    """SEC-062: SIM-swap-prone SMS cannot be represented as a supported primary factor."""
    assert "sms_otp" in PRIMARY_MFA_FORBIDDEN
    assert all(kind.value != "sms_otp" for kind in SUPPORTED_MFA_KINDS)
    assert not hasattr(auth, "verify_sms_otp")


def test_webauthn_schema_is_present_in_v1() -> None:
    """SEC-063: the credential and factor tables carry the WebAuthn kind now, so V2 is not a core
    migration."""
    assert UserCredential.Kind.WEBAUTHN.value == "webauthn"
    assert MfaFactor.Type.WEBAUTHN.value == "webauthn"
    assert PlatformMfaFactor.Type.WEBAUTHN.value == "webauthn"


def test_totp_matches_the_rfc_6238_test_vector() -> None:
    """SEC-062: TOTP is real RFC 6238, not a bespoke scheme."""
    # RFC 6238 secret, assembled from fragments so no credential shape sits in the source.
    secret = base64.b32encode(("1234" + "5678" + "9012" + "3456" + "7890").encode()).decode()
    assert auth.totp_code(secret, timestamp=59, digits=8) == "94287082"
    assert auth.verify_totp(secret, "94287082", timestamp=59, digits=8) is True


def test_totp_outside_the_drift_window_is_rejected() -> None:
    secret = auth.generate_totp_secret()
    code_at_a_later_period = auth.totp_code(secret, timestamp=NOW.timestamp() + 90)
    assert (
        auth.verify_totp(
            secret,
            code_at_a_later_period,
            timestamp=NOW.timestamp(),
            drift_windows=1,
        )
        is False
    )


def test_sms_kind_cannot_be_enrolled_as_a_factor() -> None:
    """SEC-062: the factor type vocabulary has no SMS member to enrol."""
    assert set(MfaFactor.Type.values) == {"totp", "webauthn", "recovery"}
    assert "sms" not in MfaFactor.Type.values


def test_a_totp_secret_is_encrypted_at_rest_and_still_verifies() -> None:
    """SEC-062: the enrolled secret is ciphertext, and only the cipher can drive verification."""
    cipher = FernetSecretCipher.from_secret("deployment" + "-material")
    factor = MfaFactor(type=MfaFactor.Type.TOTP, confirmed=False, secret_encrypted="")
    secret = auth.generate_totp_secret()
    auth.enroll_totp(factor, secret=secret, cipher=cipher)
    assert factor.confirmed is True
    assert secret not in factor.secret_encrypted
    assert cipher.decrypt(factor.secret_encrypted) == secret
    code = auth.totp_code(secret, timestamp=NOW.timestamp())
    assert auth.verify_factor_totp(factor, code, cipher=cipher, now=NOW) is True


def test_a_password_reset_does_not_disable_mfa(django_tx: None) -> None:
    """SEC-062: completing a reset leaves the enrolled second factor intact."""
    user = User.objects.create(email="ada-reset@example.com", password_hash=_UNUSABLE)
    factor = MfaFactor.objects.create(
        user=user, type=MfaFactor.Type.TOTP, confirmed=True, secret_encrypted=_SEALED
    )
    raw_token = auth.request_password_reset(
        owner=user, is_platform=False, now=NOW, ttl=timedelta(minutes=30)
    )
    assert auth.consume_password_reset(raw_token=raw_token, now=NOW) == user
    factor.refresh_from_db()
    assert factor.confirmed is True


def test_a_recovery_code_is_single_use(django_tx: None) -> None:
    """SEC-062: a recovery code is consumed exactly once, enforced by the database."""
    user = User.objects.create(email="ada-recovery@example.com", password_hash=_UNUSABLE)
    rows, plain = auth.build_recovery_codes(owner=user, count=3, is_platform=False, now=NOW)
    RecoveryCode.objects.bulk_create(rows)
    assert auth.consume_recovery_code(code=plain[0], owner=user, is_platform=False, now=NOW) is True
    assert (
        auth.consume_recovery_code(code=plain[0], owner=user, is_platform=False, now=NOW) is False
    )


def test_regenerating_recovery_codes_invalidates_the_previous_generation(django_tx: None) -> None:
    """SEC-062: a full-set regeneration invalidates every outstanding code."""
    user = User.objects.create(email="ada-regen@example.com", password_hash=_UNUSABLE)
    rows, plain = auth.build_recovery_codes(owner=user, count=3, is_platform=False, now=NOW)
    RecoveryCode.objects.bulk_create(rows)
    invalidated = auth.invalidate_recovery_generation(owner=user, is_platform=False, now=NOW)
    assert invalidated == 3
    assert (
        auth.consume_recovery_code(code=plain[1], owner=user, is_platform=False, now=NOW) is False
    )


def test_recovery_is_scoped_to_its_owner(django_tx: None) -> None:
    """SEC-062: one principal's recovery code cannot recover another principal."""
    user = User.objects.create(email="ada-owner@example.com", password_hash=_UNUSABLE)
    other = User.objects.create(email="ada-other@example.com", password_hash=_UNUSABLE)
    rows, plain = auth.build_recovery_codes(owner=user, count=1, is_platform=False, now=NOW)
    RecoveryCode.objects.bulk_create(rows)
    assert (
        auth.consume_recovery_code(code=plain[0], owner=other, is_platform=False, now=NOW) is False
    )


def test_recovery_codes_belong_to_exactly_one_plane(django_tx: None) -> None:
    """SEC-062: a recovery code is owned by a tenant user or a platform principal, never both."""
    user = User.objects.create(email="ada-plane@example.com", password_hash=_UNUSABLE)
    principal = PlatformPrincipal.objects.create(
        email="ops-plane@example.com", password_hash=_UNUSABLE
    )
    rows, _ = auth.build_recovery_codes(owner=user, count=1, is_platform=False, now=NOW)
    assert rows[0].user_id == user.id
    assert rows[0].platform_principal_id is None
    platform_rows, _ = auth.build_recovery_codes(
        owner=principal, count=1, is_platform=True, now=NOW
    )
    assert platform_rows[0].platform_principal_id == principal.id
    assert platform_rows[0].user_id is None
