"""Identity, tenancy and storage ports without domain models."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock
from uuid import uuid4

import pytest
from django.test import override_settings

from config.ports.identity import (
    PRIMARY_MFA_FORBIDDEN,
    UNIFORM_AUTH_FAILURE,
    AuthenticationContext,
    CredentialKind,
    RateLimitKey,
)
from config.ports.storage import (
    CLIENT_SIGNING_FORBIDDEN,
    PUBLIC_STORAGE_CLASSES,
    LocalStorageProvider,
    StorageClass,
    StorageConfigurationError,
    StoredObjectRef,
    default_storage_provider,
    resolve_local_path,
)
from config.ports.tenancy import (
    APP_ROLE,
    FORBIDDEN_APP_ROLE_ATTRIBUTES,
    MIGRATE_ROLE,
    RLS_SESSION_SETTING,
    TENANT_COLUMN,
    rls_bind_sql,
)


def test_storage_classes_are_the_specified_vocabulary() -> None:
    assert {item.value for item in StorageClass} == {
        "SC-1",
        "SC-2",
        "SC-3",
        "SC-4",
        "SC-5",
        "SC-6",
    }
    assert StorageClass.SC_1 in PUBLIC_STORAGE_CLASSES
    assert StorageClass.SC_5 in CLIENT_SIGNING_FORBIDDEN
    assert StorageClass.SC_6 in CLIENT_SIGNING_FORBIDDEN


def test_local_storage_does_not_sign_backup_or_audit_classes() -> None:
    provider = LocalStorageProvider()
    ref = StoredObjectRef(
        storage_class=StorageClass.SC_6,
        key="backups/x",
        content_type="application/octet-stream",
        size_bytes=1,
    )
    try:
        provider.sign_download(ref, ttl_seconds=30)
        raise AssertionError("SC-6 must not mint a client URL")
    except PermissionError:
        pass


def test_local_storage_keeps_private_objects_off_public_scheme() -> None:
    provider = LocalStorageProvider()
    ref = StoredObjectRef(
        storage_class=StorageClass.SC_3,
        key="exam/q1",
        content_type="application/pdf",
        size_bytes=12,
    )
    url = provider.sign_download(ref, ttl_seconds=60)
    assert "local://signed/" in url
    assert "public" not in url


def test_rate_limit_keys_are_tenant_prefixed() -> None:
    school = uuid4()
    key = RateLimitKey("app").for_login(school_id=school, account="ada")
    assert str(school) in key
    assert key.startswith("app:rl:login:")


def test_sms_otp_is_not_primary_mfa() -> None:
    assert "sms_otp" in PRIMARY_MFA_FORBIDDEN
    assert CredentialKind.TOTP.value == "totp"
    assert CredentialKind.WEBAUTHN.value == "webauthn"
    assert UNIFORM_AUTH_FAILURE == "invalid_credentials"


def test_tenancy_ports_name_rls_roles_and_session_setting() -> None:
    school = uuid4()
    assert TENANT_COLUMN == "school_id"
    assert RLS_SESSION_SETTING == "app.current_school_id"
    assert APP_ROLE == "zayclass_app"
    assert MIGRATE_ROLE == "zayclass_migrate"
    assert "BYPASSRLS" in FORBIDDEN_APP_ROLE_ATTRIBUTES
    assert str(school) in rls_bind_sql(school)


def test_ordinary_login_is_not_step_up() -> None:
    context = AuthenticationContext(
        authenticated=True,
        mfa_satisfied=True,
        step_up_at=None,
        strongest_factor=CredentialKind.PASSWORD,
    )
    assert context.authenticated is True
    assert context.has_fresh_step_up(max_age=timedelta(minutes=5)) is False


def test_fresh_step_up_is_distinct_from_login() -> None:
    now = datetime(2026, 9, 8, 12, 0, tzinfo=UTC)
    context = AuthenticationContext(
        authenticated=True,
        mfa_satisfied=True,
        step_up_at=now,
        strongest_factor=CredentialKind.TOTP,
    )
    assert context.has_fresh_step_up(max_age=timedelta(minutes=5), now=now) is True
    aged = now + timedelta(minutes=6)
    assert context.has_fresh_step_up(max_age=timedelta(minutes=5), now=aged) is False


@override_settings(STORAGE_BACKEND="local")
def test_development_explicit_local_storage_is_allowed() -> None:
    with mock.patch("config.settings.env.environment_name", return_value="development"):
        provider = default_storage_provider()
    assert isinstance(provider, LocalStorageProvider)


@override_settings(STORAGE_BACKEND="local")
def test_production_local_storage_fails_closed() -> None:
    with (
        mock.patch("config.settings.env.environment_name", return_value="production"),
        pytest.raises(StorageConfigurationError, match="local"),
    ):
        default_storage_provider()


def test_local_storage_write_and_read_round_trip(tmp_path: Path) -> None:
    provider = LocalStorageProvider(root=tmp_path)
    ref = StoredObjectRef(
        storage_class=StorageClass.SC_1,
        key="school/branding/object/logo.png",
        content_type="image/png",
        size_bytes=0,
    )
    stored = provider.write(ref, b"bytes")
    assert stored.size_bytes == 5
    assert provider.read(ref) == b"bytes"


def test_local_storage_refuses_a_key_that_escapes_the_root(tmp_path: Path) -> None:
    for key in ("../escape", "/etc/passwd", "a/../../b"):
        with pytest.raises(ValueError):
            resolve_local_path(tmp_path, key)


@override_settings(STORAGE_BACKEND="")
def test_missing_storage_backend_fails() -> None:
    with pytest.raises(StorageConfigurationError, match="required"):
        default_storage_provider()


@override_settings(STORAGE_BACKEND="minio")
def test_unknown_storage_backend_fails() -> None:
    with pytest.raises(StorageConfigurationError, match="unknown"):
        default_storage_provider()


@override_settings(STORAGE_BACKEND="s3")
def test_approved_unwired_production_backend_fails_closed() -> None:
    with (
        mock.patch("config.settings.env.environment_name", return_value="production"),
        pytest.raises(StorageConfigurationError, match="no production provider"),
    ):
        default_storage_provider()
