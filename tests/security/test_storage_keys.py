"""Object storage keys are tenant-prefixed.

TEN-019: object storage keys are tenant-prefixed, the same object name cannot collide across
tenants, and School A cannot mint or fetch School B's object even when it knows the key.
ADR-0014: object storage is private; key construction is the tenant boundary at the application
layer. Signed-URL issuance and storage classes are Checkpoint 3 (APPLICABILITY.md section 5).
"""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest

from platform_core.common.errors import ForbiddenError, UnboundTenantError
from platform_core.storage.keys import (
    assert_key_belongs_to_bound_tenant,
    tenant_object_key,
)
from platform_core.tenancy.context import TenantContext, bound_tenant, clear_tenant


def _foreign_key(school_id: UUID) -> str:
    return f"{school_id}/documents/{uuid4()}/report.pdf"


def test_object_keys_are_tenant_prefixed() -> None:
    school_id = uuid4()
    object_id = uuid4()
    with bound_tenant(TenantContext(school_id=school_id)):
        key = tenant_object_key("finance", object_id, "term-report.pdf")
    assert key.startswith(f"{school_id}/")
    assert "term-report.pdf" in key


def test_a_filename_cannot_escape_its_prefix() -> None:
    school_id = uuid4()
    object_id = uuid4()
    with bound_tenant(TenantContext(school_id=school_id)):
        key = tenant_object_key("finance", object_id, "../../../etc/passwd")
    prefix = f"{school_id}/finance/{object_id}/"
    assert key.startswith(prefix)
    assert "/" not in key[len(prefix) :], "a filename must not inject a path segment"


def test_the_same_object_name_cannot_collide_across_tenants() -> None:
    """TEN-019: the identical domain, object id and filename yield distinct keys per tenant."""
    school_a = uuid4()
    school_b = uuid4()
    object_id = uuid4()
    with bound_tenant(TenantContext(school_id=school_a)):
        key_a = tenant_object_key("documents", object_id, "report.pdf")
    with bound_tenant(TenantContext(school_id=school_b)):
        key_b = tenant_object_key("documents", object_id, "report.pdf")
    assert key_a != key_b
    assert key_a.startswith(f"{school_a}/")
    assert key_b.startswith(f"{school_b}/")


def test_school_a_cannot_fetch_school_bs_key() -> None:
    """TEN-019: key knowledge is not authorization."""
    school_a = uuid4()
    school_b = uuid4()
    with bound_tenant(TenantContext(school_id=school_a)), pytest.raises(ForbiddenError):
        assert_key_belongs_to_bound_tenant(_foreign_key(school_b))


def test_a_key_that_shares_a_prefix_but_not_the_tenant_boundary_is_refused() -> None:
    """TEN-019: the tenant boundary includes the separator, so a prefix match is not enough."""
    school_a = uuid4()
    almost = f"{school_a}{uuid4()}/documents/{uuid4()}/report.pdf"
    with bound_tenant(TenantContext(school_id=school_a)), pytest.raises(ForbiddenError):
        assert_key_belongs_to_bound_tenant(almost)


def test_school_a_can_fetch_its_own_key() -> None:
    school_a = uuid4()
    own_key = f"{school_a}/finance/{uuid4()}/report.pdf"
    with bound_tenant(TenantContext(school_id=school_a)):
        assert_key_belongs_to_bound_tenant(own_key)


def test_key_construction_requires_a_bound_tenant() -> None:
    clear_tenant()
    with pytest.raises(UnboundTenantError):
        tenant_object_key("finance", uuid4(), "report.pdf")
