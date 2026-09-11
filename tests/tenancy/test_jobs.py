"""Background jobs are tenant-scoped.

TEN-020: a Celery task without tenant context fails rather than running unscoped, and a task that
does have a tenant runs with that tenant bound and clears it on every exit path.

TEN-012 / TEN-013 also apply here: a task for School A must not leak its context into a later task
for School B or into a task that has no tenant at all.

The context assertions are database-free. `apply_rls` is patched at the module boundary so the test
proves context establishment and clearing without opening a connection; the RLS binding itself is
proven against real PostgreSQL in `test_rls_postgres.py`.
"""

from __future__ import annotations

from unittest import mock
from uuid import UUID, uuid4

import pytest

from platform_core.common.errors import UnboundTenantError
from platform_core.jobs import run_tenant_task
from platform_core.tenancy.context import (
    TenantContext,
    bind_tenant,
    clear_tenant,
    current_tenant,
    reset_tenant,
)


def _patch_rls() -> tuple[mock.MagicMock, mock.MagicMock]:
    return mock.patch("platform_core.jobs.apply_rls"), mock.patch("platform_core.jobs.clear_rls")


def test_task_without_tenant_context_fails_before_running() -> None:
    """TEN-020."""
    ran: list[bool] = []
    with pytest.raises(UnboundTenantError):
        run_tenant_task(None, lambda: ran.append(True))
    assert ran == [], "an unscoped task must not execute its body"


def test_the_task_body_runs_with_the_named_tenant_bound() -> None:
    """TEN-020: the tenant is explicitly established and explicitly cleared."""
    school = uuid4()
    seen: dict[str, UUID | None] = {}
    apply_rls, clear_rls = _patch_rls()
    with apply_rls as applied, clear_rls as cleared:
        run_tenant_task(school, lambda: seen.__setitem__("school", current_tenant().school_id))
    assert seen["school"] == school
    applied.assert_called_once_with(school)
    cleared.assert_called_once()
    assert current_tenant() is None, "the tenant must not survive the task"


def test_sequential_tasks_do_not_leak_a_tenant() -> None:
    """TEN-012: School A -> School B -> no tenant must not carry a context between steps."""
    school_a, school_b = uuid4(), uuid4()
    observed: list[UUID | None] = []
    apply_rls, clear_rls = _patch_rls()
    with apply_rls, clear_rls:
        run_tenant_task(school_a, lambda: observed.append(current_tenant().school_id))
        assert current_tenant() is None
        run_tenant_task(school_b, lambda: observed.append(current_tenant().school_id))
        assert current_tenant() is None
        with pytest.raises(UnboundTenantError):
            run_tenant_task(None, lambda: observed.append("leaked"))
    assert observed == [school_a, school_b]


def test_the_context_and_rls_are_cleared_when_the_body_raises() -> None:
    """TEN-020: an exception in the body must not leave the tenant bound."""
    school = uuid4()

    def explode() -> None:
        raise RuntimeError("boom")

    apply_rls, clear_rls = _patch_rls()
    with apply_rls, clear_rls as cleared, pytest.raises(RuntimeError, match="boom"):
        run_tenant_task(school, explode)
    cleared.assert_called_once()
    assert current_tenant() is None


def test_the_task_tenant_comes_from_the_argument_not_the_ambient_context() -> None:
    """TEN-020: the tenant is the explicit argument, not whatever request context happens to be set."""
    ambient, task_school = uuid4(), uuid4()
    seen: dict[str, UUID | None] = {}
    apply_rls, clear_rls = _patch_rls()
    with apply_rls, clear_rls:
        token = bind_tenant(TenantContext(school_id=ambient))
        try:
            run_tenant_task(
                task_school, lambda: seen.__setitem__("school", current_tenant().school_id)
            )
            assert current_tenant().school_id == ambient, "the ambient context must be restored"
        finally:
            reset_tenant(token)
            clear_tenant()
    assert seen["school"] == task_school
