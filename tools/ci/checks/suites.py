"""The business-suite checks: stages 3, 4 and 5 of `CI_GATES.md` section 3, executed rather than declared.

`ARC-012` scopes tenant-isolation applicability per objectively present business domain and reports
whether each due obligation is *mapped*. `ARC-014` reports whether each due clause is *cited by a live,
un-skipped test*. Neither runs an obligation's evidence, so neither can tell a passing clause from a
broken one: a due test whose body raises or asserts something false still satisfies traceability.

These three checks close that gap for the live domains. Each occupies its own stage of the section 3
ordering - `PRE-004` treats a due stage with no check at it as a gate in name, so a check must be
wired, not merely described - and each executes the applicable evidence through the project's own test
runner, failing the stage when a due test fails.

    Stage 3 executes the `UNT`/`ITG` suites: for every present business domain, the unit and
    integration tests under `tests/<domain>/`. It is due on the domain package alone.

    Stage 4 executes the `TEN` and `PRM` evidence: for every due tenant-isolation or permission
    obligation, the tests in the protected directory its applicability rule names. It is due on a
    business migration, which is what builds the schema the isolation assertions read. The real
    PostgreSQL row-level-security suite is `TEN` evidence, so stage 4 exercises it where due.

    Stage 5 executes the `INT` and `SEC` evidence the same way. It is due on a business service module,
    because integrity and security are properties of operations.

Applicability is derived, not declared. These checks read `tools/ci/baseline/applicability.json` the way
`ARC-014` does, so a domain that becomes present adds its evidence to the stage that owns its
capability, and a domain that is not present owes no fabricated evidence. The stages stay independent:
each has its own prerequisite and its own register prefixes, so stage 4 runs the `TEN`/`PRM` evidence
whether or not stage 3 has a suite, and no stage's evidence satisfies another.

Why a subprocess rather than an in-process call: the pipeline is imported by the hostile-change suite,
which is itself a pytest run, and it is inspected by the checks in `checks/selfcheck.py`. Executing the
suites in the pipeline's own process would nest a test session inside a test session and let a suite's
imports and fixtures leak into the pipeline that guards them. A child interpreter is the isolation the
stage already has on a real pull request, where the suite is a job of its own.
"""

from __future__ import annotations

import subprocess
import sys
from typing import ClassVar

from ..applicability import (
    ApplicabilityError,
    applicable_clauses,
    load_map,
    present_capabilities,
)
from ..framework import Check, CheckResult, Context, Finding, Precondition, Status
from .registers import all_rows
from .traceability import clauses_declared_in, ids_declared_in

# Long enough that a real suite is never killed for being slow, bounded so a hung suite fails the
# stage instead of hanging the pipeline forever. A fixture that blocks is a broken stage, not a pass.
_SUITE_TIMEOUT_SECONDS = 3600
_OUTPUT_TAIL_LINES = 30


def _tail(output: str) -> str:
    lines = [line.rstrip() for line in output.splitlines() if line.strip()]
    return " | ".join(lines[-_OUTPUT_TAIL_LINES:])


def _as_text(value: bytes | str | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return value


def _run_pytest(ctx: Context, targets: list[str]) -> tuple[Status, str, list[Finding]]:
    """Execute `pytest` over the targets in a child interpreter and report its result.

    The child runs with the repository root as its working directory and inherits the environment, so
    it resolves the same settings and database a pull-request job would. `-p no:cacheprovider` keeps a
    gate run from writing `.pytest_cache` into the tree it is judging.
    """
    command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *targets]
    try:
        completed = subprocess.run(  # noqa: S603 - fixed argv, no shell, resolved interpreter
            command,
            cwd=ctx.root,
            capture_output=True,
            text=True,
            timeout=_SUITE_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        output = _as_text(exc.stdout) + _as_text(exc.stderr)
        return (
            Status.FAILED,
            f"the suite did not finish within {_SUITE_TIMEOUT_SECONDS}s",
            [Finding(f"timeout over {', '.join(targets)}: {_tail(output)}", None)],
        )
    except OSError as exc:
        return (
            Status.FAILED,
            "the suite could not be started",
            [Finding(f"the test runner could not be executed: {exc}", None)],
        )

    output = completed.stdout + completed.stderr
    if completed.returncode == 0:
        return Status.PASSED, f"{len(targets)} evidence target(s) pass: {_tail(output)}", []
    return (
        Status.FAILED,
        "a due obligation's evidence failed",
        [
            Finding(
                f"pytest over {', '.join(targets)} exited {completed.returncode}: {_tail(output)}",
                None,
            )
        ],
    )


class BaseSuiteCheck(Check):
    """Shared machinery: derive the due clauses, find their evidence, execute it.

    A stage is a set of register prefixes. The check derives which of their clauses are due from the
    applicability map, finds the tests that declare each due clause in the protected directory the map
    names, and runs them. Evidence for an unimplemented capability is never collected, because a
    capability that is absent leaves its clauses not-due.
    """

    prefixes: ClassVar[tuple[str, ...]] = ()

    def _due_targets(self, ctx: Context) -> tuple[list[str], list[Finding]]:
        findings: list[Finding] = []
        targets: set[str] = set()
        try:
            loaded = load_map(ctx)
            present = present_capabilities(ctx, loaded)
        except ApplicabilityError as exc:
            return [], exc.findings

        rows = [row for row in all_rows(ctx) if row.id.startswith(self.prefixes)]
        for row in rows:
            for clause in applicable_clauses(row.id, loaded, present):
                token = f"{row.id}.{clause.label}" if clause.label else row.id
                directory = ctx.root / clause.evidence
                if not directory.is_dir():
                    findings.append(
                        Finding(
                            f"{token} is due and its evidence directory {clause.evidence!r} does "
                            "not exist; the stage has nothing to execute",
                            None,
                        )
                    )
                    continue
                matched = False
                for path in sorted(directory.rglob("test_*.py")):
                    source = ctx.text(path)
                    if clause.label:
                        declares = (row.id, clause.label) in clauses_declared_in(source)
                    else:
                        declares = row.id in ids_declared_in(source)
                    if declares:
                        matched = True
                        targets.add(ctx.rel(path))
                if not matched:
                    findings.append(
                        Finding(
                            f"{token} is due and no test in {clause.evidence!r} declares it; the "
                            "stage has no evidence to execute for this obligation",
                            clause.evidence,
                        )
                    )
        return sorted(targets), findings

    def _execute(self, ctx: Context, targets: list[str], subject: str) -> CheckResult:
        if not targets:
            return self.ok(
                f"no {subject} evidence is due for the present capabilities; nothing to execute"
            )
        status, summary, findings = _run_pytest(ctx, targets)
        if status is Status.PASSED:
            return self.ok(f"{subject}: {summary}")
        return self.fail(f"{subject}: {summary}", findings)


class UnitIntegrationSuiteCheck(BaseSuiteCheck):
    """`STG-003`: stage 3 runs the live domains' unit and integration suites.

    The `UNT` and `ITG` registers carry no rows in this repository, so stage 3 has no register ids to
    iterate. Its evidence is the domain's own suite: `tests/<domain>/`, which `ARC-007` already requires
    to exist for every domain package. Running it here is what makes the stage fail on a broken unit or
    integration test rather than on a missing citation, which `ARC-014` already covers at stage 6.
    """

    check_id = "STG-003"
    title = "Stage 3: live business domains' unit and integration suites pass"
    stage = 3
    spec_ref = "CI_GATES.md section 3 stage 3; TEST_STRATEGY.md section 7"
    inert_preconditions = (Precondition.NO_BUSINESS_UNIT_SUITE,)

    def run(self, ctx: Context) -> CheckResult:
        if not ctx.business_module_present():
            return self.inert(
                "no business domain package exists, so there is no unit or integration suite to run",
                precondition=Precondition.NO_BUSINESS_UNIT_SUITE,
                detail="no domains/<name>/__init__.py exists; B-07B stage 3 not yet due",
            )
        findings: list[Finding] = []
        targets: list[str] = []
        for name in ctx.business_domain_names():
            directory = ctx.root / "tests" / name
            suite = sorted(directory.rglob("test_*.py")) if directory.is_dir() else []
            if not suite:
                findings.append(
                    Finding(
                        f"business domain {name!r} has no unit or integration suite under "
                        f"tests/{name}/; stage 3 is due on the package alone, so an absent suite is "
                        "a gate with no evidence behind it",
                        f"tests/{name}",
                    )
                )
                continue
            targets.append(f"tests/{name}")
        if findings:
            return self.fail("a live domain's unit or integration suite is missing", findings)
        return self._execute(ctx, targets, "stage 3 unit and integration")


class IsolationAuthorizationSuiteCheck(BaseSuiteCheck):
    """`STG-004`: stage 4 runs the due `TEN` and `PRM` evidence.

    Its prerequisite is a business migration because isolation and authorization assert against a
    built schema. The due obligations, and therefore the evidence, come from the applicability map, so
    the `TEN` real-PostgreSQL suite is included exactly when its capabilities are present.
    """

    check_id = "STG-004"
    title = "Stage 4: due tenant-isolation and permission evidence passes"
    stage = 4
    prefixes = ("TEN", "PRM")
    spec_ref = "CI_GATES.md section 3 stage 4 and section 3.1; TENANT_ISOLATION_TEST_REGISTER.md"
    inert_preconditions = (Precondition.NO_BUSINESS_TENANT_SUITE,)

    def run(self, ctx: Context) -> CheckResult:
        if not ctx.business_migration_present():
            return self.inert(
                "no business migration exists, so no business schema is built for the isolation and "
                "authorization evidence to assert against",
                precondition=Precondition.NO_BUSINESS_TENANT_SUITE,
                detail="no migration module under domains/; B-07B stage 4 not yet due",
            )
        targets, findings = self._due_targets(ctx)
        if findings:
            return self.fail("a due TEN or PRM obligation has no evidence to execute", findings)
        return self._execute(ctx, targets, "stage 4 isolation and authorization")


class IntegritySecuritySuiteCheck(BaseSuiteCheck):
    """`STG-005`: stage 5 runs the due `INT` and `SEC` evidence.

    Its prerequisite is a business service module, because integrity and security are properties of
    operations. `SEC-001` to `SEC-013` run last within the stage on a real host; this check executes the
    due evidence, and the ordering of the register jobs is a host setting (`CI_GATES.md` section 10).
    """

    check_id = "STG-005"
    title = "Stage 5: due integrity and security evidence passes"
    stage = 5
    prefixes = ("INT", "SEC")
    spec_ref = "CI_GATES.md section 3 stage 5; SECURITY_TEST_REGISTER.md section 3"
    inert_preconditions = (Precondition.NO_BUSINESS_INTEGRITY_SUITE,)

    def run(self, ctx: Context) -> CheckResult:
        if not ctx.business_service_present():
            return self.inert(
                "no business service module exists, so integrity and security have no operation to "
                "assert against",
                precondition=Precondition.NO_BUSINESS_INTEGRITY_SUITE,
                detail="no domains/<name>/services.py or services/ module; B-07B stage 5 not yet due",
            )
        targets, findings = self._due_targets(ctx)
        if findings:
            return self.fail("a due INT or SEC obligation has no evidence to execute", findings)
        return self._execute(ctx, targets, "stage 5 integrity and security")


CHECKS: tuple[Check, ...] = (
    UnitIntegrationSuiteCheck(),
    IsolationAuthorizationSuiteCheck(),
    IntegritySecuritySuiteCheck(),
)
