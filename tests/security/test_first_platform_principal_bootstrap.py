"""First platform principal bootstrap: the operator-only root of trust (ADR-0026).

The command is the supported way the control plane stops being empty. These tests drive the real
service and the real management command against real PostgreSQL, and prove the properties the founder
decision names: one-time persistent consumption, exactly one root, mandatory MFA, no tenant authority,
and atomic failure. The concurrency case commits rows so two connections can race, then removes them in
``finally``; every other case runs inside the rolled-back ``django_tx`` transaction.

Register row: SEC-068; ADR-0016, ADR-0023, ADR-0026.
"""

from __future__ import annotations

import builtins
import threading
from io import StringIO
from typing import Any
from unittest import mock
from uuid import uuid4

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import close_old_connections, transaction  # type: ignore[import-untyped]

from platform_core.authorization.models import PlatformRoleAssignment, RoleAssignment
from platform_core.authorization.permissions import all_platform_codenames
from platform_core.authorization.policies import load_platform_permissions
from platform_core.authorization.roles import PLATFORM_OWNER_ROLE_ID
from platform_core.identity import authentication as auth
from platform_core.identity import platform_bootstrap as bootstrap
from platform_core.identity.models import (
    PlatformBootstrapState,
    PlatformMfaFactor,
    PlatformPrincipal,
    SchoolMembership,
    User,
)
from platform_core.identity.rate_limits import InMemoryRateLimiter, RateLimitKey
from platform_core.tenancy.models import School

_GOOD = "corr" + "ect-horse-battery"
_WEAK = "short"
_KEY = PlatformBootstrapState.INITIAL_AUTHORITY_KEY
_NOW = auth.utcnow()


def _email(prefix: str = "owner") -> str:
    return f"{prefix}-{uuid4().hex}@example.com"


def _material(email: str) -> Any:
    return bootstrap.generate_enrollment_material(issuer="Test Issuer", account=email)


def _code(secret: str, *, offset: int = 0) -> str:
    return auth.totp_code(secret, timestamp=_NOW.timestamp() + offset * 30)


def _wrong_code(secret: str) -> str:
    candidate = "000000"
    return candidate if candidate != _code(secret) else "111111"


def _establish(
    email: str,
    *,
    password: str = _GOOD,
    otp_offset: int = 0,
    sink: object = None,
) -> tuple[PlatformPrincipal, bootstrap.EnrollmentMaterial]:
    material = _material(email)
    principal = bootstrap.establish_initial_platform_owner(
        email=email,
        password=password,
        secret=material.secret,
        totp=_code(material.secret, offset=otp_offset),
        now=_NOW,
        events_sink=sink,
    )
    return principal, material


# --------------------------------------------------------------------------------------------------
# Clean-state establishment
# --------------------------------------------------------------------------------------------------


def test_clean_state_bootstrap_establishes_one_platform_owner(django_tx: None) -> None:
    """SEC-068: one principal, one confirmed factor, the Platform Owner role and the consumed marker."""
    email = _email()
    principal, material = _establish(email)

    assert PlatformPrincipal.objects.filter(id=principal.id).count() == 1
    assert principal.email == email

    factor = PlatformMfaFactor.objects.get(platform_principal=principal)
    assert factor.confirmed is True
    assert factor.type == PlatformMfaFactor.Type.TOTP
    assert factor.secret_encrypted != material.secret
    assert auth.default_secret_cipher().decrypt(factor.secret_encrypted) == material.secret

    assignment = PlatformRoleAssignment.objects.get(platform_principal=principal)
    assert assignment.platform_role_id == PLATFORM_OWNER_ROLE_ID
    assert load_platform_permissions(principal) == all_platform_codenames()

    assert PlatformBootstrapState.objects.filter(pk=_KEY).exists()


def test_bootstrap_creates_no_tenant_authority(django_tx: None) -> None:
    """ADR-0026 section 3: platform authority is control-plane only."""
    users_before = User.objects.count()
    memberships_before = SchoolMembership.objects.count()
    schools_before = School.objects.count()
    tenant_assignments_before = RoleAssignment.objects.count()

    _establish(_email())

    assert User.objects.count() == users_before
    assert SchoolMembership.objects.count() == memberships_before
    assert School.objects.count() == schools_before
    assert RoleAssignment.objects.count() == tenant_assignments_before


def test_deactivating_and_deleting_the_initial_principal_does_not_re_enable_bootstrap(
    django_tx: None,
) -> None:
    """SEC-068: the consumed marker survives the principal, so the ceremony cannot be resurrected."""
    email = _email()
    principal, _ = _establish(email)

    principal.status = PlatformPrincipal.Status.SUSPENDED
    principal.save(update_fields=["status"])
    with pytest.raises(bootstrap.BootstrapAlreadyEstablished):
        _establish(_email())

    PlatformMfaFactor.objects.filter(platform_principal=principal).delete()
    PlatformRoleAssignment.objects.filter(platform_principal=principal).delete()
    principal.delete()
    assert PlatformBootstrapState.objects.filter(pk=_KEY).exists()
    with pytest.raises(bootstrap.BootstrapAlreadyEstablished):
        _establish(_email())


# --------------------------------------------------------------------------------------------------
# Failure and one-time semantics
# --------------------------------------------------------------------------------------------------


def test_invalid_password_does_not_complete_bootstrap(django_tx: None) -> None:
    email = _email()
    material = _material(email)
    before = PlatformPrincipal.objects.count()
    with pytest.raises(bootstrap.BootstrapPasswordError):
        bootstrap.establish_initial_platform_owner(
            email=email,
            password=_WEAK,
            secret=material.secret,
            totp=_code(material.secret),
            now=_NOW,
        )
    assert PlatformPrincipal.objects.count() == before
    assert not PlatformBootstrapState.objects.filter(pk=_KEY).exists()


def test_invalid_otp_does_not_complete_bootstrap(django_tx: None) -> None:
    email = _email()
    material = _material(email)
    before = PlatformPrincipal.objects.count()
    with pytest.raises(bootstrap.BootstrapOtpError):
        bootstrap.establish_initial_platform_owner(
            email=email,
            password=_GOOD,
            secret=material.secret,
            totp=_wrong_code(material.secret),
            now=_NOW,
        )
    assert PlatformPrincipal.objects.count() == before
    assert not PlatformBootstrapState.objects.filter(pk=_KEY).exists()


def test_a_failed_ceremony_does_not_consume_eligibility(django_tx: None) -> None:
    """SEC-068: a wrong code leaves the installation usable; a later correct run succeeds."""
    email = _email()
    material = _material(email)
    with pytest.raises(bootstrap.BootstrapOtpError):
        bootstrap.establish_initial_platform_owner(
            email=email,
            password=_GOOD,
            secret=material.secret,
            totp=_wrong_code(material.secret),
            now=_NOW,
        )
    assert not PlatformBootstrapState.objects.filter(pk=_KEY).exists()

    principal, _ = _establish(email)
    assert PlatformBootstrapState.objects.filter(pk=_KEY, platform_principal=principal).exists()


def test_successful_bootstrap_permanently_consumes_eligibility(django_tx: None) -> None:
    _establish(_email())
    with pytest.raises(bootstrap.BootstrapAlreadyEstablished):
        _establish(_email())


def test_bootstrap_refuses_a_populated_control_plane(django_tx: None) -> None:
    """The marker alone is not the whole invariant: a pre-existing principal is not an initial state."""
    PlatformPrincipal.objects.create(email=_email("pre"), password_hash=auth.hash_password(_GOOD))
    with pytest.raises(bootstrap.BootstrapControlPlaneNotInitial):
        _establish(_email())
    assert not PlatformBootstrapState.objects.filter(pk=_KEY).exists()


# --------------------------------------------------------------------------------------------------
# MFA is real and mandatory
# --------------------------------------------------------------------------------------------------


def test_normal_platform_login_still_requires_the_confirmed_factor(django_tx: None) -> None:
    email = _email()
    principal, material = _establish(email)
    limiter = InMemoryRateLimiter()
    keys = RateLimitKey("test")

    with pytest.raises(auth.UnauthorizedError):
        auth.platform_login(email=email, password=_GOOD, now=_NOW, limiter=limiter, keys=keys)

    session, _token, returned = auth.platform_login(
        email=email,
        password=_GOOD,
        now=_NOW,
        limiter=limiter,
        keys=keys,
        totp=_code(material.secret, offset=1),
    )
    assert returned.id == principal.id
    assert session.mfa_satisfied is True


# --------------------------------------------------------------------------------------------------
# Plane separation and non-leakage
# --------------------------------------------------------------------------------------------------


def test_a_tenant_user_with_the_same_email_gains_no_platform_authority(django_tx: None) -> None:
    """ADR-0016: platform standing comes from the platform principal type, never an email or a flag."""
    email = _email()
    user = User.objects.create(email=email, password_hash=auth.hash_password(_GOOD))

    principal, _ = _establish(email)

    assert principal.id != user.id
    assert PlatformPrincipal.objects.filter(email=email).count() == 1
    assert RoleAssignment.objects.filter(membership__user=user).count() == 0
    assert SchoolMembership.objects.filter(user=user).count() == 0


def test_events_and_storage_never_carry_the_secret_material(django_tx: None) -> None:
    events: list[bootstrap.BootstrapEvent] = []
    email = _email()
    principal, material = _establish(email, sink=events.append)

    rendered = repr(events)
    assert [event.action for event in events] == [bootstrap.ESTABLISHED]
    assert material.secret not in rendered
    assert "otpauth" not in rendered
    assert _GOOD not in rendered
    assert all(event.principal_id == principal.id for event in events)

    factor = PlatformMfaFactor.objects.get(platform_principal=principal)
    assert factor.secret_encrypted != material.secret


def test_refusal_events_carry_a_reason_and_no_secret(django_tx: None) -> None:
    events: list[bootstrap.BootstrapEvent] = []
    email = _email()
    material = _material(email)
    with pytest.raises(bootstrap.BootstrapOtpError):
        bootstrap.establish_initial_platform_owner(
            email=email,
            password=_GOOD,
            secret=material.secret,
            totp=_wrong_code(material.secret),
            now=_NOW,
            events_sink=events.append,
        )
    assert [event.action for event in events] == [bootstrap.REFUSED]
    assert events[0].reason == "invalid_otp"
    assert material.secret not in repr(events)


# --------------------------------------------------------------------------------------------------
# The operator command
# --------------------------------------------------------------------------------------------------


def test_management_command_establishes_then_refuses_a_rerun(django_tx: None) -> None:
    """The command's own clock is pinned to the fixture instant, so the code it is handed is in-window.

    The command reads ``auth.utcnow()`` itself and offers no clock seam, so the test pins that one
    reading rather than reaching for real wall-clock time. Without it the OTP is generated at import
    and verified tens of seconds later under a full suite, outside the accepted drift window.
    """
    email = _email()
    material = _material(email)
    stdout = StringIO()

    with (
        mock.patch.object(auth, "utcnow", return_value=_NOW),
        mock.patch.object(bootstrap, "generate_enrollment_material", return_value=material),
        mock.patch("getpass.getpass", side_effect=[_GOOD, _GOOD]),
        mock.patch.object(builtins, "input", return_value=_code(material.secret)),
    ):
        call_command("bootstrap_platform_owner", email=email, stdout=stdout)

    assert "Provisioning URI" in stdout.getvalue()
    assert PlatformPrincipal.objects.filter(email=email).exists()

    second = _material(_email())
    with (
        mock.patch.object(auth, "utcnow", return_value=_NOW),
        mock.patch.object(bootstrap, "generate_enrollment_material", return_value=second),
        mock.patch("getpass.getpass", side_effect=[_GOOD, _GOOD]),
        mock.patch.object(builtins, "input", return_value=_code(second.secret)),
        pytest.raises(CommandError),
    ):
        call_command("bootstrap_platform_owner", email=_email())
    # The rerun is refused because the ceremony is spent, not because the code was out of window.
    assert PlatformBootstrapState.objects.filter(pk=_KEY).exists()


def test_management_command_refuses_a_mismatched_password(django_tx: None) -> None:
    email = _email()
    material = _material(email)
    before = PlatformPrincipal.objects.count()
    with (
        mock.patch.object(bootstrap, "generate_enrollment_material", return_value=material),
        mock.patch("getpass.getpass", side_effect=[_GOOD, "different-horse"]),
        mock.patch.object(builtins, "input", return_value=_code(material.secret)),
        pytest.raises(CommandError),
    ):
        call_command("bootstrap_platform_owner", email=email)
    assert PlatformPrincipal.objects.count() == before


# --------------------------------------------------------------------------------------------------
# Concurrency: committed rows so two connections can race
# --------------------------------------------------------------------------------------------------


def test_concurrent_bootstrap_is_serialised() -> None:
    """SEC-068: the singleton primary key serialises two operators; exactly one root is created.

    Seeded rows are committed so a second connection can see them, then removed in ``finally`` because
    they are visible to the whole database, unlike the transaction-rolled-back cases above.
    """
    prefix = f"race-{uuid4().hex}"
    barrier = threading.Barrier(2)
    results: list[str] = []
    lock = threading.Lock()

    def attempt(index: int) -> None:
        close_old_connections()
        email = f"{prefix}-{index}@example.com"
        material = bootstrap.generate_enrollment_material(issuer="Test Issuer", account=email)
        # One reading of the clock yields both the code and the verification instant, so the race turns
        # on the singleton insert and not on whether wall-clock time drifted past the OTP window. The
        # assertion below still requires one "ok" and one "BootstrapAlreadyEstablished", so an OTP
        # refusal (BootstrapOtpError) cannot stand in for the serialisation outcome.
        now = auth.utcnow()
        totp = auth.totp_code(material.secret, timestamp=now.timestamp())
        try:
            with transaction.atomic():
                barrier.wait(timeout=10)
                try:
                    bootstrap.establish_initial_platform_owner(
                        email=email,
                        password=_GOOD,
                        secret=material.secret,
                        totp=totp,
                        now=now,
                    )
                    outcome = "ok"
                except bootstrap.BootstrapError as exc:
                    outcome = type(exc).__name__
            with lock:
                results.append(outcome)
        except BaseException as exc:  # the type name is the evidence
            with lock:
                results.append(type(exc).__name__)
        finally:
            close_old_connections()

    threads = [threading.Thread(target=attempt, args=(index,)) for index in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)

    try:
        assert sorted(results) == sorted(["ok", "BootstrapAlreadyEstablished"])
        assert PlatformPrincipal.objects.filter(email__startswith=prefix).count() == 1
        assert PlatformBootstrapState.objects.filter(pk=_KEY).count() == 1
    finally:
        PlatformBootstrapState.objects.filter(pk=_KEY).delete()
        PlatformRoleAssignment.objects.filter(platform_principal__email__startswith=prefix).delete()
        PlatformMfaFactor.objects.filter(platform_principal__email__startswith=prefix).delete()
        PlatformPrincipal.objects.filter(email__startswith=prefix).delete()
