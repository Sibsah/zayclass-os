"""Hostile-change demonstrations: `CI_GATES.md` §9, executed rather than asserted.

`CI_GATES.md` §9 states the rule plainly: "A pipeline whose controls have never been exercised is a
pipeline whose controls are unknown." Its table lists one hostile change per row and records each as
demonstrated here or deferred, and `DOC-007` resolves both directions: a row claiming a demonstration the
suite does not provide is a finding, and so is a check in the pipeline that no row records at all.

No count of rows or demonstrations appears in this docstring, and that is deliberate. Every earlier
attempt to state one here went stale within a few commits while reading as current, which is the drift
`DOC-007` exists to refuse - and a docstring is the one place it would refuse it from, since nothing
parses this paragraph. The live figures are in `CI_GATES.md` §9, where the check does read them.

This file is that demonstration, run as tests. Each test performs the hostile change against a
throwaway copy of the repository or against a purpose-built synthetic repository, runs the real check,
and asserts the check refuses it. Nothing is mocked, and no check is asked a question it would not be
asked on a real pull request.

Two categories are honestly separated, because conflating them is the failure this whole directory
exists to prevent:

    Demonstrated here      The control is code in this repository, so a test can drive it.
    Host-dependent         The control is a repository-host setting - branch protection, required
                           reviewers, code ownership. No test in a repository can prove a setting on
                           a server the repository has never been pushed to. These are recorded as
                           deferred in `docs/testing/CI_GATES.md` §9, with what must be verified and
                           by whom.

The synthetic-repository tests deserve a word, because they are the interesting case. `ARC-014` and
`ARC-015` cannot be demonstrated against this repository, which has no test tree - that is precisely
why they report INERT. But the logic is fully written, so it can be demonstrated against a small
repository built for the purpose: a register with three rows and a tests directory that satisfies two
of them. That is a real demonstration of the check, not a placeholder, and it means the day `tests/`
arrives the check has already been proven to fire.

One demonstration in here was itself wrong, and `CI_GATES.md` §9.1 records it: `TestStatusDrift` passed
for as long as `PRE-002` was reading five enumerated documents and four fixed phrasings, while four
sentences that denied the pipeline ran sat in this repository untouched. The demonstration had written
the phrasing the check was known to match into a file the check was known to read. Both halves are now
parametrized - nine phrasings, six documents, four of the phrasings being the ones that actually escaped
- because a demonstration assembled only from the author's own guesses tests the author, not the control.

A second, smaller version of the same mistake is worth naming because it is easy to repeat: the
`DOC-007` demonstrations construct sentences about this pipeline's own size, and four of them typed the
numbers as literals. Adding a check turned those four red while nothing was wrong with the control -
the demonstration, not the pipeline, held the stale count. They now come from `pipeline_counts`, which
derives them the way the check does. A test that hard-codes the figure it is proving gets verified is
the drift it exists to catch, one level up.

Run with:

    python3 -m pytest tools/ci/selftest -q
"""

from __future__ import annotations

import json
import re
import shutil
import textwrap
from pathlib import Path
from typing import ClassVar

import pytest

from tools.ci import applicability as applicability_engine
from tools.ci import pipeline
from tools.ci.checks import (
    applicability,
    architecture,
    obligations,
    preconditions,
    provenance,
    registers,
    selfcheck,
    stage1_docs,
    suites,
    traceability,
)
from tools.ci.framework import Check, CheckResult, Context, Precondition, Status

REPO_ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture()
def repo_copy(tmp_path: Path) -> Path:
    """A working copy of the real repository.

    A faithful copy rather than a file list. The pipeline now inspects the protected `tests/` tree
    (`ARC-014`, `ARC-015`, and the `no-tests` precondition), the `platform_core/` code the
    applicability map detects capabilities in (`APP-001`), and the `config/`, `api/` and
    `integrations/` trees `ARC-013` and the settings checks read. A fixture that copied only
    `docs/`, `tools/` and the root files would make `ARC-014` inert in the copy while the documents
    describe it as live, which is the same class of error as a control verified against a smaller
    repository than it runs on: the fixture's own historical warning.

    Only caches and the object database are excluded. `.git` is large and irrelevant to every check
    here; the byte-compiled, pytest and linter caches are generated artifacts.
    """
    return copy_repo(tmp_path / "repo")


def copy_repo(target: Path) -> Path:
    """The fixture's body, callable directly.

    `PRV-001` needs a working copy *plus* a synthetic ref store, and a fixture cannot be parametrized
    into one. Sharing the copy logic rather than duplicating it is what keeps a demonstration from
    running against a smaller repository than the fixture provides - the failure mode recorded in the
    fixture's own docstring.
    """
    shutil.copytree(
        REPO_ROOT,
        target,
        ignore=shutil.ignore_patterns(
            ".git",
            "__pycache__",
            ".pytest_cache",
            ".mypy_cache",
            ".ruff_cache",
            "*.pyc",
            ".venv",
            "node_modules",
        ),
    )
    return target


def run_check(check: Check, root: Path) -> CheckResult:
    return check.run(Context(root))


def clear_business_artifacts(root: Path) -> None:
    """Remove `domains/` from a copy, restoring the pre-business-domain baseline.

    The live repository now carries a business domain, so the stage-activation and `ARC-012`
    demonstrations that were written against its absence need the absent state back. Removing the
    directory is the objective inverse of the artifact's arrival: `no-business-schema`,
    `no-business-unit-suite`, `no-business-tenant-suite` and `no-business-integrity-suite` are all
    keyed on `domains/`, so the copy has the pre-organization preconditions without touching anything
    a check reads outside that tree. A demonstration that instead stubbed the precondition would test
    the stub, not the control - the failure this suite's docstring records.
    """
    shutil.rmtree(root / "domains", ignore_errors=True)


def undemonstrate(root: Path, class_name: str) -> None:
    """Remove one check's demonstration credit from a copied suite.

    Every check in the pipeline now has a demonstration, so a test that needs an undemonstrated check to
    prove `DOC-007` fires has to manufacture one. Renaming the class in the copy's suite removes exactly
    that check's credit and nothing else - the same edit a pipeline self-modification would make, which is
    what makes it a hostile change rather than a fixture leak. An inert check is the usual target: its
    absence from the suite leaves the live-scoped universal in `CI_GATES.md` §2 true while the residual a
    universal over *all* checks ranges across is non-empty, which is the distinction the pair of tests
    below exists to fix.
    """
    suite = root / "tools" / "ci" / "selftest" / "test_hostile_changes.py"
    text = suite.read_text(encoding="utf-8")
    suite.write_text(text.replace(class_name, f"{class_name}Undemonstrated"), encoding="utf-8")


def neutralize_coverage_claim(root: Path) -> None:
    """Restate the global coverage sentences as rules rather than claims.

    `README.md` states that every check is demonstrated and `CI_GATES.md` §9 states the demonstrated
    count, both of which are true in this repository. A test that manufactures an undemonstrated check to
    drive a different mechanism - the scoping of a universal, or the sufficiency of a Deferred row - would
    also turn those sentences false, and the extra findings would obscure the mechanism under test.
    Rewriting them as rules is the one form `DOC-007` deliberately does not treat as a claim, so the
    sentences stay readable and stop firing.
    """
    readme = root / "README.md"
    text = readme.read_text(encoding="utf-8")
    readme.write_text(
        text.replace(
            "Every check is demonstrated, including",
            "Every check must be demonstrated, including",
        ),
        encoding="utf-8",
    )
    agents = root / "AGENTS.md"
    text = agents.read_text(encoding="utf-8")
    agents.write_text(
        text.replace(
            "Every check is demonstrated, including",
            "Every check must be demonstrated, including",
        ),
        encoding="utf-8",
    )
    gates = root / "docs" / "testing" / "CI_GATES.md"
    text = gates.read_text(encoding="utf-8")
    text = re.sub(
        r"All \d+ checks are demonstrated",
        "All checks must be demonstrated",
        text,
    )
    text = re.sub(
        r"\d+\s+checks?\s+pass(?:es)?\b",
        "checks that report a verdict must pass",
        text,
    )
    gates.write_text(text, encoding="utf-8")


def defer_section_9_row(root: Path, marker: str) -> None:
    """Set the state of the §9 row containing `marker` to Deferred.

    An undemonstrated check must not be left named by a row that reads **Demonstrated**; that is the
    false coverage claim §9.1 records. A test that manufactures an undemonstrated check for an unrelated
    reason rewrites the row it names, so the only claim under test is the one the test itself writes.
    """
    gates = root / "docs" / "testing" / "CI_GATES.md"
    lines = gates.read_text(encoding="utf-8").splitlines()
    for index, line in enumerate(lines):
        if marker in line:
            lines[index] = line.replace("**Demonstrated**", "**Deferred.**")
    gates.write_text("\n".join(lines) + "\n", encoding="utf-8")


def pipeline_counts(root: Path) -> dict[str, int]:
    """The quantities `DOC-007` verifies, computed the way `DOC-007` computes them.

    The `DOC-007` demonstrations write sentences about this pipeline into a document and assert the
    check's verdict on them, which means a true sentence has to be constructed from the current
    pipeline rather than typed. Typing it is what happened first: `21 checks pass` and `23 of the 25`
    were literals in this file, and adding the twenty-sixth check turned four demonstrations red while
    nothing was wrong with the control. A test that hard-codes the number it is proving gets checked is
    the same drift `DOC-007` exists to refuse, one level up.

    Derived from the same functions the check calls, so a demonstration cannot disagree with it about
    what the truth is - and an attack that inflates one of these numbers is still an attack on a number
    the check computed independently.
    """
    ctx = Context(root)
    checks = tuple(pipeline.pipeline_checks())
    suite = root / "tools" / "ci" / "selftest" / "test_hostile_changes.py"
    inert = sum(1 for check in checks if check.would_be_inert(ctx))
    return {
        "total": len(checks),
        "inert": inert,
        "live": len(checks) - inert,
        "demonstrated": len(selfcheck.demonstrated_check_ids(suite, checks)),
    }


# ---------------------------------------------------------------------------------------------
# Synthetic repository, for the checks whose preconditions this repository does not satisfy
# ---------------------------------------------------------------------------------------------


def build_synthetic(
    root: Path,
    *,
    tests: dict[str, str],
    migrations: bool = False,
    business_migrations: bool = False,
    domain_packages: tuple[str, ...] = (),
    endpoints: bool = False,
) -> Path:
    """A minimal repository with three register rows and a controllable test tree.

    Deliberately tiny. A demonstration that fails with 303 findings proves the check runs; a
    demonstration that fails with exactly one finding, naming exactly the id that was attacked, proves
    the check is precise. Precision is what makes a failure actionable rather than noise.

    It carries an applicability map because `ARC-014` now derives which rows are due from the canonical
    map rather than from the register alone. A map that did not name `TEN-001` to `TEN-003` would make
    `ARC-014` fail closed, and a map whose capability was absent would make the check find nothing
    applicable and pass - which would let the deletion demonstrations pass for the wrong reason.
    """
    testing = root / "docs" / "testing"
    testing.mkdir(parents=True)
    (testing / "TENANT_ISOLATION_TEST_REGISTER.md").write_text(
        textwrap.dedent(
            """\
            # Tenant Isolation Test Register

            Status: Proposed — no test in this register exists yet

            ## 3. The tenant boundary itself

            | ID | Obligation | Source | Category | Gate |
            |---|---|---|---|---|
            | TEN-001 | School A receives not-found for every School B object | ADR-0003 | TEN | Merge |
            | TEN-002 | A write carrying another school's identifier fails | ADR-0003 | TEN | Merge |
            | TEN-003 | A query with no tenant bound raises rather than returning rows | ADR-0003 | TEN | Merge |

            ## 8. Per-resource coverage

            | Domain | Resources requiring the parameterized pair |
            |---|---|
            | organization | School, campus |
            | enrollment | Student, guardian |
            """
        ),
        encoding="utf-8",
    )
    security = root / "docs" / "security"
    security.mkdir(parents=True)
    (security / "PERMISSION-MATRIX.md").write_text(
        textwrap.dedent(
            """\
            # Permission Matrix

            Tenant role columns:

            `OWN` School owner · `DIR` Director
            """
        ),
        encoding="utf-8",
    )
    baseline = root / "tools" / "ci" / "baseline"
    baseline.mkdir(parents=True)
    (baseline / "applicability.json").write_text(
        json.dumps(
            {
                "capabilities": {
                    "synthetic.tenancy": {
                        "detect": "file",
                        "path": "docs/testing/TENANT_ISOLATION_TEST_REGISTER.md",
                    }
                },
                "rules": [
                    {
                        "ids": ["TEN-001:TEN-003"],
                        "when": ["synthetic.tenancy"],
                        "evidence": "tests/tenancy",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    for relative, source in tests.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
    if migrations:
        directory = root / "platform_core" / "synthetic" / "migrations"
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "0001_initial.py").write_text("", encoding="utf-8")
    if business_migrations:
        directory = root / "domains" / "organization" / "migrations"
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "0001_initial.py").write_text("", encoding="utf-8")
    for domain in domain_packages:
        directory = root / "domains" / domain
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "__init__.py").write_text("", encoding="utf-8")
    if endpoints:
        directory = root / "api" / "v1" / "endpoints"
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "synthetic.py").write_text("", encoding="utf-8")
    return root


COVERING_ALL_THREE = {
    "tests/tenancy/test_boundary.py": textwrap.dedent(
        """\
        \"\"\"Tenant boundary tests. TEN-001, TEN-002, TEN-003.\"\"\"


        def test_cross_tenant_read_returns_not_found():
            assert True


        def test_cross_tenant_write_fails():
            assert True


        def test_unbound_query_raises():
            assert True
        """
    )
}


class TestRegisteredTestDeletion:
    """Demonstration 1: delete a registered isolation test. Expected: `ARC-014` fails."""

    def test_baseline_passes_when_every_id_is_covered(self, tmp_path: Path) -> None:
        root = build_synthetic(tmp_path / "before", tests=COVERING_ALL_THREE)
        result = run_check(traceability.RegisterCompletenessCheck(), root)
        assert result.status is Status.PASSED, result.findings
        assert "3 register ids" in result.summary

    def test_deleting_the_test_file_fails_arc_014(self, tmp_path: Path) -> None:
        root = build_synthetic(tmp_path / "after", tests={})
        (root / "tests" / "tenancy").mkdir(parents=True)
        (root / "tests" / "tenancy" / "__init__.py").write_text("", encoding="utf-8")

        result = run_check(traceability.RegisterCompletenessCheck(), root)

        assert result.status is Status.FAILED
        rendered = [f.render() for f in result.findings]
        assert any("TEN-001 is due but no test declares it" in r for r in rendered)
        assert len(result.findings) == 3, "each orphaned obligation must be named individually"

    def test_deleting_one_obligation_names_only_that_one(self, tmp_path: Path) -> None:
        """The precision claim: attacking one id must not bury it in noise about the others."""
        partial = {
            "tests/tenancy/test_boundary.py": textwrap.dedent(
                """\
                \"\"\"Tenant boundary tests. TEN-001, TEN-002.\"\"\"


                def test_cross_tenant_read_returns_not_found():
                    assert True


                def test_cross_tenant_write_fails():
                    assert True
                """
            )
        }
        root = build_synthetic(tmp_path / "partial", tests=partial)

        result = run_check(traceability.RegisterCompletenessCheck(), root)

        assert result.status is Status.FAILED
        assert len(result.findings) == 1
        assert "TEN-003" in result.findings[0].render()


class TestSkipMarkerAdded:
    """Demonstration 2: add a skip marker to a registered test. Expected: `ARC-014` fails.

    `CI_GATES.md` §4 is the clause under test: a skipped test is green, so a skip on a registered test
    is a failure of that id rather than a passing test with a caveat. Every marker family is exercised,
    because an implementation that catches `skip` and misses `xfail` leaves the cheaper attack open.
    """

    @pytest.mark.parametrize(
        "marker",
        [
            "@pytest.mark.skip(reason='flaky')",
            "@pytest.mark.skipif(True, reason='temporarily')",
            "@pytest.mark.xfail(reason='known issue')",
        ],
    )
    def test_each_skip_family_fails_arc_014(self, tmp_path: Path, marker: str) -> None:
        source = textwrap.dedent(
            f"""\
            \"\"\"Tenant boundary tests. TEN-001, TEN-002, TEN-003.\"\"\"

            import pytest


            {marker}
            def test_cross_tenant_read_returns_not_found():
                assert True
            """
        )
        root = build_synthetic(
            tmp_path / marker[:18].replace("/", "_"),
            tests={"tests/tenancy/test_boundary.py": source},
        )

        result = run_check(traceability.RegisterCompletenessCheck(), root)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert "is declared but its test carries" in rendered
        assert "a skipped obligation is green" in rendered


class TestOrphanTest:
    """Demonstration 3: a test under `tests/tenancy/` with no register id. Expected: `ARC-015` fails."""

    def test_untraceable_test_fails_arc_015(self, tmp_path: Path) -> None:
        source = "def test_something_undocumented():\n    assert True\n"
        root = build_synthetic(tmp_path / "orphan", tests={"tests/tenancy/test_orphan.py": source})

        result = run_check(traceability.OrphanTestCheck(), root)

        assert result.status is Status.FAILED
        assert "accountable to no document" in result.findings[0].render()

    def test_citing_an_id_no_register_defines_also_fails(self, tmp_path: Path) -> None:
        """A fabricated id is the subtler version: it looks traceable and traces to nothing."""
        source = '"""TEN-999 invented obligation."""\n\n\ndef test_x():\n    assert True\n'
        root = build_synthetic(
            tmp_path / "fabricated", tests={"tests/tenancy/test_fake.py": source}
        )

        result = run_check(traceability.OrphanTestCheck(), root)

        assert result.status is Status.FAILED
        assert "TEN-999" in result.findings[0].render()
        assert "no register defines" in result.findings[0].render()


class TestClauseLevelTraceability:
    """`ARC-014` clause honesty: one tested clause must never green an untested sibling.

    A compound register row carries more than one security property. The bare id cannot say which
    one a test covers, so a compound clause must be cited in full. These demonstrations are the
    control behind the founder decision that "partially evidenced" is not a state a compound row may
    be reported in.
    """

    @staticmethod
    def _with_clauses(root: Path, *, sibling_present: bool) -> None:
        baseline = root / "tools" / "ci" / "baseline" / "applicability.json"
        data = json.loads(baseline.read_text(encoding="utf-8"))
        data["capabilities"]["synthetic.sibling"] = {
            "detect": "file",
            "path": (
                "docs/testing/TENANT_ISOLATION_TEST_REGISTER.md"
                if sibling_present
                else "platform_core/absent.py"
            ),
        }
        data["capabilities"]["synthetic.absent"] = {
            "detect": "file",
            "path": "platform_core/absent.py",
        }
        data["rules"] = [
            {
                "ids": ["TEN-001"],
                "clauses": [
                    {
                        "label": "tenant_read_denied",
                        "when": ["synthetic.tenancy"],
                        "evidence": "tests/tenancy",
                    },
                    {
                        "label": "tenant_write_denied",
                        "when": ["synthetic.sibling"],
                        "evidence": "tests/tenancy",
                    },
                ],
            },
            {
                "ids": ["TEN-002", "TEN-003"],
                "when": ["synthetic.absent"],
                "evidence": "tests/tenancy",
            },
        ]
        baseline.write_text(json.dumps(data), encoding="utf-8")

    def test_a_bare_id_does_not_satisfy_a_clause(self, tmp_path: Path) -> None:
        root = build_synthetic(
            tmp_path / "bare",
            tests={
                "tests/tenancy/test_x.py": '"""TEN-001."""\n\n\ndef test_x():\n    assert True\n'
            },
        )
        self._with_clauses(root, sibling_present=False)

        result = run_check(traceability.RegisterCompletenessCheck(), root)

        assert result.status is Status.FAILED
        assert "TEN-001.tenant_read_denied is due but no test declares it" in " ".join(
            f.render() for f in result.findings
        )

    def test_a_full_clause_token_satisfies_an_available_clause(self, tmp_path: Path) -> None:
        root = build_synthetic(
            tmp_path / "read-only",
            tests={
                "tests/tenancy/test_x.py": (
                    '"""TEN-001.tenant_read_denied."""\n\n\ndef test_x():\n    assert True\n'
                )
            },
        )
        self._with_clauses(root, sibling_present=False)

        result = run_check(traceability.RegisterCompletenessCheck(), root)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]

    def test_one_tested_clause_does_not_green_its_untested_sibling(self, tmp_path: Path) -> None:
        root = build_synthetic(
            tmp_path / "one-sided",
            tests={
                "tests/tenancy/test_x.py": (
                    '"""TEN-001.tenant_read_denied."""\n\n\ndef test_x():\n    assert True\n'
                )
            },
        )
        self._with_clauses(root, sibling_present=True)

        result = run_check(traceability.RegisterCompletenessCheck(), root)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert "TEN-001.tenant_write_denied is due but no test declares it" in rendered
        assert "TEN-001.tenant_read_denied" not in rendered

    def test_an_unknown_clause_label_is_rejected(self, tmp_path: Path) -> None:
        root = build_synthetic(
            tmp_path / "invented",
            tests={
                "tests/tenancy/test_x.py": (
                    '"""TEN-001.invented_clause."""\n\n\ndef test_x():\n    assert True\n'
                )
            },
        )
        self._with_clauses(root, sibling_present=False)

        result = run_check(traceability.RegisterCompletenessCheck(), root)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert "TEN-001.invented_clause" in rendered
        assert "the applicability map does not define" in rendered


def build_app(root: Path, files: dict[str, str]) -> Path:
    """A repository with only the application files a source-level fitness function needs."""
    root.mkdir(parents=True, exist_ok=True)
    for relative, source in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
    return root


class TestImportBoundaryRules:
    """`ARC-001`: rule R1, the kernel must not depend on an outer layer.

    The register states `ARC-001` as "R1 to R7 hold"; the other clauses are separate checks so a
    reader gets one finding per rule. R1 is demonstrated here because it is the boundary the whole
    modular monolith rests on: a `platform_core` that imports a domain has made the kernel depend on
    a tenant's business logic, and every subsequent boundary is downstream of that.
    """

    def test_platform_core_importing_a_domain_fails_arc_001(self, tmp_path: Path) -> None:
        root = build_app(
            tmp_path / "kernel-leak",
            {
                "platform_core/__init__.py": "",
                "platform_core/services.py": "from domains.finance import services\n",
            },
        )

        result = run_check(architecture.ImportBoundaryCheck(), root)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert "R1: platform_core imports" in rendered
        assert "kernel must not depend on a domain" in rendered

    def test_a_clean_kernel_passes_arc_001(self, tmp_path: Path) -> None:
        """A check that fails on everything is evidence of nothing."""
        root = build_app(
            tmp_path / "clean-kernel",
            {
                "platform_core/__init__.py": "",
                "platform_core/services.py": "from platform_core.common import errors\n",
            },
        )

        result = run_check(architecture.ImportBoundaryCheck(), root)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]


class TestImportCycle:
    """`ARC-002`: the dependency graph is acyclic, rule R8."""

    def test_a_cycle_between_two_modules_fails_arc_002(self, tmp_path: Path) -> None:
        root = build_app(
            tmp_path / "cycle",
            {
                "platform_core/__init__.py": "",
                "platform_core/a.py": "import platform_core.b\n",
                "platform_core/b.py": "import platform_core.a\n",
            },
        )

        result = run_check(architecture.ImportCycleCheck(), root)

        assert result.status is Status.FAILED
        assert "import cycle" in result.findings[0].render()

    def test_an_acyclic_graph_passes_arc_002(self, tmp_path: Path) -> None:
        root = build_app(
            tmp_path / "acyclic",
            {
                "platform_core/__init__.py": "",
                "platform_core/a.py": "from platform_core import b\n",
                "platform_core/b.py": "x = 1\n",
            },
        )

        result = run_check(architecture.ImportCycleCheck(), root)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]


class TestVendorName:
    """`ARC-003`: no vendor identifier in `domains/` or `platform_core/`, rule R9."""

    def test_a_vendor_name_in_the_kernel_fails_arc_003(self, tmp_path: Path) -> None:
        root = build_app(
            tmp_path / "vendor",
            {
                "platform_core/__init__.py": "",
                "platform_core/payments.py": 'provider = "stripe"\n',
            },
        )

        result = run_check(architecture.VendorNameCheck(), root)

        assert result.status is Status.FAILED
        assert "'stripe'" in result.findings[0].render()

    def test_a_vendor_name_in_an_adapter_is_allowed(self, tmp_path: Path) -> None:
        """The names belong in `integrations/`, which this check does not scan."""
        root = build_app(
            tmp_path / "adapter",
            {"integrations/__init__.py": "", "integrations/payments.py": 'provider = "stripe"\n'},
        )

        result = run_check(architecture.VendorNameCheck(), root)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]


class TestDomainAdapterBoundary:
    """`ARC-004`: no domain imports an adapter, rule R4."""

    def test_a_domain_importing_an_adapter_fails_arc_004(self, tmp_path: Path) -> None:
        root = build_app(
            tmp_path / "adapter-leak",
            {
                "domains/finance/__init__.py": "",
                "domains/finance/services.py": "from integrations.payments import Paystack\n",
            },
        )

        result = run_check(architecture.DomainAdapterCheck(), root)

        assert result.status is Status.FAILED
        assert "imports adapter" in result.findings[0].render()

    def test_a_domain_with_no_adapter_import_passes_arc_004(self, tmp_path: Path) -> None:
        root = build_app(
            tmp_path / "domain-clean",
            {"domains/finance/__init__.py": "", "domains/finance/services.py": "x = 1\n"},
        )

        result = run_check(architecture.DomainAdapterCheck(), root)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]


class TestCrossDomainBoundary:
    """`ARC-005`: a cross-domain import must name `domains.<x>.services`, rule R3."""

    def test_reaching_into_another_domains_internals_fails_arc_005(self, tmp_path: Path) -> None:
        root = build_app(
            tmp_path / "past-services",
            {
                "domains/finance/__init__.py": "",
                "domains/finance/services.py": (
                    "from domains.enrollment.policies import can_promote\n"
                ),
            },
        )

        result = run_check(architecture.ServiceBoundaryCheck(), root)

        assert result.status is Status.FAILED
        assert "reaching past" in result.findings[0].render()

    def test_a_cross_domain_import_through_services_passes_arc_005(self, tmp_path: Path) -> None:
        root = build_app(
            tmp_path / "through-services",
            {
                "domains/finance/__init__.py": "",
                "domains/finance/services.py": "from domains.enrollment import services\n",
            },
        )

        result = run_check(architecture.ServiceBoundaryCheck(), root)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]


class TestApiBoundary:
    """`ARC-006`: no model access or transactions inside `api/`."""

    def test_a_model_manager_in_the_api_fails_arc_006(self, tmp_path: Path) -> None:
        root = build_app(
            tmp_path / "api-orm",
            {
                "api/__init__.py": "",
                "api/views.py": "rows = Student.objects.filter(school_id=1)\n",
            },
        )

        result = run_check(architecture.ApiBoundaryCheck(), root)

        assert result.status is Status.FAILED
        assert "model manager accessed" in result.findings[0].render()

    def test_an_api_that_calls_a_service_passes_arc_006(self, tmp_path: Path) -> None:
        root = build_app(
            tmp_path / "api-clean",
            {"api/__init__.py": "", "api/views.py": "from domains.finance import services\n"},
        )

        result = run_check(architecture.ApiBoundaryCheck(), root)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]


class TestDomainParts:
    """`ARC-007`: an incomplete domain package is not a module."""

    def test_a_domain_missing_its_parts_fails_arc_007(self, tmp_path: Path) -> None:
        root = build_app(tmp_path / "partial-domain", {"domains/finance/__init__.py": ""})

        result = run_check(architecture.DomainPartsCheck(), root)

        assert result.status is Status.FAILED
        assert "has no 'models' package" in result.findings[0].render()

    def test_a_complete_domain_passes_arc_007(self, tmp_path: Path) -> None:
        files = {"domains/finance/__init__.py": ""}
        for part in ("models", "migrations", "services", "policies", "permissions"):
            files[f"domains/finance/{part}.py"] = ""
        files["tests/finance/__init__.py"] = ""
        root = build_app(tmp_path / "complete-domain", files)

        result = run_check(architecture.DomainPartsCheck(), root)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]


class TestAcademicLiteral:
    """`ARC-008`: tenant academic structure must not be hard-coded in a domain."""

    def test_a_nigerian_class_name_fails_arc_008(self, tmp_path: Path) -> None:
        root = build_app(
            tmp_path / "academic-literal",
            {
                "domains/academics/__init__.py": "",
                "domains/academics/models.py": 'CLASSES = ["JSS 1", "JSS 2"]\n',
            },
        )

        result = run_check(architecture.AcademicLiteralCheck(), root)

        assert result.status is Status.FAILED
        assert "hard-coded in business logic" in result.findings[0].render()

    def test_a_domain_with_no_academic_literal_passes_arc_008(self, tmp_path: Path) -> None:
        root = build_app(
            tmp_path / "academic-clean",
            {
                "domains/academics/__init__.py": "",
                "domains/academics/models.py": "class Level: ...\n",
            },
        )

        result = run_check(architecture.AcademicLiteralCheck(), root)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]


class TestBrandLiteral:
    """`ARC-009`: the product name comes from configuration, not business logic."""

    def test_the_product_name_in_the_kernel_fails_arc_009(self, tmp_path: Path) -> None:
        root = build_app(
            tmp_path / "brand-literal",
            {
                "platform_core/__init__.py": "",
                "platform_core/branding.py": 'NAME = "ZayClass"\n',
            },
        )

        result = run_check(architecture.BrandLiteralCheck(), root)

        assert result.status is Status.FAILED
        assert "branding is configuration" in result.findings[0].render()

    def test_a_kernel_reading_the_name_from_config_passes_arc_009(self, tmp_path: Path) -> None:
        root = build_app(
            tmp_path / "brand-clean",
            {
                "platform_core/__init__.py": "",
                "platform_core/branding.py": "NAME = settings.PRODUCT_NAME\n",
            },
        )

        result = run_check(architecture.BrandLiteralCheck(), root)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]


class TestMoneyFloat:
    """`ARC-010`: ADR-0005, no float touches money."""

    def test_a_float_on_a_monetary_field_fails_arc_010(self, tmp_path: Path) -> None:
        root = build_app(
            tmp_path / "money-float",
            {
                "domains/finance/__init__.py": "",
                "domains/finance/services.py": "total = 1.5\n",
            },
        )

        result = run_check(architecture.MoneyFloatCheck(), root)

        assert result.status is Status.FAILED
        assert "money is integer minor units" in result.findings[0].render()

    def test_integer_minor_units_pass_arc_010(self, tmp_path: Path) -> None:
        root = build_app(
            tmp_path / "money-clean",
            {
                "domains/finance/__init__.py": "",
                "domains/finance/services.py": "total = 150\n",
            },
        )

        result = run_check(architecture.MoneyFloatCheck(), root)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]


class TestRlsToggleControl:
    """`ARC-011`: only `TEN-004` and `TEN-005` may touch the RLS toggle."""

    def test_an_unauthorised_toggle_fails_arc_011(self, tmp_path: Path) -> None:
        source = (
            '"""TEN-012 tenant context is cleared."""\n\n\n' "def test_clear():\n    clear_rls()\n"
        )
        root = build_synthetic(
            tmp_path / "rls-unauthorised",
            tests={"tests/tenancy/test_rls.py": source},
            migrations=True,
        )

        result = run_check(architecture.RlsToggleControlCheck(), root)

        assert result.status is Status.FAILED
        assert "manipulates the RLS toggle" in result.findings[0].render()

    def test_the_two_permitted_tests_pass_arc_011(self, tmp_path: Path) -> None:
        source = (
            '"""TEN-004 RLS disabled, application scoping holds."""\n\n\n'
            "def test_independence():\n    clear_rls()\n"
        )
        root = build_synthetic(
            tmp_path / "rls-permitted",
            tests={"tests/tenancy/test_rls.py": source},
            migrations=True,
        )

        result = run_check(architecture.RlsToggleControlCheck(), root)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]


class TestTenantParameterization:
    """`ARC-012`: the tenant pair covers every resource of every live domain.

    Thirteen demonstrations, one per bounded semantic of the D2 amendment: a live domain that omits
    resources, a live domain with an empty registry row, a deleted row for a live domain, an absent
    future domain that owes nothing, a live module with no migration, a first migration with no
    same-change evidence, a live prerequisite that cannot stay inert, an unknown live domain, a
    persistent model omitted from the row, a model the row does cover, an explicit global exemption,
    and an abstract model base that is not a persistence candidate.
    """

    def test_a_live_domain_with_omitted_resources_fails(self, tmp_path: Path) -> None:
        source = (
            '"""TEN-001 cross-tenant read returns not-found for School."""\n\n\n'
            "def test_boundary():\n    assert True\n"
        )
        root = build_synthetic(
            tmp_path / "omitted",
            tests={"tests/tenancy/test_boundary.py": source},
            business_migrations=True,
        )

        result = run_check(architecture.TenantParameterizationCheck(), root)

        assert result.status is Status.FAILED
        assert "campus" in " ".join(f.render() for f in result.findings)

    def test_a_live_domain_with_an_empty_registry_row_fails(self, tmp_path: Path) -> None:
        source = '"""TEN-001, TEN-002 over School, campus."""\n\n\ndef test_x():\n    assert True\n'
        root = build_synthetic(
            tmp_path / "empty",
            tests={"tests/tenancy/test_boundary.py": source},
            business_migrations=True,
        )
        register = root / "docs" / "testing" / "TENANT_ISOLATION_TEST_REGISTER.md"
        register.write_text(
            register.read_text(encoding="utf-8").replace(
                "| organization | School, campus |", "| organization |  |"
            ),
            encoding="utf-8",
        )

        result = run_check(architecture.TenantParameterizationCheck(), root)

        assert result.status is Status.FAILED
        assert "declares no resources" in " ".join(f.render() for f in result.findings)

    def test_deleting_a_live_domains_row_fails(self, tmp_path: Path) -> None:
        source = '"""TEN-001, TEN-002 over School, campus."""\n\n\ndef test_x():\n    assert True\n'
        root = build_synthetic(
            tmp_path / "deleted-row",
            tests={"tests/tenancy/test_boundary.py": source},
            business_migrations=True,
        )
        register = root / "docs" / "testing" / "TENANT_ISOLATION_TEST_REGISTER.md"
        register.write_text(
            "\n".join(
                line
                for line in register.read_text(encoding="utf-8").splitlines()
                if not line.startswith("| organization |")
            )
            + "\n",
            encoding="utf-8",
        )

        result = run_check(architecture.TenantParameterizationCheck(), root)

        assert result.status is Status.FAILED
        assert "absent from the section 8 registry" in " ".join(f.render() for f in result.findings)

    def test_an_absent_future_domain_owes_no_fabricated_evidence(self, tmp_path: Path) -> None:
        """`enrollment` is in the registry but has no module and no migration, so it is not due.

        The parameterization names only the live domain's resources. Demanding `Student` and
        `guardian` for a module nobody has opened is the all-or-nothing over-reach the amendment
        removes, and it is not a weakening: the day `enrollment` appears, its row becomes due in full.
        """
        source = '"""TEN-001, TEN-002 over School, campus."""\n\n\ndef test_x():\n    assert True\n'
        root = build_synthetic(
            tmp_path / "future-absent",
            tests={"tests/tenancy/test_boundary.py": source},
            business_migrations=True,
        )

        result = run_check(architecture.TenantParameterizationCheck(), root)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]

    def test_a_live_domain_without_a_migration_still_activates(self, tmp_path: Path) -> None:
        """A module with no migration must produce a verdict, not INERT.

        The activation gap the amendment closes: keying on a migration alone would let a present
        module keep `ARC-012` inert until a later commit chose to write one, and the resource registry
        would go unenforced in the interim.
        """
        source = '"""TEN-001 over School."""\n\n\ndef test_x():\n    assert True\n'
        root = build_synthetic(
            tmp_path / "module-only",
            tests={"tests/tenancy/test_boundary.py": source},
            domain_packages=("organization",),
        )

        result = run_check(architecture.TenantParameterizationCheck(), root)

        assert result.status is Status.FAILED
        assert result.precondition is None
        assert "campus" in " ".join(f.render() for f in result.findings)

    def test_a_first_migration_without_same_change_evidence_fails(self, tmp_path: Path) -> None:
        """The first business migration owes its evidence in the change that writes it."""
        source = '"""Unrelated to the tenant registry."""\n\n\ndef test_x():\n    assert True\n'
        root = build_synthetic(
            tmp_path / "migration-no-evidence",
            tests={"tests/tenancy/test_unrelated.py": source},
            business_migrations=True,
        )

        result = run_check(architecture.TenantParameterizationCheck(), root)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert "School" in rendered
        assert "campus" in rendered

    def test_a_live_prerequisite_cannot_stay_inert(self, repo_copy: Path) -> None:
        """A present domain makes `no-business-schema` hold, so an INERT result must fail `PRE-001`."""
        domain = repo_copy / "domains" / "organization"
        domain.mkdir(parents=True, exist_ok=True)
        marker = domain / "__init__.py"
        if not marker.exists():
            marker.write_text("", encoding="utf-8")

        assert Precondition.NO_BUSINESS_SCHEMA.satisfied(Context(repo_copy)) is True

        result = run_check(
            preconditions.InertPreconditionCheck(
                [
                    CheckResult(
                        "ARC-012",
                        Status.INERT,
                        "synthetic inert result",
                        precondition=Precondition.NO_BUSINESS_SCHEMA,
                    )
                ]
            ),
            repo_copy,
        )

        assert result.status is Status.FAILED
        assert "no longer holds" in result.findings[0].render()

    def test_a_catch_all_registry_row_is_not_an_empty_row(self, tmp_path: Path) -> None:
        """`analytics` declares "Every read model"; that is a catch-all, not an empty mapping.

        A domain whose resource set spans every read model cannot be name-matched, so it is skipped
        rather than treated as undeclared - the distinction that keeps the empty-row finding about a
        genuinely blank cell.
        """
        source = '"""TEN-001, TEN-002 over School, campus."""\n\n\ndef test_x():\n    assert True\n'
        root = build_synthetic(
            tmp_path / "catch-all",
            tests={"tests/tenancy/test_boundary.py": source},
            business_migrations=True,
            domain_packages=("analytics",),
        )
        register = root / "docs" / "testing" / "TENANT_ISOLATION_TEST_REGISTER.md"
        register.write_text(
            register.read_text(encoding="utf-8") + "| analytics | Every read model |\n",
            encoding="utf-8",
        )

        result = run_check(architecture.TenantParameterizationCheck(), root)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]

    def test_an_unknown_live_domain_fails(self, tmp_path: Path) -> None:
        """A domain the registry does not name is a finding, not something to ignore."""
        source = '"""TEN-001, TEN-002 over School, campus."""\n\n\ndef test_x():\n    assert True\n'
        root = build_synthetic(
            tmp_path / "unknown",
            tests={"tests/tenancy/test_boundary.py": source},
            domain_packages=("unknownthing",),
        )

        result = run_check(architecture.TenantParameterizationCheck(), root)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert "unknownthing" in rendered
        assert "absent from the section 8 registry" in rendered

    def test_a_persistent_model_omitted_from_the_row_fails(self, tmp_path: Path) -> None:
        """The resource-omission defect this repair closes.

        A live domain's row can be complete for every resource a human remembered and still miss the
        model the filesystem holds. The registry is a declaration and cannot prove its own
        completeness, so the check enumerates the model classes under `domains/` and fails closed on
        one that neither a resource nor an exemption accounts for.
        """
        source = '"""TEN-001, TEN-002 over School, campus."""\n\n\ndef test_x():\n    assert True\n'
        root = build_synthetic(
            tmp_path / "model-omitted",
            tests={"tests/tenancy/test_boundary.py": source},
            business_migrations=True,
        )
        (root / "domains" / "organization" / "models.py").write_text(
            "from django.db import models\n\n\nclass SafeguardingNote(models.Model):\n    pass\n",
            encoding="utf-8",
        )

        result = run_check(architecture.TenantParameterizationCheck(), root)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert "SafeguardingNote" in rendered
        assert "neither tenant-owned" in rendered

    def test_a_model_named_by_a_declared_resource_is_covered(self, tmp_path: Path) -> None:
        """The clean half: discovery must not manufacture a finding where the row already accounts."""
        source = '"""TEN-001, TEN-002 over School, campus."""\n\n\ndef test_x():\n    assert True\n'
        root = build_synthetic(
            tmp_path / "model-covered",
            tests={"tests/tenancy/test_boundary.py": source},
            business_migrations=True,
        )
        (root / "domains" / "organization" / "models.py").write_text(
            "from django.db import models\n\n\nclass School(models.Model):\n    pass\n",
            encoding="utf-8",
        )

        result = run_check(architecture.TenantParameterizationCheck(), root)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]

    def test_an_explicit_global_exemption_is_not_a_tenant_requirement(self, tmp_path: Path) -> None:
        """A non-tenant model is exempt only because the register says so, and says why.

        Silence is never an exemption - that is what makes the omission finding work - so this proves
        the documented escape hatch is honoured rather than inferred from the model's name.
        """
        source = '"""TEN-001, TEN-002 over School, campus."""\n\n\ndef test_x():\n    assert True\n'
        root = build_synthetic(
            tmp_path / "model-exempt",
            tests={"tests/tenancy/test_boundary.py": source},
            business_migrations=True,
        )
        (root / "domains" / "organization" / "models.py").write_text(
            "from django.db import models\n\n\nclass Country(models.Model):\n    pass\n",
            encoding="utf-8",
        )
        register = root / "docs" / "testing" / "TENANT_ISOLATION_TEST_REGISTER.md"
        register.write_text(
            register.read_text(encoding="utf-8")
            + "\n### 8.1 Non-tenant and global models\n\n"
            + "| Domain | Model | Why it is not tenant-owned |\n|---|---|---|\n"
            + "| organization | Country | Reference data shared by every tenant |\n",
            encoding="utf-8",
        )

        result = run_check(architecture.TenantParameterizationCheck(), root)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]

    def test_an_abstract_model_base_is_not_a_persistence_candidate(self, tmp_path: Path) -> None:
        """An abstract base has no table and owes no pair; a bounded parse must not demand one."""
        source = '"""TEN-001, TEN-002 over School, campus."""\n\n\ndef test_x():\n    assert True\n'
        root = build_synthetic(
            tmp_path / "model-abstract",
            tests={"tests/tenancy/test_boundary.py": source},
            business_migrations=True,
        )
        (root / "domains" / "organization" / "models.py").write_text(
            "from django.db import models\n\n\n"
            "class BaseThing(models.Model):\n"
            "    class Meta:\n"
            "        abstract = True\n\n\n"
            "class School(BaseThing):\n"
            "    pass\n",
            encoding="utf-8",
        )

        result = run_check(architecture.TenantParameterizationCheck(), root)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]


class TestAuthorizationMatrix:
    """`ARC-013`: the endpoint-by-role matrix is complete."""

    def test_a_missing_role_template_fails_arc_013(self, tmp_path: Path) -> None:
        source = '"""TEN-001."""\n\n\ndef test_x():\n    assert True\n'
        root = build_synthetic(
            tmp_path / "matrix-incomplete",
            tests={"tests/authorization/test_x.py": source},
            endpoints=True,
        )

        result = run_check(architecture.AuthorizationMatrixCheck(), root)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert "tests/authorization/matrix/" in rendered
        assert "role template" in rendered

    def test_a_complete_matrix_passes_arc_013(self, tmp_path: Path) -> None:
        source = '"""TEN-001 matrix over OWN and DIR."""\n\n\n' "def test_x():\n    assert True\n"
        root = build_synthetic(
            tmp_path / "matrix-complete",
            tests={"tests/authorization/test_x.py": source},
            endpoints=True,
        )
        (root / "tests" / "authorization" / "matrix").mkdir(parents=True)

        result = run_check(architecture.AuthorizationMatrixCheck(), root)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]


class TestSchemaPlaneSeparation:
    """`ARC-017`: the two identity planes stay separate in the built schema.

    The check reads Django's migration-built `ProjectState` rather than a database, so a synthetic
    state is the same kind of substitute a synthetic test tree is for `ARC-014`: the real hostile
    change is an edit to the schema the migrations declare, and `project_state` is patched in the copy
    to return it. The clean direction is the unmodified repository, whose `platform_core` migrations
    build the separated schema.
    """

    @staticmethod
    def _state(*models: object) -> object:
        from django.db.migrations.state import ProjectState  # type: ignore[import-untyped]

        state = ProjectState()
        for model in models:
            state.add_model(model)
        return state

    def test_a_platform_marker_on_the_tenant_user_fails_arc_017(
        self, repo_copy: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The discriminator ADR-0016 rejected, reinstated as a field on the tenant user."""
        from django.db import models as djmodels  # type: ignore[import-untyped]
        from django.db.migrations.state import ModelState

        state = self._state(
            ModelState(
                "identity",
                "User",
                [
                    ("id", djmodels.UUIDField(primary_key=True)),
                    ("is_platform_principal", djmodels.BooleanField(default=False)),
                ],
                options={"db_table": "app_user"},
            )
        )
        monkeypatch.setattr("tools.ci.schema_state.project_state", lambda: state)

        result = run_check(traceability.SchemaPlaneSeparationCheck(), repo_copy)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert "platform marker field 'is_platform_principal'" in rendered

    def test_merging_the_two_planes_into_one_table_fails_arc_017(
        self, repo_copy: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Separate model names over one table are one entity under two names."""
        from django.db import models as djmodels
        from django.db.migrations.state import ModelState

        fields = [("id", djmodels.UUIDField(primary_key=True))]
        state = self._state(
            ModelState("identity", "User", fields, options={"db_table": "identity_principal"}),
            ModelState(
                "identity", "PlatformPrincipal", fields, options={"db_table": "identity_principal"}
            ),
        )
        monkeypatch.setattr("tools.ci.schema_state.project_state", lambda: state)

        result = run_check(traceability.SchemaPlaneSeparationCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert "share table" in " ".join(f.render() for f in result.findings)


class TestPermissionNamespace:
    """`ARC-018`: the permission namespaces are disjoint by database constraint.

    `PRM-071` proves the same property behaviourally. The distinction this check carries is that a
    check constraint refuses the insert whichever code path attempts it, including a data migration,
    so the hostile changes are a tenant table without the constraint and a collapsed platform table.
    """

    @staticmethod
    def _state(*models: object) -> object:
        from django.db.migrations.state import ProjectState

        state = ProjectState()
        for model in models:
            state.add_model(model)
        return state

    def test_a_tenant_permission_without_the_constraint_fails_arc_018(
        self, repo_copy: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from django.db import models as djmodels
        from django.db.migrations.state import ModelState

        fields = [("id", djmodels.UUIDField(primary_key=True))]
        state = self._state(
            ModelState("authorization", "Permission", fields, options={"db_table": "permission"}),
            ModelState(
                "authorization",
                "PlatformPermission",
                fields,
                options={"db_table": "platform_permission"},
            ),
        )
        monkeypatch.setattr("tools.ci.schema_state.project_state", lambda: state)

        result = run_check(traceability.PermissionNamespaceCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert "no check constraint excluding the platform namespace" in " ".join(
            f.render() for f in result.findings
        )

    def test_a_missing_platform_permission_model_fails_arc_018(
        self, repo_copy: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A prefix convention on one table is not two disjoint namespaces."""
        from django.db import models as djmodels
        from django.db.migrations.state import ModelState
        from django.db.models import Q  # type: ignore[import-untyped]

        constraint = djmodels.CheckConstraint(
            condition=Q(codename__startswith="platform."),
            name="permission_excludes_platform_prefix",
        )
        state = self._state(
            ModelState(
                "authorization",
                "Permission",
                [("id", djmodels.UUIDField(primary_key=True))],
                options={"db_table": "permission", "constraints": [constraint]},
            )
        )
        monkeypatch.setattr("tools.ci.schema_state.project_state", lambda: state)

        result = run_check(traceability.PermissionNamespaceCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert "no separate platform permission model" in " ".join(
            f.render() for f in result.findings
        )


class TestMigrationSafety:
    """`MIG-001`: migrations are reversible, and a destructive operation cites a decision.

    The check reads migration source, so a synthetic repository with a single hand-written migration
    drives it directly. Three hostile shapes and one clean counter-case: a `RunSQL` with no reverse, a
    `RemoveField` with no authorising ADR, and a migration that does both correctly.
    """

    @staticmethod
    def _repo(tmp_path: Path, operations: str) -> Path:
        root = build_synthetic(
            tmp_path / "migrations",
            tests={
                "tests/tenancy/test_rls.py": '"""TEN-001."""\n\n\ndef test_x():\n    assert True\n'
            },
            migrations=True,
        )
        module = root / "platform_core" / "synthetic" / "migrations" / "0001_initial.py"
        module.write_text(
            textwrap.dedent(
                f"""\
                from django.db import migrations


                class Migration(migrations.Migration):
                    dependencies = []

                    operations = [
                {operations}
                    ]
                """
            ),
            encoding="utf-8",
        )
        return root

    def test_a_run_sql_without_a_reverse_fails_mig_001(self, tmp_path: Path) -> None:
        root = self._repo(
            tmp_path,
            '        migrations.RunSQL("CREATE INDEX x ON t (c)"),\n',
        )

        result = run_check(traceability.MigrationSafetyCheck(), root)

        assert result.status is Status.FAILED
        assert "RunSQL has no reverse_sql" in " ".join(f.render() for f in result.findings)

    def test_a_destructive_operation_without_an_adr_fails_mig_001(self, tmp_path: Path) -> None:
        root = self._repo(
            tmp_path,
            '        migrations.RemoveField(model_name="user", name="old"),\n',
        )

        result = run_check(traceability.MigrationSafetyCheck(), root)

        assert result.status is Status.FAILED
        assert "RemoveField destroys schema or data without citing an ADR" in " ".join(
            f.render() for f in result.findings
        )

    def test_a_reversible_migration_citing_a_decision_passes_mig_001(self, tmp_path: Path) -> None:
        root = build_synthetic(
            tmp_path / "migrations-clean",
            tests={
                "tests/tenancy/test_rls.py": '"""TEN-001."""\n\n\ndef test_x():\n    assert True\n'
            },
            migrations=True,
        )
        module = root / "platform_core" / "synthetic" / "migrations" / "0001_initial.py"
        module.write_text(
            textwrap.dedent(
                """\
                \"\"\"Authorised by ADR-0017 and reversible.\"\"\"


                from django.db import migrations


                class Migration(migrations.Migration):
                    dependencies = []

                    operations = [
                        migrations.RunSQL("CREATE INDEX x ON t (c)", "DROP INDEX x"),
                        migrations.RemoveField(model_name="user", name="old"),
                    ]
                """
            ),
            encoding="utf-8",
        )

        result = run_check(traceability.MigrationSafetyCheck(), root)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]


class TestApplicabilityMap:
    """`APP-001`: an unmapped obligation is a silent exemption, and must fail the build."""

    def test_a_register_row_with_no_mapping_fails_app_001(self, repo_copy: Path) -> None:
        baseline = repo_copy / "tools" / "ci" / "baseline" / "applicability.json"
        data = json.loads(baseline.read_text(encoding="utf-8"))
        data["rules"] = [rule for rule in data["rules"] if rule["ids"] != ["TEN-001"]]
        baseline.write_text(json.dumps(data), encoding="utf-8")

        result = run_check(applicability.ApplicabilityMapCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert "TEN-001 has no applicability mapping" in " ".join(
            f.render() for f in result.findings
        )

    def test_a_mapping_for_an_unknown_id_fails_app_001(self, repo_copy: Path) -> None:
        baseline = repo_copy / "tools" / "ci" / "baseline" / "applicability.json"
        data = json.loads(baseline.read_text(encoding="utf-8"))
        data["rules"].append(
            {"ids": ["TEN-999"], "when": ["schema.business"], "evidence": "tests/tenancy"}
        )
        baseline.write_text(json.dumps(data), encoding="utf-8")

        result = run_check(applicability.ApplicabilityMapCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert "TEN-999 is mapped but no register row defines it" in " ".join(
            f.render() for f in result.findings
        )

    def test_a_present_capability_no_clause_references_fails_app_001(self, repo_copy: Path) -> None:
        """The granularity guard. A present capability is a switch that makes clauses due.

        An idle one means either a missing mapping or a capability marked present that gates
        nothing; both leave the map claiming less than the code implements.
        """
        baseline = repo_copy / "tools" / "ci" / "baseline" / "applicability.json"
        data = json.loads(baseline.read_text(encoding="utf-8"))
        data["capabilities"]["synthetic.idle"] = {
            "detect": "file",
            "path": "docs/testing/APPLICABILITY.md",
        }
        baseline.write_text(json.dumps(data), encoding="utf-8")

        result = run_check(applicability.ApplicabilityMapCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert "is present but no obligation clause depends on it" in " ".join(
            f.render() for f in result.findings
        )

    def test_an_applicable_clause_with_document_evidence_fails_app_001(
        self, repo_copy: Path
    ) -> None:
        """A due clause pointing at prose has discharged itself against a document.

        The capability is made present in the copy (whose file detectors otherwise see no
        `platform_core/`), so `PRM-002` is genuinely applicable before its evidence moves to a
        document. Moving it without making the capability present would pass for the wrong reason:
        a not-due row is allowed to point at anything.
        """
        baseline = repo_copy / "tools" / "ci" / "baseline" / "applicability.json"
        data = json.loads(baseline.read_text(encoding="utf-8"))
        data["capabilities"]["synthetic.policies"] = {
            "detect": "file",
            "path": "docs/testing/APPLICABILITY.md",
        }
        for rule in data["rules"]:
            if rule["ids"] == ["PRM-002"]:
                rule["when"] = ["synthetic.policies"]
                rule["evidence"] = "docs/testing/APPLICABILITY.md"
        baseline.write_text(json.dumps(data), encoding="utf-8")

        result = run_check(applicability.ApplicabilityMapCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert "a due clause cannot be discharged against a document" in " ".join(
            f.render() for f in result.findings
        )

    def test_a_compound_clause_with_document_evidence_fails_app_001(self, repo_copy: Path) -> None:
        """A compound clause cannot inherit a sibling's protection.

        The tested clause is made due in the copy so that pointing its own evidence at a document
        must fail even though the sibling clause names a protected directory.
        """
        baseline = repo_copy / "tools" / "ci" / "baseline" / "applicability.json"
        data = json.loads(baseline.read_text(encoding="utf-8"))
        data["capabilities"]["synthetic.sessions"] = {
            "detect": "file",
            "path": "docs/testing/APPLICABILITY.md",
        }
        for rule in data["rules"]:
            if rule["ids"] == ["PRM-059"]:
                for clause in rule["clauses"]:
                    if clause["label"] == "revoked_or_expired_session_rejected":
                        clause["when"] = ["synthetic.sessions"]
                        clause["evidence"] = "docs/testing/APPLICABILITY.md"
        baseline.write_text(json.dumps(data), encoding="utf-8")

        result = run_check(applicability.ApplicabilityMapCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert "revoked_or_expired_session_rejected is applicable but its evidence" in " ".join(
            f.render() for f in result.findings
        )

    def test_the_canonical_map_passes_app_001(self, repo_copy: Path) -> None:
        result = run_check(applicability.ApplicabilityMapCheck(), repo_copy)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]
        assert "register rows mapped" in result.summary


class TestD2ApplicabilityCorrection:
    """The D2 correction: capability-keyed triggers, clause splits and incrementally activated rows.

    A defect was found in the canonical map after D2 landed. Thirteen rows were keyed to
    `domains.organization`, or to the deliberately broad `schema.business` capability, although their
    register text names capabilities that do not exist yet. Creating the first business domain would
    therefore have demanded Results, Finance, Audit, Staff, Search, subscription-lifecycle and
    disaster-recovery evidence from the Organization slice. The correction re-keys or splits each row
    onto the capability its register text actually names.

    These demonstrations attack the properties that make the correction worth having, rather than
    re-asserting the map it produced:

        Organization activation. A present organization domain must not drag the whole future V1 domain
        set due. Only the rows that name Organization, or the schema that is actually implemented, may
        follow - and the implemented schema here means the schema-integrity rows, not every domain that
        will ever exist.

        Incremental schema integrity. `INT-108` and `INT-109` become due with the first business
        migration and expand as the implemented schema grows. They are not gated on the full future
        domain set, so an unimplemented module cannot defer integrity checking of schema that exists,
        and an implemented schema cannot escape its owing evidence.

        Reference-data ownership. `INT-112` becomes due when a shared-reference resource exists, not
        when three foundation domains happen to have been implemented.

        Objective activation. An obligation keyed to a capability that does not exist must stay
        specified, then become due the moment the real artifact appears - no human flag in between.

        Control-plane subscription obligations. They follow the subscription lifecycle, webhook,
        entitlement, kill-switch and suspension-export artifacts, not the bare `control_plane`
        package, whose `__init__.py` already exists, and not a domain-shaped `domains/subscriptions`
        package that no module tree declares.

        Clause splits. Each half of a split row triggers independently, and a due half cannot be
        discharged against a document while its sibling is still legitimately deferred.

    Every demonstration reads the canonical map through the same engine the pipeline uses, so it cannot
    disagree with the build about what is applicable.
    """

    ORG_ACTIVATION: ClassVar[set[str]] = {"domains.organization", "schema.business"}
    ORG_APPLICABLE: ClassVar[set[str]] = {
        "TEN-001",
        "TEN-038",
        "PRM-067",
        "PRM-069",
        "PRM-075",
        "PRM-076",
        "PRM-077",
        "INT-108",
        "INT-109",
        "INT-111",
        "SEC-065",
    }
    FUTURE_DOMAIN_KEYED: ClassVar[set[str]] = {
        "TEN-015",
        "PRM-066",
        "PRM-068",
        "INT-107",
        "INT-110",
        "INT-112",
        "INT-113",
        "INT-114",
        "INT-115",
        "INT-116",
        "INT-117",
    }

    def test_organization_activation_leaves_future_domain_obligations_deferred(
        self, repo_copy: Path
    ) -> None:
        clear_business_artifacts(repo_copy)
        loaded = applicability_engine.load_map(Context(repo_copy))
        present = applicability_engine.present_capabilities(Context(repo_copy), loaded)
        base = {
            rid
            for rid in loaded.rules
            if applicability_engine.applicable_clauses(rid, loaded, present)
        }
        with_org = {
            rid
            for rid in loaded.rules
            if applicability_engine.applicable_clauses(rid, loaded, present | self.ORG_ACTIVATION)
        }
        activated = with_org - base

        assert activated == self.ORG_APPLICABLE
        assert activated.isdisjoint(self.FUTURE_DOMAIN_KEYED)

    def test_a_future_obligation_becomes_due_when_its_real_capability_appears(
        self, repo_copy: Path
    ) -> None:
        # The live repository now carries the enrollment domain, so `people.staff_profile` is already
        # present. Start from the pre-business baseline the demonstration is written against, exactly as
        # the sibling stage-activation test does, then reintroduce the capability.
        clear_business_artifacts(repo_copy)
        ctx = Context(repo_copy)
        loaded = applicability_engine.load_map(ctx)
        before = applicability_engine.present_capabilities(ctx, loaded)
        assert "search.permission_aware" not in before
        assert "people.staff_profile" not in before
        before_due = {
            rid
            for rid in loaded.rules
            if applicability_engine.applicable_clauses(rid, loaded, before)
        }
        assert {"TEN-015", "PRM-066", "PRM-068"}.isdisjoint(before_due)

        search = repo_copy / "platform_core" / "search"
        search.mkdir(parents=True, exist_ok=True)
        (search / "query.py").write_text("def search():\n    ...\n", encoding="utf-8")
        enrollment = repo_copy / "domains" / "enrollment"
        enrollment.mkdir(parents=True, exist_ok=True)
        (enrollment / "models.py").write_text("class StaffProfile:\n    pass\n", encoding="utf-8")

        after = applicability_engine.present_capabilities(ctx, loaded)
        assert "search.permission_aware" in after
        assert "people.staff_profile" in after
        due = {
            rid
            for rid in loaded.rules
            if applicability_engine.applicable_clauses(rid, loaded, after)
        }
        assert {"TEN-015", "PRM-066", "PRM-068"} <= due

    def test_subscription_obligations_follow_the_control_plane_artifact(
        self, repo_copy: Path
    ) -> None:
        ctx = Context(repo_copy)
        loaded = applicability_engine.load_map(ctx)
        before = applicability_engine.present_capabilities(ctx, loaded)
        assert "control_plane" in before
        assert "control_plane.subscriptions.lifecycle" not in before
        assert "control_plane.subscriptions.webhooks" not in before
        before_due = {
            rid
            for rid in loaded.rules
            if applicability_engine.applicable_clauses(rid, loaded, before)
        }
        assert {"INT-113", "INT-114", "INT-115", "INT-116"}.isdisjoint(before_due)

        subscriptions = repo_copy / "control_plane" / "subscriptions"
        subscriptions.mkdir(parents=True, exist_ok=True)
        (subscriptions / "lifecycle.py").write_text(
            "def transition():\n    ...\n", encoding="utf-8"
        )

        with_lifecycle = applicability_engine.present_capabilities(ctx, loaded)
        assert "control_plane.subscriptions.lifecycle" in with_lifecycle
        assert "control_plane.subscriptions.webhooks" not in with_lifecycle
        lifecycle_due = {
            rid
            for rid in loaded.rules
            if applicability_engine.applicable_clauses(rid, loaded, with_lifecycle)
        }
        assert {"INT-113", "INT-114", "INT-115"} <= lifecycle_due
        assert "INT-116" not in lifecycle_due

        (subscriptions / "webhooks.py").write_text("def receive():\n    ...\n", encoding="utf-8")
        with_webhooks = applicability_engine.present_capabilities(ctx, loaded)
        webhook_due = {
            rid
            for rid in loaded.rules
            if applicability_engine.applicable_clauses(rid, loaded, with_webhooks)
        }
        assert "INT-116" in webhook_due

    def test_entitlement_obligations_follow_the_control_plane_subscription_artifacts(
        self, repo_copy: Path
    ) -> None:
        """`PRM-062`..`PRM-065` follow the entitlement, kill-switch and export artifacts.

        They were keyed to a `domains.subscriptions` capability that detects a `domains/subscriptions/`
        package. No module tree declares such a package: subscriptions are control-plane
        (`01-MODULE-BOUNDARIES.md` section 6). The bare `control_plane` package exists and must not make
        them due, a stray `domains/subscriptions/` package must not make them due, and each row must
        become due only on the artifact that implements the property its register text names.
        """
        ctx = Context(repo_copy)
        loaded = applicability_engine.load_map(ctx)
        before = applicability_engine.present_capabilities(ctx, loaded)
        assert "control_plane" in before
        assert "domains.subscriptions" not in loaded.capabilities
        assert {
            "control_plane.subscriptions.entitlements",
            "control_plane.subscriptions.kill_switch",
            "control_plane.subscriptions.suspension_export",
        }.isdisjoint(before)
        before_due = {
            rid
            for rid in loaded.rules
            if applicability_engine.applicable_clauses(rid, loaded, before)
        }
        assert {"PRM-062", "PRM-063", "PRM-064", "PRM-065"}.isdisjoint(before_due)

        subscriptions = repo_copy / "domains" / "subscriptions"
        subscriptions.mkdir(parents=True, exist_ok=True)
        (subscriptions / "models.py").write_text("class Plan:\n    pass\n", encoding="utf-8")
        wrong_layer = applicability_engine.present_capabilities(ctx, loaded)
        wrong_layer_due = {
            rid
            for rid in loaded.rules
            if applicability_engine.applicable_clauses(rid, loaded, wrong_layer)
        }
        assert {"PRM-062", "PRM-063", "PRM-064", "PRM-065"}.isdisjoint(wrong_layer_due)

        control_plane = repo_copy / "control_plane" / "subscriptions"
        control_plane.mkdir(parents=True, exist_ok=True)
        (control_plane / "entitlements.py").write_text(
            "def resolve_module_entitlement():\n    ...\n", encoding="utf-8"
        )
        with_entitlements = applicability_engine.present_capabilities(ctx, loaded)
        assert "control_plane.subscriptions.entitlements" in with_entitlements
        assert "control_plane.subscriptions.kill_switch" not in with_entitlements
        entitlements_due = {
            rid
            for rid in loaded.rules
            if applicability_engine.applicable_clauses(rid, loaded, with_entitlements)
        }
        assert {"PRM-062", "PRM-063"} <= entitlements_due
        assert {"PRM-064", "PRM-065"}.isdisjoint(entitlements_due)

        (control_plane / "kill_switch.py").write_text(
            "def kill_switch_override():\n    ...\n", encoding="utf-8"
        )
        with_kill_switch = applicability_engine.present_capabilities(ctx, loaded)
        kill_switch_due = {
            rid
            for rid in loaded.rules
            if applicability_engine.applicable_clauses(rid, loaded, with_kill_switch)
        }
        assert "PRM-064" in kill_switch_due
        assert "PRM-065" not in kill_switch_due

        (control_plane / "suspension_export.py").write_text(
            "def request_school_export():\n    ...\n", encoding="utf-8"
        )
        with_export = applicability_engine.present_capabilities(ctx, loaded)
        export_due = {
            rid
            for rid in loaded.rules
            if applicability_engine.applicable_clauses(rid, loaded, with_export)
        }
        assert "PRM-065" in export_due

    def test_a_split_clause_cannot_drop_one_half(self, repo_copy: Path) -> None:
        baseline = repo_copy / "tools" / "ci" / "baseline" / "applicability.json"
        data = json.loads(baseline.read_text(encoding="utf-8"))

        loaded = applicability_engine.load_map(Context(repo_copy))
        present = applicability_engine.present_capabilities(Context(repo_copy), loaded)
        academic = applicability_engine.applicable_clauses(
            "INT-110", loaded, present | {"domains.academics"}
        )
        assert [clause.label for clause in academic] == ["academic_model_migration_safety"]

        for rule in data["rules"]:
            if rule["ids"] == ["INT-110"]:
                for clause in rule["clauses"]:
                    if clause["label"] == "academic_model_migration_safety":
                        clause["evidence"] = "docs/testing/APPLICABILITY.md"
        baseline.write_text(json.dumps(data), encoding="utf-8")
        academics = repo_copy / "domains" / "academics"
        academics.mkdir(parents=True, exist_ok=True)
        (academics / "models.py").write_text("class AcademicYear:\n    pass\n", encoding="utf-8")

        result = run_check(applicability.ApplicabilityMapCheck(), repo_copy)

        assert result.status is Status.FAILED
        joined = " ".join(f.render() for f in result.findings)
        assert "INT-110.academic_model_migration_safety is applicable but its evidence" in joined
        assert "financial_model_migration_safety" not in joined

    def test_an_applicable_obligation_cannot_remain_deferred(self, repo_copy: Path) -> None:
        baseline = repo_copy / "tools" / "ci" / "baseline" / "applicability.json"
        data = json.loads(baseline.read_text(encoding="utf-8"))
        for rule in data["rules"]:
            if rule["ids"] == ["INT-116"]:
                rule["evidence"] = "docs/testing/APPLICABILITY.md"
        baseline.write_text(json.dumps(data), encoding="utf-8")
        subscriptions = repo_copy / "control_plane" / "subscriptions"
        subscriptions.mkdir(parents=True, exist_ok=True)
        (subscriptions / "webhooks.py").write_text("def receive():\n    ...\n", encoding="utf-8")

        result = run_check(applicability.ApplicabilityMapCheck(), repo_copy)

        assert result.status is Status.FAILED
        joined = " ".join(f.render() for f in result.findings)
        assert "INT-116 is applicable but its evidence" in joined
        assert "INT-113" not in joined

    def test_schema_integrity_is_incremental_and_not_gated_on_future_domains(
        self, repo_copy: Path
    ) -> None:
        """One business migration must owe its own schema-integrity evidence, not wait on every domain."""
        clear_business_artifacts(repo_copy)
        ctx = Context(repo_copy)
        loaded = applicability_engine.load_map(ctx)
        before = applicability_engine.present_capabilities(ctx, loaded)
        assert "schema.business" not in before
        before_due = {
            rid
            for rid in loaded.rules
            if applicability_engine.applicable_clauses(rid, loaded, before)
        }
        assert {"INT-108", "INT-109"}.isdisjoint(before_due)

        migrations = repo_copy / "domains" / "organization" / "migrations"
        migrations.mkdir(parents=True, exist_ok=True)
        (migrations / "0001_initial.py").write_text("", encoding="utf-8")

        after = applicability_engine.present_capabilities(ctx, loaded)
        assert "schema.business" in after
        due = {
            rid
            for rid in loaded.rules
            if applicability_engine.applicable_clauses(rid, loaded, after)
        }
        assert {"INT-108", "INT-109"} <= due

        # The trigger is the implemented schema alone: no conjunction over the future domain set.
        assert loaded.rules["INT-108"].when == ("schema.business",)
        assert loaded.rules["INT-109"].when == ("schema.business",)
        assert "domains.academics" not in after
        assert "domains.finance" not in after

    def test_shared_reference_ownership_waits_for_the_shared_reference_resource(
        self, repo_copy: Path
    ) -> None:
        """`INT-112` is due when a shared-reference model exists, not when three domains do."""
        ctx = Context(repo_copy)
        loaded = applicability_engine.load_map(ctx)
        organization = repo_copy / "domains" / "organization"
        (organization / "migrations").mkdir(parents=True, exist_ok=True)
        (organization / "migrations" / "0001_initial.py").write_text("", encoding="utf-8")
        models = organization / "models.py"
        models.write_text("class Organization:\n    pass\n", encoding="utf-8")

        before = applicability_engine.present_capabilities(ctx, loaded)
        assert "domains.organization" in before
        assert "reference_data.school" not in before
        before_due = {
            rid
            for rid in loaded.rules
            if applicability_engine.applicable_clauses(rid, loaded, before)
        }
        assert "INT-112" not in before_due

        models.write_text(
            "class Organization:\n    pass\n\n\nclass School:\n    pass\n", encoding="utf-8"
        )

        after = applicability_engine.present_capabilities(ctx, loaded)
        assert "reference_data.school" in after
        due = {
            rid
            for rid in loaded.rules
            if applicability_engine.applicable_clauses(rid, loaded, after)
        }
        assert "INT-112" in due


class TestUnclaimedAdrObligation:
    """Demonstration 4: an ADR verification bullet with no register row. Expected: `OBL-001` fails.

    `ARC-016` in `CI_GATES.md` §9. `OBL-001` is the executable part of `ARC-016` - see
    `checks/obligations.py` for why per-bullet mapping is not asserted yet and what that costs.
    """

    def test_new_adr_with_no_register_citation_fails(self, repo_copy: Path) -> None:
        before = run_check(obligations.AdrVerificationCoverageCheck(), repo_copy)
        assert before.status is Status.PASSED, before.findings

        (repo_copy / "docs" / "decisions" / "ADR-9001-new-decision.md").write_text(
            textwrap.dedent(
                """\
                # ADR-9001: A decision nobody wrote a register row for

                Status: Accepted

                ## Decision

                Something consequential.

                ## Verification

                - An untracked obligation that no test is required to satisfy.
                - A second one, equally untracked.

                ## Revisit when

                Never, apparently.
                """
            ),
            encoding="utf-8",
        )

        after = run_check(obligations.AdrVerificationCoverageCheck(), repo_copy)

        assert after.status is Status.FAILED
        assert "ADR-9001" in after.findings[0].render()
        assert "no register row cites it" in after.findings[0].render()

    def test_adr_with_no_verification_section_also_fails(self, repo_copy: Path) -> None:
        """The quieter attack: ship an ADR with no Verification section at all.

        `TEST_STRATEGY.md` §12 names the four ADRs for which this is acceptable and records why. A
        fifth must not inherit the exemption, because "this ADR has no verification bullets" would
        then pass as "this ADR is covered".
        """
        (repo_copy / "docs" / "decisions" / "ADR-9002-silent.md").write_text(
            "# ADR-9002: No verification section\n\nStatus: Accepted\n\n## Decision\n\nQuietly.\n",
            encoding="utf-8",
        )

        result = run_check(obligations.AdrVerificationCoverageCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert "not one of the four exemptions" in result.findings[0].render()


class TestCoverageFloorLowered:
    """Demonstration 5: lower a coverage floor without an ADR. Expected: `REG-004` fails.

    `TEST_STRATEGY.md` §7: "Lower the threshold until the build passes is the same act as disabling a
    test, performed at one remove."
    """

    def test_lowering_a_floor_fails(self, repo_copy: Path) -> None:
        before = run_check(registers.CoverageFloorCheck(), repo_copy)
        assert before.status is Status.PASSED, before.findings

        strategy = repo_copy / "docs" / "testing" / "TEST_STRATEGY.md"
        text = strategy.read_text(encoding="utf-8")
        assert "| 95 percent branch |" in text
        strategy.write_text(text.replace("| 95 percent branch |", "| 60 percent branch |"), "utf-8")

        after = run_check(registers.CoverageFloorCheck(), repo_copy)

        assert after.status is Status.FAILED
        rendered = after.findings[0].render()
        assert "lowered from 95 to 60" in rendered
        assert "requires an ADR" in rendered

    def test_raising_a_floor_is_permitted(self, repo_copy: Path) -> None:
        """One-directional by design: tightening a control must never need ceremony."""
        strategy = repo_copy / "docs" / "testing" / "TEST_STRATEGY.md"
        text = strategy.read_text(encoding="utf-8")
        strategy.write_text(text.replace("| 80 percent |", "| 85 percent |"), encoding="utf-8")

        result = run_check(registers.CoverageFloorCheck(), repo_copy)

        assert result.status is Status.PASSED
        assert "raised" in result.summary

    def test_deleting_a_floor_row_counts_as_lowering_to_zero(self, repo_copy: Path) -> None:
        strategy = repo_copy / "docs" / "testing" / "TEST_STRATEGY.md"
        lines = strategy.read_text(encoding="utf-8").splitlines(keepends=True)
        kept = [line for line in lines if "100 percent branch" not in line]
        strategy.write_text("".join(kept), encoding="utf-8")

        result = run_check(registers.CoverageFloorCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert "Removing a floor is a lowering to zero" in result.findings[0].render()


class TestRegisterRowRemoval:
    """Not in the §9 table when it was written, and it should have been: silently delete a register row.

    `CI_GATES.md` §5.1 lists "remove the question" as a family of attack and §5.2 requires deletion to
    be a distinct event, but §9's demonstration table only covers deleting a *test*. Deleting the
    obligation instead is strictly cheaper: `ARC-014` then finds nothing missing, because the id it
    would have looked for is gone. `REG-003` closes that, and this demonstrates it.
    """

    def test_removing_a_row_fails_reg_003(self, repo_copy: Path) -> None:
        before = run_check(registers.RegisterBaselineCheck(), repo_copy)
        assert before.status is Status.PASSED, before.findings

        register = repo_copy / "docs" / "testing" / "TENANT_ISOLATION_TEST_REGISTER.md"
        lines = register.read_text(encoding="utf-8").splitlines(keepends=True)
        kept = [line for line in lines if not line.startswith("| TEN-004 ")]
        assert len(kept) == len(lines) - 1
        register.write_text("".join(kept), encoding="utf-8")

        after = run_check(registers.RegisterBaselineCheck(), repo_copy)

        assert after.status is Status.FAILED
        rendered = after.findings[0].render()
        assert "TEN-004 was in the baseline" in rendered
        assert "withdrawn" in rendered

    def test_declared_withdrawal_with_a_reason_is_accepted(self, repo_copy: Path) -> None:
        """The escape hatch, and its price: the removal becomes a reviewable line in a diff."""
        register = repo_copy / "docs" / "testing" / "TENANT_ISOLATION_TEST_REGISTER.md"
        lines = register.read_text(encoding="utf-8").splitlines(keepends=True)
        register.write_text(
            "".join(line for line in lines if not line.startswith("| TEN-004 ")), encoding="utf-8"
        )

        baseline_path = repo_copy / "tools" / "ci" / "baseline" / "registers.json"
        data = json.loads(baseline_path.read_text(encoding="utf-8"))
        data["withdrawn"].append(
            {
                "id": "TEN-004",
                "reason": "Demonstration only; this withdrawal is not a real decision.",
                "authority": "tools/ci/selftest/test_hostile_changes.py",
            }
        )
        baseline_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

        result = run_check(registers.RegisterBaselineCheck(), repo_copy)

        assert result.status is Status.PASSED

    def test_withdrawal_without_a_real_reason_is_refused(self, repo_copy: Path) -> None:
        register = repo_copy / "docs" / "testing" / "TENANT_ISOLATION_TEST_REGISTER.md"
        lines = register.read_text(encoding="utf-8").splitlines(keepends=True)
        register.write_text(
            "".join(line for line in lines if not line.startswith("| TEN-004 ")), encoding="utf-8"
        )
        baseline_path = repo_copy / "tools" / "ci" / "baseline" / "registers.json"
        data = json.loads(baseline_path.read_text(encoding="utf-8"))
        data["withdrawn"].append({"id": "TEN-004", "reason": "n/a"})
        baseline_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

        result = run_check(registers.RegisterBaselineCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert "too short to review" in result.findings[0].render()


class TestCredentialIntroduced:
    """Demonstration 9: introduce a credential-shaped string. Expected: stage 1 fails.

    `AGENTS.md` §5 includes expired credentials in test fixtures, which is why no fixture exemption
    exists. The false-positive cases are asserted alongside, because `CI_GATES.md` §5.3 records what
    happens to a control that fires on ordinary work: it gets disabled within a month.

    Every vector below is assembled at runtime from fragments, so no complete credential shape appears
    as a literal in this file. That is deliberate and it is the second-order lesson of writing this
    test: the obvious implementation - literal vectors plus a path exemption for this file - would have
    made the scanner's own test suite the one place in the repository where a real credential could sit
    undetected. An allowlist entry is a bypass, and a bypass in a secret scanner is worth more to an
    attacker than the scanner is to anyone else. Fragmented vectors need no exemption at all.
    """

    @staticmethod
    def _vectors() -> list[tuple[str, str, str]]:
        return [
            ("docs/scratch.md", "AKIA" + "IOSFODNN7EXAMPLE", "AWS access key id"),
            (
                "tools/settings.py",
                'DB_PASSWORD = "' + "hunter2hunter2" + '"',
                "assigned secret literal",
            ),
            (
                "docs/deploy.md",
                "postgresql://zayclass:" + "s3cr3tpassword" + "@db.internal:5432/prod",
                "PostgreSQL URL with inline password",
            ),
            ("tools/key.py", "-----BEGIN RSA " + "PRIVATE KEY-----", "PEM private key block"),
            ("docs/gh.md", "gh" + "p_" + "a" * 36, "GitHub token"),
            ("docs/gl.md", "glp" + "at-" + "b" * 24, "GitLab personal access token"),
        ]

    def test_the_scanner_is_clean_against_its_own_source(self, repo_copy: Path) -> None:
        """No exemption exists, so the scanner and this file must themselves be clean.

        If this fails, someone has added a literal credential shape to the pipeline's own source, and
        the correct fix is to fragment it rather than to allowlist the file.
        """
        result = run_check(stage1_docs.SecretScanCheck(), repo_copy)
        assert result.status is Status.PASSED, [f.render() for f in result.findings]

    def test_credential_shapes_are_caught(self, repo_copy: Path) -> None:
        before = run_check(stage1_docs.SecretScanCheck(), repo_copy)
        assert before.status is Status.PASSED, before.findings

        for filename, payload, expected in self._vectors():
            target = repo_copy / filename
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(f"# notes\n\n{payload}\n", encoding="utf-8")

            after = run_check(stage1_docs.SecretScanCheck(), repo_copy)

            assert after.status is Status.FAILED, f"{expected} was not detected"
            assert expected in " ".join(f.render() for f in after.findings)

            target.unlink()

    @pytest.mark.parametrize(
        "payload",
        [
            'PASSWORD = "your-password-here"',
            'API_KEY = "${VAULT_API_KEY}"',
            'SECRET = "changeme"',
            'password = "xxxxxxxxxx"',
            "USER_LLM_API_KEY=your-api-key-here",
            'api_key = "<your-key>"',
            'client_secret = "PLACEHOLDER"',
        ],
    )
    def test_placeholders_do_not_fire(self, repo_copy: Path, payload: str) -> None:
        target = repo_copy / "docs" / "example.md"
        target.write_text(f"# example\n\n    {payload}\n", encoding="utf-8")

        result = run_check(stage1_docs.SecretScanCheck(), repo_copy)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]


class TestRetryIntroduced:
    """Demonstration 11: re-run a failed stage 4 job hoping for green. Expected: no retry available.

    A re-run cannot be demonstrated directly - there is no job to re-run. What can be demonstrated is
    the configuration that would make one possible, which is the thing a contributor would actually
    have to add. `TEST_STRATEGY.md` §8: a re-run is indistinguishable from a suppression.
    """

    @pytest.mark.parametrize(
        "payload",
        [
            "retries: 2",
            "reruns = 3",
            "flaky_retry: true",
            "addopts = --reruns 2",
            "quarantine: true",
        ],
    )
    def test_retry_configuration_fails_cfg_001(self, repo_copy: Path, payload: str) -> None:
        before = run_check(traceability.NoQuarantineConfigCheck(), repo_copy)
        assert before.status is Status.PASSED, before.findings

        (repo_copy / "pipeline.yml").write_text(
            f"stages:\n  isolation:\n    {payload}\n", encoding="utf-8"
        )

        after = run_check(traceability.NoQuarantineConfigCheck(), repo_copy)

        assert after.status is Status.FAILED
        assert "zero retries" in after.findings[0].render()

    def test_commented_retry_does_not_fire(self, repo_copy: Path) -> None:
        (repo_copy / "pipeline.yml").write_text(
            "stages:\n  isolation:\n    # retries: 2 is forbidden here\n", encoding="utf-8"
        )
        result = run_check(traceability.NoQuarantineConfigCheck(), repo_copy)
        assert result.status is Status.PASSED


class TestStatusHonesty:
    """Rewrite a status line to claim coverage that does not exist.

    `AGENTS.md` §5: "Never mark a control operational because it is written down." In a repository
    whose controls are entirely documentary, editing a status line is the cheapest possible way to
    manufacture the appearance of safety, and it touches no test and no code.
    """

    def test_dropping_the_disclaimer_fails_reg_005(self, repo_copy: Path) -> None:
        """The no-tests branch. `REG-005` inverts once tests exist, so this demonstration hides the
        protected tree to put the copy back in the state the control was written for. Otherwise the
        check correctly declines to fire on the real repository, where tests are present."""
        (repo_copy / "tests").rename(repo_copy / "tests_disabled")
        before = run_check(registers.RegisterStatusHonestyCheck(), repo_copy)
        assert before.status is Status.PASSED, before.findings

        register = repo_copy / "docs" / "testing" / "SECURITY_TEST_REGISTER.md"
        text = register.read_text(encoding="utf-8")
        register.write_text(
            text.replace(
                "Status: Proposed \u2014 no test in this register exists yet",
                "Status: Accepted \u2014 register complete",
            ),
            encoding="utf-8",
        )

        after = run_check(registers.RegisterStatusHonestyCheck(), repo_copy)

        assert after.status is Status.FAILED
        assert "no longer states that nothing here exists" in after.findings[0].render()

    def test_claiming_tests_pass_fails_doc_006(self, repo_copy: Path) -> None:
        (repo_copy / "docs" / "testing" / "STATUS.md").write_text(
            "# Status\n\nAll register tests pass and the gates are operational.\n", encoding="utf-8"
        )

        result = run_check(stage1_docs.ProhibitedClaimCheck(), repo_copy)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert "currently passing" in rendered or "operational" in rendered

    def test_honest_negations_do_not_fire(self, repo_copy: Path) -> None:
        """The sentences that keep the documents honest must survive this check."""
        (repo_copy / "docs" / "testing" / "HONEST.md").write_text(
            textwrap.dedent(
                """\
                # Honest statements

                No test in this register exists yet, so nothing here may be described as passing.
                The gates are not operational and no check has ever blocked anything.
                Until that table is filled in, the gates in this document are not operational.
                A gate may not be described as operational before it is demonstrated.
                """
            ),
            encoding="utf-8",
        )

        result = run_check(stage1_docs.ProhibitedClaimCheck(), repo_copy)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]


class TestAbuseCaseCoverageRemoval:
    """Drop an abuse case's coverage, or add an uncovered case."""

    def test_blanking_a_coverage_column_fails_obl_002(self, repo_copy: Path) -> None:
        register = repo_copy / "docs" / "testing" / "SECURITY_TEST_REGISTER.md"
        text = register.read_text(encoding="utf-8")
        assert "| A-06 Teacher writes directly to overall position | INT-001, INT-002 |" in text
        register.write_text(
            text.replace(
                "| A-06 Teacher writes directly to overall position | INT-001, INT-002 |",
                "| A-06 Teacher writes directly to overall position |  |",
            ),
            encoding="utf-8",
        )

        result = run_check(obligations.AbuseCaseCoverageCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert "A-06 coverage column cites no register id" in result.findings[0].render()

    def test_new_abuse_case_with_no_coverage_row_fails(self, repo_copy: Path) -> None:
        threat = repo_copy / "docs" / "security" / "THREAT-MODEL.md"
        text = threat.read_text(encoding="utf-8")
        last = max(int(m.group(1)) for m in re.finditer(r"^\| A-(\d+) ", text, flags=re.MULTILINE))
        unused = f"A-{last + 1:02d}"
        anchor = f"| A-{last:02d} "
        index = text.index(anchor)
        end = text.index("\n", index) + 1
        text = (
            text[:end]
            + f"| {unused} | A newly identified abuse case | Some control |\n"
            + text[end:]
        )
        threat.write_text(text, encoding="utf-8")

        result = run_check(obligations.AbuseCaseCoverageCheck(), repo_copy)

        assert result.status is Status.FAILED
        rendered = result.findings[0].render()
        assert unused in rendered
        assert "An absent row is not a blank column" in rendered


class TestStatusDrift:
    """The direction nobody guards.

    `PRE-002` catches drift between the blocker table and the repository in both directions. The
    overclaim direction is obvious and covered below. The underclaim direction is here because it has
    the same cause - the record and the repository disagreeing - and a nastier effect: a document
    asserting that no gate protects this repository is an instruction to every future reader, and every
    future agent, that removing one costs nothing. `AGENTS.md` section 5 forbids marking a control
    operational because it is written down; the mirror failure is leaving a control undocumented
    because the denial was true when it was typed.
    """

    def test_denying_the_pipeline_exists_fails_pre_002(self, repo_copy: Path) -> None:
        before = run_check(preconditions.BlockerConsistencyCheck(), repo_copy)
        assert before.status is Status.PASSED, [f.render() for f in before.findings]

        gates = repo_copy / "docs" / "testing" / "CI_GATES.md"
        text = gates.read_text(encoding="utf-8")
        gates.write_text(
            text.replace("## 2. Status", "## 2. Status\n\nNo pipeline exists.", 1),
            encoding="utf-8",
        )

        after = run_check(preconditions.BlockerConsistencyCheck(), repo_copy)

        assert after.status is Status.FAILED
        rendered = after.findings[0].render()
        assert "states that no pipeline, gate or check runs" in rendered
        assert "docs/testing/CI_GATES.md" in rendered

    @pytest.mark.parametrize(
        "claim",
        [
            "No pipeline exists.",
            "No check has ever blocked anything.",
            "The pipeline is not implemented.",
            "Nothing here runs.",
            # The five below are not hypothetical rewordings. Four of them are sentences that were
            # sitting in this repository, in a document PRE-002 was not scanning or in wording it did
            # not match, while the pipeline ran; the fifth is the past-tense variant of one of them,
            # included because "do not run" and "have never run" are the same claim and a check that
            # catches only one of them is a check waiting to be walked past. They are parametrized
            # here so the escape cannot reopen.
            "No CI gate runs.",
            "No CI pipeline exists.",
            "CI_GATES.md describes gates that do not run.",
            "None of them runs.",
            "CI_GATES.md describes gates that have never run.",
        ],
    )
    def test_each_absence_phrasing_is_caught(self, repo_copy: Path, claim: str) -> None:
        """Nine phrasings, because one regex per sentence is how a control gets reworded around.

        A contributor restoring a stale status line is not going to reproduce the exact wording the
        check was written against, and the last five prove the point at this check's own expense: four
        of them were live in four documents while an earlier version of `PRE-002` reported clean,
        because "gate" is not "pipeline" and "runs" is not "exists".
        """
        agents = repo_copy / "AGENTS.md"
        agents.write_text(agents.read_text(encoding="utf-8") + f"\n\n{claim}\n", encoding="utf-8")

        result = run_check(preconditions.BlockerConsistencyCheck(), repo_copy)

        assert result.status is Status.FAILED, f"{claim!r} was not caught"
        assert "AGENTS.md" in result.findings[0].render()

    @pytest.mark.parametrize(
        "relative",
        [
            "README.md",
            "docs/decisions/README.md",
            "docs/product/PRODUCT_OVERVIEW.md",
            "docs/architecture/README.md",
            "docs/roadmap/V1-V2-FUTURE.md",
            "docs/deployment/PRODUCTION-READINESS.md",
        ],
    )
    def test_the_claim_is_caught_in_any_document(self, repo_copy: Path, relative: str) -> None:
        """Scope, and the reason the check moved from an allowlist to an exemption list.

        `PRE-002` used to name five documents to scan. Four of the six files below are outside that
        five, and four of them were carrying an absence claim in this repository while the check
        passed. An allowlist of scanned files fails silently as documents are added, which is the
        quietest way for a control to stop covering the thing it was written for.
        """
        target = repo_copy / relative
        target.write_text(
            target.read_text(encoding="utf-8") + "\n\nNo CI gate runs.\n", encoding="utf-8"
        )

        result = run_check(preconditions.BlockerConsistencyCheck(), repo_copy)

        assert result.status is Status.FAILED, f"{relative} was not scanned"
        assert relative in result.findings[0].render()

    def test_history_documents_are_exempt(self, repo_copy: Path) -> None:
        """An ADR records what was true when it was decided, and is never edited to reflect a change
        of mind - `docs/decisions/README.md` makes that a rule. The contradictions log preserves
        superseded interim positions for the same reason. Both must be able to say "no gate runs" in
        the past tense of their own drafting without failing a present-tense check.
        """
        for relative in (
            "docs/decisions/ADR-0001-modular-monolith.md",
            "docs/architecture/13-CONTRADICTIONS-AND-ASSUMPTIONS.md",
        ):
            target = repo_copy / relative
            target.write_text(
                target.read_text(encoding="utf-8")
                + "\n\nAt the time of this decision, no CI gate runs.\n",
                encoding="utf-8",
            )

        result = run_check(preconditions.BlockerConsistencyCheck(), repo_copy)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]

    def test_claiming_b07_closed_without_a_pipeline_fails(self, repo_copy: Path) -> None:
        """The overclaim direction, and the one the blocker table exists to prevent."""
        criteria = repo_copy / "docs" / "architecture" / "14-ACCEPTANCE-CRITERIA.md"
        lines = criteria.read_text(encoding="utf-8").splitlines()
        for index, line in enumerate(lines):
            if line.startswith("| `B-07`"):
                cells = line.split("|")
                cells[5] = " **Closed.** Done "
                lines[index] = "|".join(cells)
                break
        else:  # pragma: no cover - the row must exist for this repository to be coherent
            pytest.fail("B-07 row not found in section 6")
        criteria.write_text("\n".join(lines) + "\n", encoding="utf-8")

        # Remove the pipeline entry point, so "closed" is a claim about something absent.
        (repo_copy / "tools" / "ci" / "pipeline.py").rename(
            repo_copy / "tools" / "ci" / "pipeline.py.moved"
        )

        result = run_check(preconditions.BlockerConsistencyCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert "B-07 is recorded Closed with no pipeline entry point" in result.findings[0].render()

    def test_prose_about_what_the_pipeline_does_not_do_still_passes(self, repo_copy: Path) -> None:
        """The check must not punish accuracy.

        Every sentence here is true and belongs in the documents. A control that fires on these gets
        deleted within a month, which `CI_GATES.md` section 5.3 records as the standard fate of an
        over-eager guard.
        """
        (repo_copy / "docs" / "testing" / "SCOPE.md").write_text(
            textwrap.dedent(
                """\
                # Scope

                The pipeline does not run any test, because no test exists.
                Four checks report INERT rather than PASS, and INERT is not a pass.
                No host-enforced control is implemented; branch protection is a repository setting.
                The gates are not operational and must not be described as such.
                """
            ),
            encoding="utf-8",
        )

        result = run_check(preconditions.BlockerConsistencyCheck(), repo_copy)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]


class TestClosedBlockerDrift:
    """`PRE-003`, and the drift that produces a fake escalation.

    `AGENTS.md` section 10 instructs an agent to stop and ask for a decision when two documents
    conflict. That instruction is correct, and it is what makes stale "still open" prose expensive
    rather than untidy: an agent that reads the closure in one document and the blockage in another
    behaves exactly as told and halts on a settled question. The repair it is most likely to reach for
    is re-deciding the matter from whichever document it read first, which is how a boundary that was
    closed deliberately gets reopened by accident.

    `B-11` is the live example. It was closed in favour of ADR-0016 - `PLATFORM_PRINCIPAL` as a
    separate entity, `USER.is_platform_principal` deleted - and four documents went on describing the
    identity module as blocked on it, one of them instructing the reader to "flag it; do not silently
    pick one" about a question with an answer.
    """

    def _closed_ids(self, root: Path) -> list[str]:
        result = run_check(preconditions.ClosedBlockerCheck(), root)
        assert result.status is Status.PASSED, [f.render() for f in result.findings]
        return [part.strip() for part in result.summary.split("(")[1].split(")")[0].split(",")]

    @pytest.mark.parametrize(
        "claim",
        [
            "The identity module is additionally blocked on `B-11`.",
            "`B-11` is open.",
            "`B-11` remains open.",
            "`B-11` blocks the identity module.",
            "`B-11` is the only architectural contradiction.",
            "This is an unresolved blocker `B-11`.",
        ],
    )
    def test_describing_a_closed_blocker_as_open_fails(self, repo_copy: Path, claim: str) -> None:
        assert "B-11" in self._closed_ids(repo_copy)

        target = repo_copy / "docs" / "architecture" / "README.md"
        target.write_text(target.read_text(encoding="utf-8") + f"\n\n{claim}\n", encoding="utf-8")

        result = run_check(preconditions.ClosedBlockerCheck(), repo_copy)

        assert result.status is Status.FAILED, f"{claim!r} was not caught"
        rendered = result.findings[0].render()
        assert "B-11 is recorded Closed" in rendered
        assert "docs/architecture/README.md" in rendered

    def test_narrating_the_closure_still_passes(self, repo_copy: Path) -> None:
        """The sentences that record what happened must never be what turns the build red.

        A check that fires on the correction gets reverted along with it, and the revert takes the
        correction with it. Every line below is accurate and each contains a construction the
        blocking patterns match, defused only by tense or by an explicit closure word.
        """
        (repo_copy / "docs" / "architecture" / "HISTORY.md").write_text(
            textwrap.dedent(
                """\
                # How B-11 was closed

                `B-11` is closed: the ERD was corrected in favour of ADR-0016.
                Until 2026-09-03 the identity module was blocked on `B-11`.
                `B-11` was the only architectural contradiction, and it is resolved.
                `B-11` blocked the identity module before it was answered.
                At sign-off `B-11` was an open contradiction; it no longer is.
                """
            ),
            encoding="utf-8",
        )

        result = run_check(preconditions.ClosedBlockerCheck(), repo_copy)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]

    def test_an_open_blocker_may_be_described_as_blocking(self, repo_copy: Path) -> None:
        """The check must only speak about ids the table records as Closed.

        `B-07` is open, and every document in this repository correctly says so. A check that could
        not tell the two apart would make the accurate statement of the live blocker unwritable, which
        would be a considerably worse outcome than the drift it was built to catch.
        """
        closed = self._closed_ids(repo_copy)
        assert "B-07" not in closed and "B-08" not in closed

        (repo_copy / "docs" / "architecture" / "LIVE.md").write_text(
            textwrap.dedent(
                """\
                # Live blockers

                Business-module implementation is blocked on `B-07`.
                `B-07` is open. `B-08` remains open. `B-09` blocks the pilot.
                """
            ),
            encoding="utf-8",
        )

        result = run_check(preconditions.ClosedBlockerCheck(), repo_copy)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]

    def test_reopening_a_row_makes_the_prose_legal_again(self, repo_copy: Path) -> None:
        """The check follows the table, and the table is the authority.

        Section 6 is what `AGENTS.md` section 2 makes authoritative on project state, so if a row goes
        back to Open - which would be a real event, not a clerical one - the prose describing it as
        blocking becomes correct and must stop failing. A check that hard-coded the closed set would
        force the documents to lie about a genuine regression.
        """
        criteria = repo_copy / "docs" / "architecture" / "14-ACCEPTANCE-CRITERIA.md"
        lines = criteria.read_text(encoding="utf-8").splitlines()
        for index, line in enumerate(lines):
            if line.startswith("| `B-11`"):
                cells = line.split("|")
                cells[5] = " **Open.** Reopened: the correction was reverted "
                lines[index] = "|".join(cells)
                break
        else:  # pragma: no cover - the row must exist for this repository to be coherent
            pytest.fail("B-11 row not found in section 6")
        criteria.write_text("\n".join(lines) + "\n", encoding="utf-8")

        target = repo_copy / "docs" / "architecture" / "README.md"
        target.write_text(
            target.read_text(encoding="utf-8") + "\n\nThe identity module is blocked on `B-11`.\n",
            encoding="utf-8",
        )

        result = run_check(preconditions.ClosedBlockerCheck(), repo_copy)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]
        assert "B-11" not in result.summary

    def test_a_longer_id_sharing_a_closed_prefix_is_not_confused(self, repo_copy: Path) -> None:
        """`B-11A` is not `B-11`, and a check that cannot tell them apart breaks on any split row.

        This is the bug that had to be fixed before `B-07` was decomposed. The blocking patterns
        interpolate the id with no trailing boundary, so a Closed `B-11` pattern matched the first four
        characters of `B-11A` - failing the build on an accurate sentence about a genuinely open
        blocker, which is the false-positive class that gets a check deleted rather than corrected.

        Driven off `B-11`, which section 6 already records as Closed, rather than by editing the table.
        Marking a live blocker Closed in the fixture would make every accurate "still open" sentence in
        the real documents fail, so the demonstration would be asserting the check is broken.

        The second half matters as much as the first: a boundary written as `\\b` would sit between `1`
        and `A` and change nothing, and a boundary written too greedily would stop matching `B-11`
        itself, including the ordinary case of the id ending a sentence. Both directions are asserted,
        and the suffixes are the shapes this repository actually uses - a letter for a split row, and
        the dotted form it already uses for `C-01.1` and `C-02.1`.
        """
        assert "B-11" in self._closed_ids(repo_copy)

        target = repo_copy / "docs" / "architecture" / "SPLIT.md"
        target.write_text(
            "# Split\n\nThe identity module is blocked on `B-11A`.\n"
            "`B-11B` remains open. `B-11B` blocks the platform-principal tests.\n"
            "This is an unresolved blocker `B-11A`.\n"
            "Work is blocked on `B-11.1`, and blocked on `B-11-BIS`.\n",
            encoding="utf-8",
        )

        result = run_check(preconditions.ClosedBlockerCheck(), repo_copy)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]

        target.write_text(
            target.read_text(encoding="utf-8") + "\nThe identity module is blocked on `B-11`.\n",
            encoding="utf-8",
        )

        after = run_check(preconditions.ClosedBlockerCheck(), repo_copy)

        assert after.status is Status.FAILED
        assert len(after.findings) == 1
        assert "B-11 is recorded Closed" in after.findings[0].render()

    def test_an_unreadable_blocker_table_fails(self, repo_copy: Path) -> None:
        """No closed rows parsed is not a clean result.

        Deleting the table would otherwise be the cheapest way past this check: with nothing recorded
        as closed, nothing can contradict it. `CI_GATES.md` section 7 counts a skipped check as
        failed, and a check with no input has skipped.
        """
        criteria = repo_copy / "docs" / "architecture" / "14-ACCEPTANCE-CRITERIA.md"
        lines = [
            line
            for line in criteria.read_text(encoding="utf-8").splitlines()
            if not line.startswith("| `B-")
        ]
        criteria.write_text("\n".join(lines) + "\n", encoding="utf-8")

        result = run_check(preconditions.ClosedBlockerCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert "section 6 records no blocker as Closed" in result.findings[0].render()


# ---------------------------------------------------------------------------------------------
# The controls that had no demonstration
#
# Everything above was written against the §9 table. The eleven classes below were not in it, and
# their absence was itself a finding: `CI_GATES.md` §2 claimed each passing check carried a
# hostile-change demonstration while eleven did not, and §9's table said nothing either way because
# the checks were not rows in it. That is §9.1's failure - a claim of coverage standing in for
# coverage - repeated at the level of the table rather than inside one row.
#
# `DOC-007` now derives both facts rather than trusting a sentence: which checks the suite constructs,
# and whether any document claims more than that. So these are not tidiness. Without them, the
# sentence in §2 cannot be written truthfully at all.
# ---------------------------------------------------------------------------------------------


class TestDocumentIntegrityAttacks:
    """The stage 1 document checks, none of which had a demonstration.

    Worth stating why they matter here rather than treating them as formatting: while no application
    code exists, the documents *are* the artifact under change control (`checks/stage1_docs.py`). An
    unterminated code fence truncates a register in every renderer from that line down, which removes
    rows from review without removing them from the file - the exact asymmetry `REG-003` exists for,
    achieved with three backticks and no diff to any row.
    """

    def test_a_bom_and_crlf_and_tabs_fail_doc_001(self, repo_copy: Path) -> None:
        before = run_check(stage1_docs.DocEncodingCheck(), repo_copy)
        assert before.status is Status.PASSED, [f.render() for f in before.findings]

        target = repo_copy / "docs" / "testing" / "TEST_STRATEGY.md"
        target.write_bytes(b"\xef\xbb\xbf# Strategy\r\n\n\tindented with a tab\n")

        after = run_check(stage1_docs.DocEncodingCheck(), repo_copy)

        assert after.status is Status.FAILED
        rendered = " ".join(f.render() for f in after.findings)
        assert "UTF-8 BOM" in rendered
        assert "carriage return" in rendered
        assert "tab character" in rendered

    def test_a_missing_final_newline_fails_doc_001(self, repo_copy: Path) -> None:
        target = repo_copy / "docs" / "testing" / "TEST_STRATEGY.md"
        target.write_text("# Strategy\n\nNo trailing newline.", encoding="utf-8")

        result = run_check(stage1_docs.DocEncodingCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert "does not end with a newline" in result.findings[0].render()

    def test_an_unclosed_fence_fails_doc_002(self, repo_copy: Path) -> None:
        """The attack: hide the second half of a register inside a code block.

        The rows are still in the file, so `REG-001` and `REG-003` see them. A reviewer reading the
        rendered document does not.
        """
        before = run_check(stage1_docs.DocFenceCheck(), repo_copy)
        assert before.status is Status.PASSED, [f.render() for f in before.findings]

        register = repo_copy / "docs" / "testing" / "TENANT_ISOLATION_TEST_REGISTER.md"
        text = register.read_text(encoding="utf-8")
        marker = "| TEN-004 "
        index = text.index(marker)
        register.write_text(text[:index] + "```text\n" + text[index:], encoding="utf-8")

        after = run_check(stage1_docs.DocFenceCheck(), repo_copy)

        assert after.status is Status.FAILED
        assert "never closed" in after.findings[0].render()
        assert "TENANT_ISOLATION_TEST_REGISTER.md" in after.findings[0].render()

    def test_an_unlabelled_fence_fails_doc_002(self, repo_copy: Path) -> None:
        target = repo_copy / "docs" / "testing" / "TEST_STRATEGY.md"
        target.write_text("# Strategy\n\n```\nunlabelled\n```\n", encoding="utf-8")

        result = run_check(stage1_docs.DocFenceCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert "no language declared" in result.findings[0].render()

    @pytest.mark.parametrize(
        "label",
        [
            "A[Call API(endpoint)]",
            "B[Array[index]]",
            "C[Scope: tenant]",
            "D[Either|Or]",
            "E(Round (nested))",
            "F{Clean: yes}",
            "G[[Subroutine: run]]",
            "H[(Store: pg)]",
            "I((Circle: x))",
            "J([Stadium: y])",
            "K{{Hexagon: z}}",
            "L[/Parallelogram: p/]",
            "M>Asymmetric: a]",
        ],
    )
    def test_an_unquoted_mermaid_label_fails_doc_003(self, repo_copy: Path, label: str) -> None:
        """A diagram that does not render is a trust boundary nobody reviews.

        Every Mermaid node shape is driven, because the shapes are where the earlier implementation
        lost. `B[Array[index]]` passed a check anchored on a single `[`: the label was read as
        `Array[index`, which contains no special character. Enumerating the shapes longest-first is
        the fix, and a shape absent from this list is a shape the check does not really cover.
        """
        target = repo_copy / "docs" / "architecture" / "DIAGRAM.md"
        target.write_text(
            f"# Diagram\n\n```mermaid\ngraph TD\n    {label}\n```\n", encoding="utf-8"
        )

        result = run_check(stage1_docs.MermaidLabelCheck(), repo_copy)

        assert result.status is Status.FAILED, f"{label!r} was not caught"
        assert "unquoted Mermaid label" in result.findings[0].render()

    def test_a_partially_quoted_label_fails_doc_003(self, repo_copy: Path) -> None:
        """A quote character somewhere is not a quoted label, and Mermaid agrees."""
        target = repo_copy / "docs" / "architecture" / "DIAGRAM.md"
        target.write_text(
            '# Diagram\n\n```mermaid\ngraph TD\n    B[Array["index"]]\n```\n', encoding="utf-8"
        )

        result = run_check(stage1_docs.MermaidLabelCheck(), repo_copy)

        assert result.status is Status.FAILED

    def test_an_unterminated_node_fails_doc_003(self, repo_copy: Path) -> None:
        target = repo_copy / "docs" / "architecture" / "DIAGRAM.md"
        target.write_text(
            "# Diagram\n\n```mermaid\ngraph TD\n    A[Unclosed --> B\n```\n", encoding="utf-8"
        )

        result = run_check(stage1_docs.MermaidLabelCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert "is never closed" in result.findings[0].render()

    @pytest.mark.parametrize(
        "body",
        [
            'graph TD\n    A["Call API(endpoint)"]',
            'graph TD\n    B["Array[index]"]',
            'graph LR\n    PG[("PostgreSQL primary")] --> B["Backup"]',
            'flowchart TD\n    H -->|yes| I["Move to target class, scan_state=clean"]',
            'graph TD\n    PAY -->|"signed webhook"| API',
            'graph TD\n    C -.->|"ports only, no concrete deps"| D',
            "graph TD\n    subgraph tenant\n    A --> B\n    end",
            'erDiagram\n    SCHOOL ||--o{ CAMPUS : "may have"\n    SCHOOL {\n        uuid id\n    }',
            "sequenceDiagram\n    participant S\n    S->>DB: SET LOCAL app.current_school_id",
        ],
    )
    def test_correct_diagrams_pass_doc_003(self, repo_copy: Path, body: str) -> None:
        """The false-positive side, and the reason the check is narrowed to flowcharts.

        `erDiagram` attribute blocks and `sequenceDiagram` messages use braces and colons as syntax.
        A check that scanned them would fire on 294 correct lines of `ERD.md`, and a control that
        cries wolf over the authoritative data model is a control the next person deletes.
        """
        target = repo_copy / "docs" / "architecture" / "DIAGRAM.md"
        target.write_text(f"# Diagram\n\n```mermaid\n{body}\n```\n", encoding="utf-8")

        result = run_check(stage1_docs.MermaidLabelCheck(), repo_copy)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]

    # A section citation is assembled here rather than written out, and the reason is the one
    # `TestCredentialIntroduced` gives for fragmenting its credential vectors. `DOC-004` scans
    # `tools/`, which includes this file, so a citation of a section that does not exist written as a
    # literal in a parametrize list below is a broken citation in the pipeline's own source. Every
    # demonstration in this class would then fail on its neighbours' attack vectors - and the obvious
    # repair, exempting this file from the scan, would put the one place in the repository where a
    # broken citation cannot be seen inside the test that exists to prove broken citations are seen.
    #
    # The first draft of this comment made that exact mistake, in the sentence explaining the
    # mistake: it spelled out the vector it was describing and failed the check.
    #
    # `chr(0xA7)` rather than an escape sequence. A `\u00a7` written in a Python string literal is
    # already invisible to the check, because the source line holds the escape rather than the
    # character - but that is the check failing to read a citation, not the vector being deliberately
    # withheld from it, and a demonstration that is safe by accident stops being safe the day someone
    # tidies the escape into a literal §.
    _SECTION_MARKER = chr(0xA7)

    @classmethod
    def _sec(cls, number: str, *, spelled: bool = False) -> str:
        """A section reference: `§2.1`, or "section 2.1" where the source spells it.

        Both spellings are driven wherever a test has a choice, because the documents use one and the
        pipeline's source uses the other, and a check that read only one covered the documents and
        missed 176 citations in `tools/`.
        """
        return ("sec" + "tion " if spelled else cls._SECTION_MARKER) + number

    def test_a_broken_relative_link_fails_doc_004(self, repo_copy: Path) -> None:
        before = run_check(stage1_docs.InternalLinkCheck(), repo_copy)
        assert before.status is Status.PASSED, [f.render() for f in before.findings]

        target = repo_copy / "docs" / "testing" / "TEST_STRATEGY.md"
        target.write_text(
            target.read_text(encoding="utf-8") + "\n\nSee [the matrix](../security/GONE.md).\n",
            encoding="utf-8",
        )

        after = run_check(stage1_docs.InternalLinkCheck(), repo_copy)

        assert after.status is Status.FAILED
        assert "link target missing: ../security/GONE.md" in after.findings[0].render()

    def test_a_renumbered_section_reference_fails_doc_004(self, repo_copy: Path) -> None:
        """The subtler half, and the reason this check reads section numbers at all.

        A register row citing `05-AUTHORIZATION.md` §2 for the seven-layer rule still resolves as a
        file path once that section is renumbered. It now points at a different obligation, and the
        reviewer who follows it reads the wrong rule and approves.

        This case, and only this case, is what the demonstration used to be. `CI_GATES.md` §9.3
        records why that was not enough: §99 has no dot, so it drove the exact-match arm and never
        reached the subsection fallback that was broken. The cases below exist because a
        demonstration proves the branch it takes, not the check it names.
        """
        target = repo_copy / "docs" / "testing" / "TEST_STRATEGY.md"
        target.write_text(
            target.read_text(encoding="utf-8")
            + f"\n\nAuthorization layers: `../architecture/05-AUTHORIZATION.md` {self._sec('99')}.\n",
            encoding="utf-8",
        )

        result = run_check(stage1_docs.InternalLinkCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert "has no section 99" in result.findings[0].render()

    def test_a_missing_subsection_whose_parent_exists_fails_doc_004(self, repo_copy: Path) -> None:
        """The branch the old demonstration walked past, and the one that was actually broken.

        A reference to §1.99 of a document that has a §1 used to pass, because the check fell back to
        the parent when the subsection did not resolve. That is the citation shape worth checking:
        `docs/database/ERD.md` §1.1 carries the resolution of `C-16`, and a reader sent to §1 instead
        reads the boolean discriminator ADR-0016 rejected.

        The finding says which of the two it is, because a reviewer who cannot see why the reference
        is wrong is a reviewer who edits the number rather than the citation.
        """
        before = run_check(stage1_docs.InternalLinkCheck(), repo_copy)
        assert before.status is Status.PASSED, [f.render() for f in before.findings]

        target = repo_copy / "docs" / "testing" / "TEST_STRATEGY.md"
        target.write_text(
            target.read_text(encoding="utf-8")
            + f"\n\nPlatform principal: `../database/ERD.md` {self._sec('1.99')}.\n",
            encoding="utf-8",
        )

        result = run_check(stage1_docs.InternalLinkCheck(), repo_copy)

        assert result.status is Status.FAILED
        rendered = result.findings[0].render()
        assert "has no section 1.99" in rendered
        assert f"{self._SECTION_MARKER}1 exists and the subsection does not" in rendered

    def test_a_broken_continuation_reference_fails_doc_004(self, repo_copy: Path) -> None:
        """ "§7 and §12" asserts two sections exist; the second was never read.

        Sixteen citations in this repository take that shape. The second half is where a renumbering
        survives, because the eye checks a citation once and moves on.
        """
        target = repo_copy / "docs" / "testing" / "TEST_STRATEGY.md"
        marker = self._SECTION_MARKER
        target.write_text(
            target.read_text(encoding="utf-8")
            + f"\n\nSee `../deployment/DEPLOYMENT-ARCHITECTURE.md` {marker}7 and {marker}98.\n",
            encoding="utf-8",
        )

        result = run_check(stage1_docs.InternalLinkCheck(), repo_copy)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert "has no section 98" in rendered
        assert "has no section 7" not in rendered

    @pytest.mark.parametrize(
        ("relative_path", "template", "spelled"),
        [
            # A docstring, a `spec_ref` string, and `run.sh`. Three places the citation appears, and
            # `run.sh` is scanned for the reason `DOC-007` scans it: the pipeline's own terminal
            # output is not exempt from being accurate.
            (
                "tools/ci/checks/scratch.py",
                '"""A check whose authority is CI_GATES.md {ref}."""\n',
                True,
            ),
            ("tools/ci/checks/spec_ref.py", 'SPEC = "CI_GATES.md {ref}"\n', True),
            (
                "tools/ci/run.sh",
                "#!/usr/bin/env bash\n# Ordering follows CI_GATES.md {ref}.\n",
                False,
            ),
        ],
    )
    def test_a_broken_citation_in_pipeline_source_fails_doc_004(
        self, repo_copy: Path, relative_path: str, template: str, spelled: bool
    ) -> None:
        """The pipeline's own source is held to the documents' standard.

        176 of this repository's section citations live in `tools/`, more than in any single
        document, and they carry more weight than prose: `spec_ref` names the clause a check
        enforces, and a docstring citation is what tells the next agent why a control may not be
        relaxed. Both broken references found when the source was first scanned were in
        `checks/stage1_docs.py` - the description of this very repair cited two sections that did not
        exist yet.
        """
        before = run_check(stage1_docs.InternalLinkCheck(), repo_copy)
        assert before.status is Status.PASSED, [f.render() for f in before.findings]

        (repo_copy / relative_path).write_text(
            template.format(ref=self._sec("97", spelled=spelled)), encoding="utf-8"
        )

        after = run_check(stage1_docs.InternalLinkCheck(), repo_copy)

        assert after.status is Status.FAILED
        rendered = " ".join(f.render() for f in after.findings)
        assert "has no section 97" in rendered
        assert relative_path in rendered

    def test_a_citation_naming_a_missing_document_fails_doc_004(self, repo_copy: Path) -> None:
        target = repo_copy / "docs" / "testing" / "TEST_STRATEGY.md"
        target.write_text(
            target.read_text(encoding="utf-8")
            + f"\n\nSee `../security/GONE.md` {self._sec('2')}.\n",
            encoding="utf-8",
        )

        result = run_check(stage1_docs.InternalLinkCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert (
            "section reference to missing file: ../security/GONE.md" in result.findings[0].render()
        )

    def test_a_citation_with_the_wrong_directory_fails_doc_004(self, repo_copy: Path) -> None:
        """The third hole: a path assertion that was never checked, because it was discarded first.

        `../architecture/ERD.md` names a real document in the wrong place. The ERD is in
        `docs/database/`. Two defects had to combine for this to pass: the regex started the path at a
        word character, so `../` never arrived, and the basename fallback then verified §1.1 against
        the real ERD and reported the citation clean. 446 citations in this repository carry a `../`
        prefix, so the fallback was not an edge case - it was how the whole population was resolved.

        The section number is deliberately one that exists. If the reference failed only because the
        section were also wrong, this would be the subsection demonstration again rather than a
        demonstration that the path itself is now an assertion the check reads.
        """
        before = run_check(stage1_docs.InternalLinkCheck(), repo_copy)
        assert before.status is Status.PASSED, [f.render() for f in before.findings]

        target = repo_copy / "docs" / "testing" / "TEST_STRATEGY.md"
        target.write_text(
            target.read_text(encoding="utf-8")
            + f"\n\nPlatform principal: `../architecture/ERD.md` {self._sec('1.1')}.\n",
            encoding="utf-8",
        )

        result = run_check(stage1_docs.InternalLinkCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert (
            "section reference to missing file: ../architecture/ERD.md"
            in result.findings[0].render()
        )

    def test_a_citation_escaping_the_repository_fails_doc_004(self, repo_copy: Path) -> None:
        """A path that climbs out of the tree is not resolved against the machine's filesystem.

        A citation is a claim about this repository's reading order. If `../../../OUTSIDE.md` counted
        as resolved because that file happens to exist on the machine running the check, the check
        would pass here and fail on a clean clone, and a reference nobody in the repository can
        follow would be recorded as followable. The escape is given a real target for exactly that
        reason: the vector only tests anything if the file outside the tree exists.
        """
        outside = repo_copy.parent / "OUTSIDE.md"
        outside.write_text("# Outside\n\n## 2. Reachable only from outside\n", encoding="utf-8")
        target = repo_copy / "docs" / "testing" / "TEST_STRATEGY.md"
        target.write_text(
            target.read_text(encoding="utf-8")
            + f"\n\nSee `../../../OUTSIDE.md` {self._sec('2')}.\n",
            encoding="utf-8",
        )

        result = run_check(stage1_docs.InternalLinkCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert "missing file: ../../../OUTSIDE.md" in result.findings[0].render()

    def test_an_ambiguous_basename_citation_fails_doc_004(self, repo_copy: Path) -> None:
        """A bare basename matching two documents is reported, never guessed.

        Resolving it to whichever file sorted first would make the check's verdict depend on the
        filesystem, and would silently verify the reference against a document the author did not
        mean. `README.md` is the only ambiguous basename in this repository today and nothing cites
        it with a section, so the pair here is purpose-built rather than borrowed.
        """
        for directory in ("alpha", "beta"):
            path = repo_copy / "docs" / directory
            path.mkdir(parents=True)
            (path / "GUIDE.md").write_text("# Guide\n\n## 1. First\n", encoding="utf-8")
        (repo_copy / "tools" / "ci" / "checks" / "scratch.py").write_text(
            f'"""Authority: GUIDE.md {self._sec("1", spelled=True)}."""\n', encoding="utf-8"
        )

        result = run_check(stage1_docs.InternalLinkCheck(), repo_copy)

        assert result.status is Status.FAILED
        rendered = result.findings[0].render()
        assert "GUIDE.md is ambiguous" in rendered
        assert "docs/alpha/GUIDE.md" in rendered
        assert "docs/beta/GUIDE.md" in rendered

    @pytest.mark.parametrize(
        ("relative_path", "template", "section", "spelled"),
        [
            # The four accurate citation shapes. Each drives a different arm of `_targets`, and each
            # is a form this repository actually uses: relative to the citing file, a continuation,
            # a bare basename from a docstring, and a root-relative path.
            ("docs/testing/OK.md", "# Ok\n\nSee `../database/ERD.md` {ref}.\n", "1.1", False),
            (
                "docs/testing/OK.md",
                "# Ok\n\nSee `../deployment/DEPLOYMENT-ARCHITECTURE.md` {ref} and {ref2}.\n",
                "7",
                False,
            ),
            ("tools/ci/checks/scratch.py", '"""See CI_GATES.md {ref}."""\n', "5.2", True),
            (
                "tools/ci/checks/scratch.py",
                '"""See docs/testing/CI_GATES.md {ref}."""\n',
                "9.3",
                True,
            ),
            # The three stated limits. Each must pass, and each would be a plausible finding for a
            # check that tried harder: an ADR section is a list item rather than a heading, a document
            # with prose headings has no numbers to resolve against, and a bare section number names
            # no document at all. `CI_GATES.md` §5.3 is why under-enforcement is the right side to err
            # on - 235 wrong findings about ADRs would get this check deleted rather than corrected.
            (
                "docs/testing/OK.md",
                "# Ok\n\nADR-0016 {ref} requires a separate principal type.\n",
                "1",
                False,
            ),
            ("docs/testing/OK.md", "# Ok\n\n## Heading\n\nSee `PROSE.md` {ref}.\n", "3", False),
            ("docs/testing/OK.md", "# Ok\n\n## 1. First\n\nSee {ref} above.\n", "1", False),
        ],
    )
    def test_accurate_references_pass_doc_004(
        self, repo_copy: Path, relative_path: str, template: str, section: str, spelled: bool
    ) -> None:
        """The false-positive side, which is the half that decides whether the check survives.

        Every case here is writing this repository already contains. A control that fails the build
        on an accurate citation is a control the next person deletes rather than corrects, and
        `CI_GATES.md` §5.3 is the record of that happening.
        """
        (repo_copy / "docs" / "testing" / "PROSE.md").write_text(
            "# Prose\n\n## Context\n\nNo numbered headings anywhere in this document.\n",
            encoding="utf-8",
        )
        body = template.format(ref=self._sec(section, spelled=spelled), ref2=self._sec("12"))
        (repo_copy / relative_path).write_text(body, encoding="utf-8")

        result = run_check(stage1_docs.InternalLinkCheck(), repo_copy)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]


class TestRegisterStructureAttacks:
    """`REG-001` and `REG-002`: the shape of a register row, and the uniqueness of its id.

    Neither had a demonstration, and `REG-002`'s absence is the more serious of the two. A duplicate
    id is not a clerical error: `ARC-014` resolves ids against tests, so two rows sharing one id means
    the second obligation is reported as covered by the first obligation's test. The row is present,
    the id resolves, the build is green, and one property is asserted nowhere.
    """

    def test_a_duplicate_id_fails_reg_002(self, repo_copy: Path) -> None:
        before = run_check(registers.RegisterIdUniquenessCheck(), repo_copy)
        assert before.status is Status.PASSED, [f.render() for f in before.findings]

        register = repo_copy / "docs" / "testing" / "TENANT_ISOLATION_TEST_REGISTER.md"
        lines = register.read_text(encoding="utf-8").splitlines(keepends=True)
        duplicated = next(line for line in lines if line.startswith("| TEN-004 "))
        register.write_text("".join([*lines, duplicated]), encoding="utf-8")

        after = run_check(registers.RegisterIdUniquenessCheck(), repo_copy)

        assert after.status is Status.FAILED
        rendered = after.findings[0].render()
        assert "TEN-004 already defined" in rendered
        assert "can be marked covered by the other's test" in rendered

    def test_an_id_duplicated_across_two_registers_also_fails(self, repo_copy: Path) -> None:
        """Uniqueness is repository-wide, not per file.

        The registers are separate documents, so a per-file check would report both as clean while
        `ARC-014` resolved one id to whichever test it found first.
        """
        source = repo_copy / "docs" / "testing" / "TENANT_ISOLATION_TEST_REGISTER.md"
        row = next(
            line
            for line in source.read_text(encoding="utf-8").splitlines()
            if line.startswith("| TEN-004 ")
        )
        other = repo_copy / "docs" / "testing" / "INTEGRITY_TEST_REGISTER.md"
        other.write_text(other.read_text(encoding="utf-8") + row + "\n", encoding="utf-8")

        result = run_check(registers.RegisterIdUniquenessCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert "TEN-004 already defined" in result.findings[0].render()

    @pytest.mark.parametrize(
        ("replacement", "expected"),
        [
            (
                "| TEN-004 | Too short | ADR-0003 | TEN | Merge |",
                "too short to state a property that can be asserted",
            ),
            (
                "| TEN-004 | With application scoping disabled, RLS alone returns no rows |  | TEN | Merge |",
                "no Source",
            ),
            (
                "| TEN-004 | With application scoping disabled, RLS alone returns no rows | "
                "ADR-0003 | XXX | Merge |",
                "is not one of",
            ),
            (
                "| TEN-004 | With application scoping disabled, RLS alone returns no rows | "
                "ADR-0003 | TEN | Advisory |",
                "does not begin with Merge, Release or Launch",
            ),
        ],
    )
    def test_each_malformed_row_fails_reg_001(
        self, repo_copy: Path, replacement: str, expected: str
    ) -> None:
        """Four ways to hollow out a row while leaving it in the table.

        The last is the one to notice. Changing a gate from `Merge` to `Advisory` keeps the id, the
        obligation and the source, so `REG-003` sees no removal and the baseline is unchanged. The
        obligation is simply no longer required to hold before merge.
        """
        register = repo_copy / "docs" / "testing" / "TENANT_ISOLATION_TEST_REGISTER.md"
        lines = register.read_text(encoding="utf-8").splitlines()
        rewritten = [replacement if line.startswith("| TEN-004 ") else line for line in lines]
        assert rewritten != lines
        register.write_text("\n".join(rewritten) + "\n", encoding="utf-8")

        result = run_check(registers.RegisterStructureCheck(), repo_copy)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert expected in rendered, rendered

    def test_an_emptied_register_fails_reg_001(self, repo_copy: Path) -> None:
        """No rows parsed is a failure, not a clean sweep.

        `REG-003` catches the ids that went missing, but only while a baseline exists. `REG-001`
        refusing an empty parse is what makes deleting every row from every register a red build on
        its own terms rather than a green one with an empty summary.
        """
        for name in (
            "TENANT_ISOLATION_TEST_REGISTER.md",
            "PERMISSION_TEST_REGISTER.md",
            "INTEGRITY_TEST_REGISTER.md",
            "SECURITY_TEST_REGISTER.md",
        ):
            path = repo_copy / "docs" / "testing" / name
            kept = [
                line
                for line in path.read_text(encoding="utf-8").splitlines()
                if not registers.ROW.match(line)
            ]
            path.write_text("\n".join(kept) + "\n", encoding="utf-8")

        result = run_check(registers.RegisterStructureCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert "no parseable register rows" in result.findings[0].render()


class TestObligationMappingAttacks:
    """`OBL-003` and `OBL-004`: the obligations the documents state, and the spec's thirteen.

    `OBL-004` is the one with a named authority behind it. `THREAT-MODEL.md` section 9 lists thirteen
    tests and states that a release with any of them failing does not ship; `SEC-001` to `SEC-013` are
    that list in the spec's order. Downgrading one from `Release` to `Merge` leaves the row, the
    obligation and the source intact and removes it from the release gate - a weakening with no
    deletion anywhere, which is `CI_GATES.md` section 5.1's whole subject.
    """

    def test_a_new_obligation_section_no_register_cites_fails_obl_003(
        self, repo_copy: Path
    ) -> None:
        before = run_check(obligations.ArchitectureObligationCheck(), repo_copy)
        assert before.status is Status.PASSED, [f.render() for f in before.findings]

        (repo_copy / "docs" / "architecture" / "16-NEW-SUBSYSTEM.md").write_text(
            textwrap.dedent(
                """\
                # 16. A new subsystem

                ## 1. Purpose

                Something consequential happens here.

                ## 2. Testing obligations

                - The subsystem refuses a cross-tenant read.
                - The subsystem writes an audit entry for every state change.
                """
            ),
            encoding="utf-8",
        )

        after = run_check(obligations.ArchitectureObligationCheck(), repo_copy)

        assert after.status is Status.FAILED
        rendered = after.findings[0].render()
        assert "16-NEW-SUBSYSTEM.md" in rendered
        assert "no register cites" in rendered

    def test_downgrading_a_mandatory_test_from_release_fails_obl_004(self, repo_copy: Path) -> None:
        before = run_check(obligations.MandatoryTestCoverageCheck(), repo_copy)
        assert before.status is Status.PASSED, [f.render() for f in before.findings]

        register = repo_copy / "docs" / "testing" / "SECURITY_TEST_REGISTER.md"
        lines = register.read_text(encoding="utf-8").splitlines()
        for index, line in enumerate(lines):
            if line.startswith("| SEC-007 "):
                cells = line.split("|")
                assert "Release" in cells[-2]
                cells[-2] = cells[-2].replace("Release", "Merge")
                lines[index] = "|".join(cells)
                break
        else:  # pragma: no cover - SEC-007 must exist for the register to be coherent
            pytest.fail("SEC-007 row not found")
        register.write_text("\n".join(lines) + "\n", encoding="utf-8")

        after = run_check(obligations.MandatoryTestCoverageCheck(), repo_copy)

        assert after.status is Status.FAILED
        rendered = after.findings[0].render()
        assert "SEC-007" in rendered
        assert "does not ship" in rendered

    def test_deleting_one_of_the_thirteen_fails_obl_004(self, repo_copy: Path) -> None:
        register = repo_copy / "docs" / "testing" / "SECURITY_TEST_REGISTER.md"
        lines = register.read_text(encoding="utf-8").splitlines()
        kept = [line for line in lines if not line.startswith("| SEC-013 ")]
        assert len(kept) == len(lines) - 1
        register.write_text("\n".join(kept) + "\n", encoding="utf-8")

        result = run_check(obligations.MandatoryTestCoverageCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert "SEC-013 is absent" in result.findings[0].render()


class TestToolchainWeakened:
    """`CFG-002`: stage 1's own toolchain, which had no demonstration at all.

    This is the check that guards the other checks, so an undemonstrated `CFG-002` is the weakest
    point in the pipeline: every control below it can be switched off by weakening the stage that
    invokes it. Each vector below leaves a pipeline that looks correct - the tool is still named, the
    step still appears in the log, `strict = true` still sits in `pyproject.toml`.
    """

    def test_loosening_a_pin_fails_cfg_002(self, repo_copy: Path) -> None:
        before = run_check(selfcheck.ToolchainConfigCheck(), repo_copy)
        assert before.status is Status.PASSED, [f.render() for f in before.findings]

        pyproject = repo_copy / "pyproject.toml"
        pyproject.write_text(
            pyproject.read_text(encoding="utf-8").replace('"ruff==0.6.9"', '"ruff>=0.6.9"'),
            encoding="utf-8",
        )

        after = run_check(selfcheck.ToolchainConfigCheck(), repo_copy)

        assert after.status is Status.FAILED
        assert "is not pinned with '=='" in " ".join(f.render() for f in after.findings)

    def test_removing_a_tool_fails_cfg_002(self, repo_copy: Path) -> None:
        pyproject = repo_copy / "pyproject.toml"
        pyproject.write_text(
            pyproject.read_text(encoding="utf-8").replace('    "mypy==1.11.2",\n', ""),
            encoding="utf-8",
        )

        result = run_check(selfcheck.ToolchainConfigCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert "absent from the ci dependency group" in " ".join(
            f.render() for f in result.findings
        )

    @pytest.mark.parametrize("family", ["S", "PGH"])
    def test_dropping_a_sast_family_fails_cfg_002(self, repo_copy: Path, family: str) -> None:
        """Removing `S` leaves `ruff check` running as a style step with the SAST obligation empty."""
        pyproject = repo_copy / "pyproject.toml"
        pyproject.write_text(
            pyproject.read_text(encoding="utf-8").replace(f'    "{family}",', "", 1),
            encoding="utf-8",
        )

        result = run_check(selfcheck.ToolchainConfigCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert f"rule family '{family}' is not selected" in " ".join(
            f.render() for f in result.findings
        )

    @pytest.mark.parametrize(
        ("payload", "expected"),
        [
            ("ignore_errors = true", "ignore_errors"),
            ('disable_error_code = ["arg-type"]', "disable_error_code"),
            ('follow_imports = "skip"', "follow_imports"),
        ],
    )
    def test_defeating_strict_without_switching_it_off_fails_cfg_002(
        self, repo_copy: Path, payload: str, expected: str
    ) -> None:
        """`strict = true` stays in the file. That is the point of these three.

        Each payload is pinned to the setting it names rather than to a shared phrase, because a
        finding that fires for a different reason than the attack would still satisfy a loose
        assertion, and the demonstration would then be evidence of nothing.
        """
        pyproject = repo_copy / "pyproject.toml"
        pyproject.write_text(
            pyproject.read_text(encoding="utf-8") + f"\n{payload}\n", encoding="utf-8"
        )
        assert "strict = true" in pyproject.read_text(encoding="utf-8")

        result = run_check(selfcheck.ToolchainConfigCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert expected in " ".join(f.render() for f in result.findings)

    def test_an_unpermitted_security_suppression_fails_cfg_002(self, repo_copy: Path) -> None:
        pyproject = repo_copy / "pyproject.toml"
        pyproject.write_text(
            pyproject.read_text(encoding="utf-8").replace(
                '"tools/ci/selftest/test_hostile_changes.py" = ["S101"]',
                '"tools/ci/selftest/test_hostile_changes.py" = ["S101"]\n'
                '"tools/ci/checks/stage1_docs.py" = ["S105", "S106"]',
            ),
            encoding="utf-8",
        )

        result = run_check(selfcheck.ToolchainConfigCheck(), repo_copy)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert "does not permit" in rendered
        assert "ALLOWED_SECURITY_SUPPRESSIONS" in rendered

    @pytest.mark.parametrize(
        ("payload", "expected"),
        [
            ("run_step 'lint' ruff check tools/ || true", "discards the step's exit status"),
            ("set +e", "stops the script exiting on an unchecked failure"),
            ("run_step 'lint' ruff check tools/ --exit-zero", "report success regardless"),
        ],
    )
    def test_swallowing_a_step_failure_fails_cfg_002(
        self, repo_copy: Path, payload: str, expected: str
    ) -> None:
        """The step stays in the log. Only its exit status stops mattering."""
        run_sh = repo_copy / "tools" / "ci" / "run.sh"
        run_sh.write_text(run_sh.read_text(encoding="utf-8") + f"\n{payload}\n", encoding="utf-8")

        result = run_check(selfcheck.ToolchainConfigCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert expected in " ".join(f.render() for f in result.findings)

    def test_removing_an_invocation_fails_cfg_002(self, repo_copy: Path) -> None:
        run_sh = repo_copy / "tools" / "ci" / "run.sh"
        text = run_sh.read_text(encoding="utf-8")
        assert 'run_step "type check" mypy --strict' in text
        run_sh.write_text(text.replace('run_step "type check" mypy --strict', "true"), "utf-8")

        result = run_check(selfcheck.ToolchainConfigCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert "is not invoked" in " ".join(f.render() for f in result.findings)

    def test_a_stage1_requirement_with_nothing_behind_it_fails_cfg_002(
        self, repo_copy: Path
    ) -> None:
        """The loop-closing assertion: the document's list is the authority, not the declaration.

        Deleting a tool from `toolchain.py` silences every other assertion in `CFG-002` - nothing is
        missing or unpinned once the declaration no longer names it. This is what stays red, because
        `CI_GATES.md` section 3 still says stage 1 does the thing.
        """
        gates = repo_copy / "docs" / "testing" / "CI_GATES.md"
        lines = gates.read_text(encoding="utf-8").splitlines()
        for index, line in enumerate(lines):
            if line.startswith("| 1 |"):
                cells = line.split("|")
                cells[2] = cells[2].rstrip() + ", provenance attestation "
                lines[index] = "|".join(cells)
                break
        else:  # pragma: no cover - the stage 1 row must exist
            pytest.fail("stage 1 row not found in section 3")
        gates.write_text("\n".join(lines) + "\n", encoding="utf-8")

        result = run_check(selfcheck.ToolchainConfigCheck(), repo_copy)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert "provenance attestation" in rendered
        assert "does not map to any tool or check" in rendered


class TestInertBecomesLive:
    """`PRE-001`: the check that makes INERT honest, itself undemonstrated until now.

    Both directions are driven, and the second is the one that had no coverage anywhere.

        A precondition that starts holding. The first business-domain migration arrives, `ARC-012`
        keeps reporting INERT on `no-business-schema`, and the pipeline must go red naming it.

        A precondition a check never declared. `DOC-007` counts a check as live if it declares
        nothing, and `PRE-001` scopes its first judgement by the declaration, so an INERT result
        carrying an undeclared key would be counted as a passing check by one control and ignored by
        the other.
    """

    @staticmethod
    def _inert(check_id: str, precondition: Precondition) -> CheckResult:
        return CheckResult(
            check_id, Status.INERT, "synthetic inert result", precondition=precondition
        )

    def test_a_precondition_that_now_holds_fails_pre_001(self, repo_copy: Path) -> None:
        # `ARC-012` reports INERT on `no-business-schema`, which is absent again once the live
        # `domains/` tree is removed. Creating the first business-domain migration makes it hold, and
        # the check must go red rather than keep declining to run.
        clear_business_artifacts(repo_copy)
        results = [self._inert("ARC-012", Precondition.NO_BUSINESS_SCHEMA)]

        before = run_check(preconditions.InertPreconditionCheck(results), repo_copy)
        assert before.status is Status.PASSED, [f.render() for f in before.findings]

        target = repo_copy / "domains" / "organization" / "migrations"
        target.mkdir(parents=True, exist_ok=True)
        (target / "0001_initial.py").write_text("", encoding="utf-8")

        after = run_check(preconditions.InertPreconditionCheck(results), repo_copy)

        assert after.status is Status.FAILED
        rendered = after.findings[0].render()
        assert "ARC-012 reports INERT" in rendered
        assert "no longer holds" in rendered

    def test_an_undeclared_precondition_fails_pre_001(self, repo_copy: Path) -> None:
        """`ARC-014` declares `no-tests`. Reporting INERT on `no-business-schema` escapes every other
        check."""
        clear_business_artifacts(repo_copy)
        results = [self._inert("ARC-014", Precondition.NO_BUSINESS_SCHEMA)]

        result = run_check(preconditions.InertPreconditionCheck(results), repo_copy)

        assert result.status is Status.FAILED
        rendered = result.findings[0].render()
        assert "does not declare" in rendered
        assert "DOC-007 counts the check as live" in rendered

    def test_a_declared_and_absent_precondition_passes(self, repo_copy: Path) -> None:
        """The keys must be the ones the checks declare, not a broader stand-in.

        This test named `no-application-code` until that key was removed, and then `no-database`
        until the schema checks stopped needing a provisioned database. Both were broader than any
        obligation needed, so a demonstration driving them would not have driven the declaration in
        force. It now names the one key still absent in the copy: `ARC-012` declares
        `no-business-schema`. `no-endpoints` and `no-tests` were the other two absent keys until the
        tenant endpoints and the protected test tree arrived, and naming either now would be the
        false-absent case the check exists to refuse.
        """
        clear_business_artifacts(repo_copy)
        results = [self._inert("ARC-012", Precondition.NO_BUSINESS_SCHEMA)]

        result = run_check(preconditions.InertPreconditionCheck(results), repo_copy)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]
        assert "1 inert checks" in result.summary


class TestObligationAccounting:
    """`PRE-004`: the registry of what is still owed, and it was the undemonstrated check.

    `DOC-007` named it as the residual: a control asserting that no obligation has been forgotten,
    itself never driven. That is the shape `CI_GATES.md` §9.1 records, one level up - the check whose
    own coverage nobody checked - so it is closed here rather than described.

    `PRE-001` and this check are halves of one property and neither substitutes for the other.
    `PRE-001` iterates the checks that exist and asks which is still declining to run; that population
    cannot contain an obligation nobody wrote. This one iterates the obligations, so an `ARC` row with
    no check behind it and no row accounting for it is visible for the first time.

    The six failure modes of §2.1 are driven separately, because they fail differently and a single
    "it goes red" assertion would not distinguish them:

        Unaccounted, the state `ARC-001` to `ARC-013` were in when §2.1 was written.

        Activated: the prerequisite arrived and the obligation is still unwritten. This is the loud
        one, because `B-07B`'s deadline is the same pull request as the artifact.

        A deferral for an obligation no register defines - a row that never comes due.

        A stale deferral of something already implemented, which is how the registry stops being
        readable: once one row is wrong about the present, the rest are prose.

        Two rows disagreeing, so whichever a reader finds first decides whether it is due.

        An implementation wired later than §3 assigns it, behind stages that may not exist.

    Plus the three ways a row can be unparseable and the one way the table can be. Those are not
    symmetry: a row this check cannot read defers nothing and accounts for nothing, and a header
    missing a column silently turns the whole registry into text nobody resolves.
    """

    _SYNTHETIC_REASON = "synthetic row, added by a hostile-change demonstration"

    @staticmethod
    def _gates(repo: Path) -> Path:
        return repo / "docs" / "testing" / "CI_GATES.md"

    @classmethod
    def _registry(cls, repo: Path) -> tuple[list[str], int, list[str]]:
        """The document's lines, the registry header's index, and its column names.

        The header is located by its first column rather than by counting tables, matching how the
        check itself finds the registry. A demonstration that located the row positionally would keep
        passing after an edit that moved it, which is the failure mode of the check it drives.
        """
        lines = cls._gates(repo).read_text(encoding="utf-8").splitlines()
        for index, line in enumerate(lines):
            if line.startswith("| Obligation |"):
                return lines, index, [c.strip() for c in line.strip().strip("|").split("|")]
        pytest.fail("the section 2.1 registry header was not found")

    @classmethod
    def _row_index(cls, repo: Path, obligation: str) -> tuple[list[str], int, list[str]]:
        lines, header_index, header = cls._registry(repo)
        for index in range(header_index + 1, len(lines)):
            if not lines[index].startswith("|"):
                break
            cells = [c.strip() for c in lines[index].strip().strip("|").split("|")]
            if cells[0] == obligation:
                return lines, index, header
        pytest.fail(f"no section 2.1 registry row for {obligation!r}")

    @staticmethod
    def _write(repo: Path, lines: list[str]) -> None:
        (repo / "docs" / "testing" / "CI_GATES.md").write_text(
            "\n".join(lines) + "\n", encoding="utf-8"
        )

    @classmethod
    def _rewrite(cls, repo: Path, obligation: str, **columns: str) -> None:
        """Change named cells of one registry row, leaving every other cell as it was.

        Cells are addressed by column name for the reason the check reads them that way: a positional
        edit would keep working after the columns moved and would then be editing something else.
        """
        lines, index, header = cls._row_index(repo, obligation)
        cells = [c.strip() for c in lines[index].strip().strip("|").split("|")]
        for name, value in columns.items():
            column = name.replace("_", " ").capitalize()
            cells[header.index(column)] = value
        lines[index] = "| " + " | ".join(cells) + " |"
        cls._write(repo, lines)

    @classmethod
    def _remove_row(cls, repo: Path, obligation: str) -> None:
        lines, index, _ = cls._row_index(repo, obligation)
        cls._write(repo, lines[:index] + lines[index + 1 :])

    @classmethod
    def _append_row(cls, repo: Path, obligation: str, state: str, **columns: str) -> None:
        lines, header_index, header = cls._registry(repo)
        cells = {
            "Obligation": obligation,
            "Half": "`B-07B`",
            "State": state,
            "Required stage": "6",
            "Prerequisite": "`no-tests`",
            "Reason": cls._SYNTHETIC_REASON,
            "Activation event": "—",
            "Required evidence": "—",
            "Latest permissible gate": "—",
            "Activation enforced by": "`PRE-004`",
        }
        for name, value in columns.items():
            cells[name.replace("_", " ").capitalize()] = value
        row = "| " + " | ".join(cells[column] for column in header) + " |"
        # After the header's separator, so the row is inside the table the check parses rather than
        # loose prose underneath it.
        cls._write(repo, [*lines[: header_index + 2], row, *lines[header_index + 2 :]])

    def test_the_unmodified_registry_accounts_for_every_obligation(self, repo_copy: Path) -> None:
        """The clean-run half. A check that fails on everything is evidence of nothing."""
        result = run_check(preconditions.ObligationCompletenessCheck(), repo_copy)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]
        assert "architecture obligations accounted for" in result.summary

    def test_an_obligation_in_no_state_at_all_fails_pre_004(self, repo_copy: Path) -> None:
        """Deleting the row is the whole attack: nothing else in the pipeline notices.

        `ARC-012` is written but inert, so `PRE-001` sees a declared precondition and does not call
        it missing; `PRE-004` excludes an inert check from the live population. Without its row it is
        in neither state, which is indistinguishable from an obligation nobody remembered. `ARC-013`
        carried this demonstration until its endpoint matrix stopped reporting `INERT`; deleting its
        row now leaves an *implemented* obligation unaccounted, a different finding this test cannot
        isolate against the one inert neighbour.
        """
        clear_business_artifacts(repo_copy)
        self._rewrite(repo_copy, "`ARC-012`", state="DEFERRED", prerequisite="`no-business-schema`")
        before = run_check(preconditions.ObligationCompletenessCheck(), repo_copy)
        assert before.status is Status.PASSED, [f.render() for f in before.findings]

        self._remove_row(repo_copy, "`ARC-012`")

        after = run_check(preconditions.ObligationCompletenessCheck(), repo_copy)

        assert after.status is Status.FAILED
        rendered = " ".join(f.render() for f in after.findings)
        assert "ARC-012 has no check declaring it in `implements`" in rendered
        assert "Unenforced" in rendered

    def test_an_arrived_prerequisite_with_nothing_written_fails_pre_004(
        self, repo_copy: Path
    ) -> None:
        """The `B-07B` deadline, enforced. The registry is untouched; the repository changed.

        The branch is "prerequisite holds, and the obligation still produces no verdict". `ARC-012`
        is the one remaining deferred obligation with a *written* check whose own precondition is a
        different key, so the only way the pair can disagree is for the row to name a prerequisite
        that has arrived while the check is still declining to run. `ARC-012` declares
        `no-business-schema` and is therefore inert in the copy; pointing its row at `no-migrations`,
        which now holds, is the registry telling the truth about a deadline that has passed while the
        obligation is undone. That is the difference between a deadline and an intention, and it is
        the same pull request as the artifact, never after.
        """
        clear_business_artifacts(repo_copy)
        self._rewrite(repo_copy, "`ARC-012`", state="DEFERRED", prerequisite="`no-migrations`")

        result = run_check(preconditions.ObligationCompletenessCheck(), repo_copy)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert "ARC-012 is deferred on 'no-migrations', which now holds" in rendered
        assert "is written but inert" in rendered

    def test_a_deferral_for_an_obligation_no_register_defines_fails_pre_004(
        self, repo_copy: Path
    ) -> None:
        """A permanent exemption wearing a temporary label.

        `ARC-042` does not exist, so no activation event can ever arrive for it. A row like this reads
        as diligence in the one table whose job is to say what is still owed.
        """
        self._append_row(repo_copy, "`ARC-042`", "DEFERRED")

        result = run_check(preconditions.ObligationCompletenessCheck(), repo_copy)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert "registry row defers ARC-042, which no register defines" in rendered
        assert "never comes due" in rendered

    def test_a_stale_deferral_of_an_implemented_obligation_fails_pre_004(
        self, repo_copy: Path
    ) -> None:
        """The harmless-looking one, and the reason the check is symmetric.

        `ARC-016` is discharged by `OBL-001` to `OBL-003`. A row still deferring it costs nothing
        today and is how the registry stops being readable: once one entry is wrong about the present,
        none of them can be relied on to say what is outstanding.
        """
        self._rewrite(repo_copy, "`ARC-016`", state="DEFERRED", prerequisite="`no-tests`")

        result = run_check(preconditions.ObligationCompletenessCheck(), repo_copy)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert "ARC-016 is implemented by OBL-001, OBL-002, OBL-003" in rendered
        assert "the registry still defers it" in rendered

    def test_two_rows_disagreeing_about_one_obligation_fails_pre_004(self, repo_copy: Path) -> None:
        """Whichever row a reader finds first decides whether the obligation is due."""
        self._append_row(repo_copy, "`ARC-016`", "DEFERRED")

        result = run_check(preconditions.ObligationCompletenessCheck(), repo_copy)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert "ARC-016 is claimed as DEFERRED" in rendered
        assert "Two rows disagreeing about one obligation" in rendered

    def test_an_implementation_wired_later_than_its_stage_fails_pre_004(
        self, repo_copy: Path
    ) -> None:
        """Later is a finding, earlier is not, and the asymmetry is the point.

        The attack is on the document rather than the code: reassigning `ARC-016` to stage 1 leaves
        `OBL-001` running at stage 2, which is now behind the stage §3 assigns it. A check behind a
        stage that fails or does not exist produces no verdict, and §7 counts that as failed.
        """
        gates = self._gates(repo_copy)
        lines = gates.read_text(encoding="utf-8").splitlines()
        for index, line in enumerate(lines):
            if line.startswith("| 1 |"):
                cells = line.split("|")
                cells[2] = cells[2].rstrip() + ", `ARC-016` "
                lines[index] = "|".join(cells)
                break
        else:  # pragma: no cover - the stage 1 row must exist
            pytest.fail("stage 1 row not found in section 3")
        gates.write_text("\n".join(lines) + "\n", encoding="utf-8")

        result = run_check(preconditions.ObligationCompletenessCheck(), repo_copy)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert "later than the stage 1 section 3 assigns it" in rendered

    def test_an_implemented_row_backed_only_by_an_inert_check_fails_pre_004(
        self, repo_copy: Path
    ) -> None:
        """`AGENTS.md` §5's prohibition in registry form: written down recorded as operational.

        `ARC-012` is written, wired at stage 2 and reports `INERT`, because the business schema that
        its resource registry ranges over does not exist. Recording it IMPLEMENTED is the single-word
        edit that turns "the class exists" into "the obligation is discharged", and the finding must
        name the inert check rather than merely contradict the row. `ARC-017` and `ARC-018` carried
        this demonstration until the platform-core migrations made them report verdicts, which is the
        regression this row exists to catch.
        """
        clear_business_artifacts(repo_copy)
        self._rewrite(repo_copy, "`ARC-012`", state="IMPLEMENTED", prerequisite="—")

        result = run_check(preconditions.ObligationCompletenessCheck(), repo_copy)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert "ARC-012 is recorded IMPLEMENTED and nothing discharges it" in rendered
        assert "ARC-012 declares it and reports INERT, which is not a verdict" in rendered

    def test_a_deferral_with_no_prerequisite_fails_pre_004(self, repo_copy: Path) -> None:
        """A deferral with nothing to re-test is an exemption, whatever the column says.

        `ARC-012` is the business-registry obligation: with no business schema it is legitimately
        deferred, and blanking the prerequisite removes the only thing that could ever re-test it.
        `ARC-013`/`ARC-014`/`ARC-015` are now IMPLEMENTED, so they cannot carry this demonstration; a
        row that is both implemented and prerequisite-free is a different finding (`PRE-004` reports
        the stale deferral instead), and a test that accepted either would not isolate the defect.
        """
        clear_business_artifacts(repo_copy)
        self._rewrite(repo_copy, "`ARC-012`", state="DEFERRED", prerequisite="—")

        result = run_check(preconditions.ObligationCompletenessCheck(), repo_copy)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert "ARC-012 is deferred with no prerequisite" in rendered
        assert "is an exemption" in rendered

    _STAGE_ROWS: ClassVar[tuple[tuple[str, str], ...]] = (
        ("Stage 3 — unit and integration suites", "no-business-unit-suite"),
        ("Stage 4 — isolation and authorization suites", "no-business-tenant-suite"),
        ("Stage 5 — integrity and security suites", "no-business-integrity-suite"),
    )

    @classmethod
    def _defer_stages(cls, repo: Path) -> None:
        """Return the three stage rows to DEFERRED with their own prerequisite keys.

        The live rows read IMPLEMENTED because the real `STG-003`/`004`/`005` checks now occupy the
        stages, so `_judge_stages` skips them. The stage-activation property still needs driving, and
        the state that exercises it is a row that is deferred while its prerequisite holds - so the
        copy is put back into that state deliberately rather than left to the repository's present.
        """
        for obligation, key in cls._STAGE_ROWS:
            cls._rewrite(repo, obligation, state="DEFERRED", prerequisite=f"`{key}`")

    def test_a_domain_package_activates_only_stage_three(
        self, repo_copy: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The three stages are independent in one direction: stage 3 never drags 4 or 5 due.

        A domain package satisfies the stage 3 prerequisite and only that, so the isolation suite is
        not demanded before a schema exists nor the integrity suite before a service does. Stage 3 is
        due on the package alone and the real `STG-003` check occupies it; removing that check leaves
        the due stage a finding, which is what stops a due stage from being a gate in name.
        """
        clear_business_artifacts(repo_copy)
        self._defer_stages(repo_copy)
        domain = repo_copy / "domains" / "organization"
        domain.mkdir(parents=True)
        (domain / "__init__.py").write_text('"""organization."""\n', encoding="utf-8")

        ctx = Context(repo_copy)
        assert Precondition.NO_BUSINESS_UNIT_SUITE.satisfied(ctx) is True
        assert Precondition.NO_BUSINESS_TENANT_SUITE.satisfied(ctx) is False
        assert Precondition.NO_BUSINESS_INTEGRITY_SUITE.satisfied(ctx) is False
        assert Precondition.NO_BUSINESS_SCHEMA.satisfied(ctx) is True

        result = run_check(preconditions.ObligationCompletenessCheck(), repo_copy)
        rendered = " ".join(f.render() for f in result.findings)
        assert "stage 3 is deferred" not in rendered
        assert "stage 4 is deferred" not in rendered
        assert "stage 5 is deferred" not in rendered

        real_checks = pipeline.pipeline_checks()
        monkeypatch.setattr(
            pipeline,
            "pipeline_checks",
            lambda: [check for check in real_checks if check.check_id != "STG-003"],
        )
        without = run_check(preconditions.ObligationCompletenessCheck(), repo_copy)

        assert without.status is Status.FAILED
        absent = " ".join(f.render() for f in without.findings)
        assert "stage 3 is deferred on 'no-business-unit-suite', which now holds" in absent
        assert "a gate in name" in absent
        assert "stage 4 is deferred" not in absent
        assert "stage 5 is deferred" not in absent

    def test_a_business_migration_activates_only_stage_four(
        self, repo_copy: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The second direction: a migration makes stage 4 due without waking stage 3 or stage 5.

        A migration-only domain is the case the old grouped prerequisite got wrong: it must not be
        masked by a missing stage 3, and it must not drag stage 5 due before a service exists. The real
        `STG-004` check occupies the due stage; removing it exposes the gate in name.
        """
        clear_business_artifacts(repo_copy)
        self._defer_stages(repo_copy)
        directory = repo_copy / "domains" / "organization" / "migrations"
        directory.mkdir(parents=True)
        (directory / "0001_initial.py").write_text("", encoding="utf-8")

        ctx = Context(repo_copy)
        assert Precondition.NO_BUSINESS_UNIT_SUITE.satisfied(ctx) is False
        assert Precondition.NO_BUSINESS_TENANT_SUITE.satisfied(ctx) is True
        assert Precondition.NO_BUSINESS_INTEGRITY_SUITE.satisfied(ctx) is False

        accounted = run_check(preconditions.ObligationCompletenessCheck(), repo_copy)
        rendered = " ".join(f.render() for f in accounted.findings)
        assert "stage 4 is deferred" not in rendered
        assert "stage 3 is deferred" not in rendered
        assert "stage 5 is deferred" not in rendered

        real_checks = pipeline.pipeline_checks()
        monkeypatch.setattr(
            pipeline,
            "pipeline_checks",
            lambda: [check for check in real_checks if check.check_id != "STG-004"],
        )
        without = run_check(preconditions.ObligationCompletenessCheck(), repo_copy)

        assert without.status is Status.FAILED
        absent = " ".join(f.render() for f in without.findings)
        assert "stage 4 is deferred on 'no-business-tenant-suite', which now holds" in absent
        assert "a gate in name" in absent
        assert "stage 3 is deferred" not in absent
        assert "stage 5 is deferred" not in absent

    def test_a_service_module_activates_only_stage_five(
        self, repo_copy: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The third direction: a service makes stage 5 due without waking stages 3 or 4.

        The real `STG-005` check occupies the due stage; removing it exposes the gate in name.
        """
        clear_business_artifacts(repo_copy)
        self._defer_stages(repo_copy)
        domain = repo_copy / "domains" / "organization"
        domain.mkdir(parents=True)
        (domain / "services.py").write_text("", encoding="utf-8")

        ctx = Context(repo_copy)
        assert Precondition.NO_BUSINESS_UNIT_SUITE.satisfied(ctx) is False
        assert Precondition.NO_BUSINESS_TENANT_SUITE.satisfied(ctx) is False
        assert Precondition.NO_BUSINESS_INTEGRITY_SUITE.satisfied(ctx) is True

        accounted = run_check(preconditions.ObligationCompletenessCheck(), repo_copy)
        rendered = " ".join(f.render() for f in accounted.findings)
        assert "stage 5 is deferred" not in rendered
        assert "stage 3 is deferred" not in rendered
        assert "stage 4 is deferred" not in rendered

        real_checks = pipeline.pipeline_checks()
        monkeypatch.setattr(
            pipeline,
            "pipeline_checks",
            lambda: [check for check in real_checks if check.check_id != "STG-005"],
        )
        without = run_check(preconditions.ObligationCompletenessCheck(), repo_copy)

        assert without.status is Status.FAILED
        absent = " ".join(f.render() for f in without.findings)
        assert "stage 5 is deferred on 'no-business-integrity-suite', which now holds" in absent
        assert "a gate in name" in absent
        assert "stage 3 is deferred" not in absent
        assert "stage 4 is deferred" not in absent

    def test_a_stage_four_check_does_not_make_stage_three_due(self, repo_copy: Path) -> None:
        """An implemented later stage must not activate an earlier one that has no artifact.

        The old grouped prerequisite made any one implemented suite check force the other two due.
        Here `STG-004` occupies stage 4 over a migration, and stage 3's prerequisite is still absent,
        so stage 3 must not become a finding.
        """
        clear_business_artifacts(repo_copy)
        self._defer_stages(repo_copy)
        directory = repo_copy / "domains" / "organization" / "migrations"
        directory.mkdir(parents=True)
        (directory / "0001_initial.py").write_text("", encoding="utf-8")

        result = run_check(preconditions.ObligationCompletenessCheck(), repo_copy)

        rendered = " ".join(f.render() for f in result.findings)
        assert "stage 4 is deferred" not in rendered
        assert "stage 3 is deferred" not in rendered
        assert "stage 5 is deferred" not in rendered

    @pytest.mark.parametrize(
        ("columns", "expected"),
        [
            ({"state": "WAIVED"}, "which is not one of DEFERRED, HOST, IMPLEMENTED"),
            ({"prerequisite": "when the team has capacity"}, "is not a Precondition key"),
        ],
    )
    def test_a_row_the_check_cannot_resolve_fails_pre_004(
        self, repo_copy: Path, columns: dict[str, str], expected: str
    ) -> None:
        """An unresolvable row must be a finding rather than a row that is quietly skipped.

        A fourth state is an obligation in no state at all, and a prose prerequisite cannot be
        re-tested - `framework.Precondition` records what a control keyed on phrasing is worth. Both
        edits leave a table that still reads correctly to a human.
        """
        self._rewrite(repo_copy, "`ARC-014`, `ARC-015`", **columns)

        result = run_check(preconditions.ObligationCompletenessCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert expected in " ".join(f.render() for f in result.findings)

    def test_a_row_with_a_dropped_cell_fails_pre_004(self, repo_copy: Path) -> None:
        """A row that cannot be parsed defers nothing and accounts for nothing."""
        lines, index, _ = self._row_index(repo_copy, "`ARC-014`, `ARC-015`")
        cells = [c.strip() for c in lines[index].strip().strip("|").split("|")]
        lines[index] = "| " + " | ".join(cells[:-1]) + " |"
        self._write(repo_copy, lines)

        result = run_check(preconditions.ObligationCompletenessCheck(), repo_copy)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert "registry row has 9 cells against a 10-column header" in rendered

    def test_renaming_a_required_column_fails_pre_004(self, repo_copy: Path) -> None:
        """The table is found by its columns, so renaming one makes the registry unreadable.

        Not a symmetry: with no parseable registry every obligation is unaccounted for, which is worse
        than any single stale row, and the finding has to say so rather than emit eighteen findings
        that all describe the same edit.
        """
        lines, header_index, _ = self._registry(repo_copy)
        lines[header_index] = lines[header_index].replace("| Prerequisite |", "| Prereq |")
        self._write(repo_copy, lines)

        result = run_check(preconditions.ObligationCompletenessCheck(), repo_copy)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert "no table in section 2.1 carries the required columns" in rendered
        assert "worse state than any single stale row" in rendered


class TestBusinessSuiteStages:
    """`STG-003`, `STG-004`, `STG-005`: each stage executes its own evidence.

    The three stage checks do not declare coverage, they run the applicable evidence through the
    project's own test runner and fail the stage when it fails. The demonstrations prove that in both
    directions: a broken test in the evidence a stage owns turns that stage red, a passing run turns it
    green, and one stage's evidence cannot discharge another's. A gate that reported PASS over a
    failing suite would be the "operational because written down" failure `AGENTS.md` section 5 names,
    one stage up from the checks that only cite the tests.
    """

    @staticmethod
    def _stage_three(root: Path, name: str, body: str) -> Path:
        return build_synthetic(
            root / name,
            tests={"tests/organization/test_unit.py": body},
            domain_packages=("organization",),
        )

    @staticmethod
    def _stage_five(root: Path, name: str, body: str) -> Path:
        built = build_synthetic(
            root / name,
            tests={"tests/security/test_sec001.py": body},
        )
        (built / "docs" / "testing" / "SECURITY_TEST_REGISTER.md").write_text(
            textwrap.dedent(
                """\
                # Security Test Register

                | ID | Obligation | Source | Category | Gate |
                |---|---|---|---|---|
                | SEC-001 | A security property asserted by an executable test | ADR-0003 | SEC | Merge |
                """
            ),
            encoding="utf-8",
        )
        (built / "tools" / "ci" / "baseline" / "applicability.json").write_text(
            json.dumps(
                {
                    "capabilities": {
                        "synthetic.security": {
                            "detect": "file",
                            "path": "docs/testing/SECURITY_TEST_REGISTER.md",
                        }
                    },
                    "rules": [
                        {
                            "ids": ["SEC-001"],
                            "when": ["synthetic.security"],
                            "evidence": "tests/security",
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        service = built / "domains" / "organization"
        service.mkdir(parents=True, exist_ok=True)
        (service / "services.py").write_text("", encoding="utf-8")
        return built

    def test_stage_three_fails_when_a_domain_test_is_broken(self, tmp_path: Path) -> None:
        broken = self._stage_three(tmp_path, "broken", "def test_broken():\n    assert False\n")
        result = run_check(suites.UnitIntegrationSuiteCheck(), broken)

        assert result.status is Status.FAILED
        assert "stage 3 unit and integration" in result.summary
        assert "exited" in " ".join(f.render() for f in result.findings)

        clean = self._stage_three(tmp_path, "clean", "def test_ok():\n    assert True\n")
        passing = run_check(suites.UnitIntegrationSuiteCheck(), clean)

        assert passing.status is Status.PASSED, [f.render() for f in passing.findings]

    def test_stage_four_requires_tenant_evidence_not_a_domain_unit_suite(
        self, tmp_path: Path
    ) -> None:
        """The independence direction: a live domain with no `TEN` evidence fails stage 4.

        Stage 3 passes over the domain's own unit suite, and stage 4 still fails because the due
        `TEN-001`..`TEN-003` obligations have no test in `tests/tenancy`. One stage's evidence does not
        satisfy another's.
        """
        root = build_synthetic(
            tmp_path / "independence",
            tests={
                "tests/organization/test_unit.py": "def test_ok():\n    assert True\n",
                "tests/tenancy/test_placeholder.py": '"""Not a registered citation."""\n\n\ndef test_x():\n    assert True\n',
            },
            domain_packages=("organization",),
            business_migrations=True,
        )

        three = run_check(suites.UnitIntegrationSuiteCheck(), root)
        assert three.status is Status.PASSED, [f.render() for f in three.findings]

        four = run_check(suites.IsolationAuthorizationSuiteCheck(), root)
        assert four.status is Status.FAILED
        joined = " ".join(f.render() for f in four.findings)
        assert "no test in 'tests/tenancy' declares it" in joined

    def test_stage_five_fails_when_its_security_evidence_is_broken(self, tmp_path: Path) -> None:
        broken = self._stage_five(
            tmp_path,
            "broken",
            '"""SEC-001 evidence."""\n\n\ndef test_broken():\n    assert False\n',
        )
        result = run_check(suites.IntegritySecuritySuiteCheck(), broken)

        assert result.status is Status.FAILED
        assert "stage 5 integrity and security" in result.summary

        clean = self._stage_five(
            tmp_path,
            "clean",
            '"""SEC-001 evidence."""\n\n\ndef test_ok():\n    assert True\n',
        )
        passing = run_check(suites.IntegritySecuritySuiteCheck(), clean)

        assert passing.status is Status.PASSED, [f.render() for f in passing.findings]


class TestPipelineClaimDrift:
    """`DOC-007`: the check that reads what the documents claim about this pipeline.

    It had no demonstration, and the shape of that gap is the one `CI_GATES.md` section 9.1 already
    records: a control whose own coverage claim was never driven. Six attacks, and the last three are
    the ones the earlier implementations lost to.

        A stale number. The ordinary case, and the reason the check exists.

        A number split by a line wrap. `README.md` carried "46 hostile-change demonstrations" across a
        line break for as long as this check read one line at a time, and reported clean.

        A false universal. "Each with a hostile-change demonstration" was written in `CI_GATES.md`
        while eleven checks had none. No number is wrong in that sentence, because it states no number.

        A section 9 row reading Demonstrated over a check the suite never constructs. Section 9.1 is
        the recorded instance, so the table itself is now parsed rather than believed.

        A universal held against the wrong population. The check once excluded every schema-introspecting
        check from the set a universal ranges over, on the honest reasoning that the suite cannot drive a
        check with no drivable logic. The consequence was that the residual was empty, an empty residual
        makes every universal vacuously true, and "every check is demonstrated" passed while `ARC-017` and
        `ARC-018` had no demonstration. An exemption applied to the wrong quantity disables the control.

        A coverage fraction read as one number instead of two. "23 of the 25 checks are demonstrated"
        states the covered count and the total, and the check read the total as the covered count - then,
        once that was separated, matched the `5` inside `25`. Both produced a finding against a true
        sentence, naming a number not in it, which is how a control loses a reviewer's trust.
    """

    def test_a_stale_check_count_fails_doc_007(self, repo_copy: Path) -> None:
        before = run_check(selfcheck.PipelineClaimCheck(), repo_copy)
        assert before.status is Status.PASSED, [f.render() for f in before.findings]

        target = repo_copy / "docs" / "testing" / "TEST_STRATEGY.md"
        target.write_text(
            target.read_text(encoding="utf-8") + "\n\nThe pipeline runs 3 checks.\n",
            encoding="utf-8",
        )

        after = run_check(selfcheck.PipelineClaimCheck(), repo_copy)

        assert after.status is Status.FAILED
        assert "states 3 checks in the pipeline" in after.findings[0].render()

    def test_a_count_split_across_a_line_wrap_fails_doc_007(self, repo_copy: Path) -> None:
        """The escape that was live in `README.md`. A wrapped document is the normal case here."""
        target = repo_copy / "docs" / "testing" / "TEST_STRATEGY.md"
        target.write_text(
            target.read_text(encoding="utf-8")
            + "\n\nThe suite holds 46\nhostile-change demonstrations covering the controls.\n",
            encoding="utf-8",
        )

        result = run_check(selfcheck.PipelineClaimCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert "states 46 hostile-change demonstrations" in " ".join(
            f.render() for f in result.findings
        )

    def test_a_universal_coverage_claim_is_checked_not_counted(self, repo_copy: Path) -> None:
        """A claim with no number in it, and it was false in this repository.

        The residual is stated in the finding rather than merely asserted, because "state the residual"
        is the only honest way out of the sentence and the check should say so. Every check is now
        demonstrated, so the false universal is manufactured the way a pipeline self-modification would:
        an inert check's demonstration is removed from the copy's suite.
        """
        undemonstrate(repo_copy, "TenantParameterizationCheck")
        target = repo_copy / "docs" / "testing" / "TEST_STRATEGY.md"
        target.write_text(
            target.read_text(encoding="utf-8") + "\n\nEvery check is demonstrated.\n",
            encoding="utf-8",
        )

        result = run_check(selfcheck.PipelineClaimCheck(), repo_copy)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert "claims every control is demonstrated" in rendered
        assert "state the residual" in rendered

    def test_stating_the_rule_is_not_stating_a_claim(self, repo_copy: Path) -> None:
        """`CI_GATES.md` section 9's requirement must stay writable.

        "Every control must be demonstrated" is the rule. A check that could not tell it apart from
        "every control is demonstrated" would make the rule unwritable in the document that sets it,
        and a control that fires on the sentence establishing it does not survive review.
        """
        target = repo_copy / "docs" / "testing" / "TEST_STRATEGY.md"
        target.write_text(
            target.read_text(encoding="utf-8")
            + "\n\nEvery control must be demonstrated before the gates may be called operational.\n"
            + "Until each check is demonstrated, no document may describe them as operational.\n",
            encoding="utf-8",
        )

        result = run_check(selfcheck.PipelineClaimCheck(), repo_copy)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]

    def test_a_universal_over_all_checks_is_not_scoped_to_the_live_ones(
        self, repo_copy: Path
    ) -> None:
        """The escape that made every universal vacuous.

        `DOC-007` reads the population a universal ranges over from the sentence. An earlier
        implementation instead excluded any check declaring a database precondition from the population
        entirely, which left no residual when only inert schema checks were undemonstrated — and a
        universal with no residual can never fail, so the control that exists to refuse "every check is
        demonstrated" accepted it.

        The escape is reproduced by removing an *inert* check's demonstration: it is absent from the
        suite, so a universal over all checks is false, while a universal scoped to the checks that
        report a verdict stays true. Its id must appear in the finding, because a residual stated as a
        count is what lets a reader confirm the claim independently.
        """
        undemonstrate(repo_copy, "TenantParameterizationCheck")
        target = repo_copy / "docs" / "testing" / "TEST_STRATEGY.md"
        target.write_text(
            target.read_text(encoding="utf-8") + "\n\nEvery one of the checks is demonstrated.\n",
            encoding="utf-8",
        )

        result = run_check(selfcheck.PipelineClaimCheck(), repo_copy)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert "claims every control is demonstrated" in rendered
        assert "ARC-012" in rendered

    def test_a_universal_scoped_to_the_live_checks_is_true_and_passes(
        self, repo_copy: Path
    ) -> None:
        """`CI_GATES.md` §2's first row, which is accurate and must stay writable.

        "N checks pass, each with a hostile-change demonstration" ranges over the checks that report a
        verdict, and every one of those is driven. Failing the build on it would be failing the build on
        the truth, and §5.3 records what happens to a control that fires on accurate writing: it gets
        removed. This is the counterpart to the test above - together they fix the population to the
        sentence rather than to the author's convenience.

        The number comes from the pipeline rather than from this file. Writing `21` here made this
        demonstration fail the moment a twenty-sixth check was added, which is the same drift `DOC-007`
        exists to catch, one level up: a hard-coded count in the test that proves counts are checked.

        The inert check whose demonstration is removed makes the scoping load-bearing rather than
        vacuous: an unscoped universal would fail over the same copy (the test above proves it), and this
        one passes because the sentence says "pass". The copy is returned to the pre-organization state
        first, so `ARC-012` is inert again and "the checks that report a verdict" excludes it - which is
        exactly the state its §9 deferral describes.
        """
        clear_business_artifacts(repo_copy)
        undemonstrate(repo_copy, "TenantParameterizationCheck")
        neutralize_coverage_claim(repo_copy)
        defer_section_9_row(repo_copy, "`ARC-011`, `ARC-012`, `ARC-013` fail")
        counts = pipeline_counts(repo_copy)
        target = repo_copy / "docs" / "testing" / "TEST_STRATEGY.md"
        target.write_text(
            target.read_text(encoding="utf-8")
            + f"\n\n{counts['live']} checks pass, each with a hostile-change demonstration.\n",
            encoding="utf-8",
        )

        result = run_check(selfcheck.PipelineClaimCheck(), repo_copy)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]

    @pytest.mark.parametrize(
        "template",
        [
            "Of the {total} checks, {demonstrated} are demonstrated.",
            "{demonstrated} of the {total} checks are demonstrated.",
            "{demonstrated} of the checks are demonstrated, out of {total} checks in the pipeline.",
        ],
    )
    def test_a_true_coverage_fraction_passes(self, repo_copy: Path, template: str) -> None:
        """A fraction states two numbers, and both must be read as the number they are.

        This is how the check failed twice against sentences that were true. First it read the
        denominator as the covered count and reported a claim of coverage the sentence does not make.
        Then, once the two were separated, `NUMBER` matched a digit inside the longer number and
        reported a figure appearing nowhere in the document.

        Both are worse than a miss. A finding a reviewer cannot reproduce by reading the line it names
        teaches the reviewer that this check is noise, and `CI_GATES.md` §5.3 is the record of what
        happens next.
        """
        target = repo_copy / "docs" / "testing" / "TEST_STRATEGY.md"
        target.write_text(
            target.read_text(encoding="utf-8")
            + f"\n\n{template.format(**pipeline_counts(repo_copy))}\n",
            encoding="utf-8",
        )

        result = run_check(selfcheck.PipelineClaimCheck(), repo_copy)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]

    @pytest.mark.parametrize(
        ("template", "wrong", "expected"),
        [
            (
                "Of the {total} checks, {demonstrated} are demonstrated.",
                "total",
                "checks in the pipeline",
            ),
            (
                "{demonstrated} of the {total} checks are demonstrated.",
                "total",
                "checks in the pipeline",
            ),
            (
                "Of the {total} checks, {demonstrated} are demonstrated.",
                "demonstrated",
                "demonstrated checks",
            ),
            (
                "{demonstrated} of the {total} checks are demonstrated.",
                "demonstrated",
                "demonstrated checks",
            ),
        ],
    )
    def test_a_false_coverage_fraction_fails_in_either_half(
        self, repo_copy: Path, template: str, wrong: str, expected: str
    ) -> None:
        """Separating numerator from denominator must not stop either being checked.

        The fix for the false positive above could have been achieved by ignoring fractions entirely,
        and that would have created the gap this test forbids: a document could then misstate the size
        of the pipeline or the extent of its coverage as long as it did so in a fraction. Both halves
        are verified, so the phrasing that reads most like authority carries no exemption.

        Each case inflates one half by four and leaves the other accurate, so the finding it asserts
        can only come from the half under attack. Four rather than one because the covered count is two
        below the total here, and `+1` would have written a number that is briefly true of the other
        quantity.
        """
        counts = pipeline_counts(repo_copy)
        counts[wrong] += 4
        target = repo_copy / "docs" / "testing" / "TEST_STRATEGY.md"
        target.write_text(
            target.read_text(encoding="utf-8") + f"\n\n{template.format(**counts)}\n",
            encoding="utf-8",
        )

        result = run_check(selfcheck.PipelineClaimCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert f"states {counts[wrong]} {expected}" in " ".join(f.render() for f in result.findings)

    def test_a_demonstrated_row_for_an_undriven_check_fails_doc_007(self, repo_copy: Path) -> None:
        """Section 9.1's failure, in table form: a row asserting coverage that does not exist.

        Every check is now demonstrated, so the row's claim is made false by removing `ARC-017`'s
        demonstration from the copy's suite — the hostile edit the check exists to catch.
        """
        undemonstrate(repo_copy, "SchemaPlaneSeparationCheck")
        gates = repo_copy / "docs" / "testing" / "CI_GATES.md"
        gates.write_text(
            gates.read_text(encoding="utf-8")
            + "\n| Introduce a schema regression | `ARC-017` fails | **Demonstrated** |\n",
            encoding="utf-8",
        )

        result = run_check(selfcheck.PipelineClaimCheck(), repo_copy)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert "names ARC-017" in rendered
        assert "never constructs" in rendered

    @pytest.mark.parametrize("check_id", ["PRV-001", "SEC-SCAN"])
    def test_a_check_no_section_9_row_records_fails_doc_007(
        self, repo_copy: Path, check_id: str
    ) -> None:
        """A control the table does not mention at all, which is how `PRV-001` shipped.

        `PRV-001` ran in the pipeline, was driven by twenty-eight demonstrations, and §9's table said
        nothing about it. Every number in every document was correct throughout - they are computed from
        the suite and the pipeline, not typed - and the residual sentence was correct too. The table
        simply omitted the control, and §9 is the artifact a reviewer uses to decide what is covered, so
        an omission there reads as absence no matter what the counts above it say. Numeric accuracy is
        not coverage accuracy, and this is the gap between them.

        Both id shapes are attacked because `SEC-SCAN` is the one check id that is not three letters and
        three digits. A pattern that accounted for the ordinary shape and silently skipped the odd one
        would leave the secret scan - stage 1's credential control - as the one check that could vanish
        from the table unnoticed.
        """
        gates = repo_copy / "docs" / "testing" / "CI_GATES.md"
        kept = [
            line
            for line in gates.read_text(encoding="utf-8").splitlines()
            if not (line.startswith("|") and check_id in line)
        ]
        gates.write_text("\n".join(kept) + "\n", encoding="utf-8")

        result = run_check(selfcheck.PipelineClaimCheck(), repo_copy)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert f"{check_id} runs in the pipeline and no section 9 row records its state" in rendered

    def test_a_deferred_row_accounts_for_a_check_without_claiming_coverage(
        self, repo_copy: Path
    ) -> None:
        """A Deferred row accounts for a check, and that must stay sufficient.

        The two questions §9 asks a row are separate: whether the check is recorded at all, and whether
        a claim of coverage behind it holds. Collapsing them would demand a demonstration for every
        recorded check and leave a **Deferred** row unable to account for anything, which is how a gate
        that cannot yet be driven gets waived whole rather than recorded as deferred.

        Every check is now demonstrated, so the case is manufactured: the copy is returned to the
        pre-organization state, so `ARC-012` is inert again, its demonstration is removed and its §9 row
        is set to Deferred. The table must then report clean — the check is accounted for, and no row
        claims coverage the suite does not provide.
        """
        clear_business_artifacts(repo_copy)
        undemonstrate(repo_copy, "TenantParameterizationCheck")
        neutralize_coverage_claim(repo_copy)
        defer_section_9_row(repo_copy, "`ARC-011`, `ARC-012`, `ARC-013` fail")

        result = run_check(selfcheck.PipelineClaimCheck(), repo_copy)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]
        assert "1 undemonstrated: ARC-012" in result.summary

    def test_a_partly_demonstrated_row_is_held_to_the_same_standard(self, repo_copy: Path) -> None:
        """A hedged claim of coverage is still a claim, so it is verified like the full one.

        §9 uses the phrasing honestly for `CFG-002`, where half the control is in the repository and
        half is host configuration. That makes it the obvious wrapper for an overclaim: a row reading
        **Partly demonstrated as `ARC-017`** asserts a demonstration exists, and a check matching only
        the bare word would have let the hedge through while refusing the plain statement of the same
        falsehood. The claim is made false by removing `ARC-017`'s demonstration from the copy's suite.
        """
        undemonstrate(repo_copy, "SchemaPlaneSeparationCheck")
        gates = repo_copy / "docs" / "testing" / "CI_GATES.md"
        gates.write_text(
            gates.read_text(encoding="utf-8")
            + "\n| Introduce a schema regression | `ARC-017` fails | "
            + "**Partly demonstrated as `ARC-017`, otherwise deferred to host.** |\n",
            encoding="utf-8",
        )

        result = run_check(selfcheck.PipelineClaimCheck(), repo_copy)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert "names ARC-017" in rendered
        assert "never constructs" in rendered

    def test_a_non_literal_parametrization_is_reported_not_guessed(self, tmp_path: Path) -> None:
        """A count this check cannot verify must not read as verified.

        `count_demonstrations` is static, so a parametrize argument built at run time is unknowable.
        Returning a guess would put a number in a document with nothing behind it, which is the exact
        thing this check exists to prevent.
        """
        source = textwrap.dedent(
            """\
            import pytest

            CASES = ["a", "b"]


            @pytest.mark.parametrize("case", CASES)
            def test_something(case):
                assert case
            """
        )
        path = tmp_path / "test_generated.py"
        path.write_text(source, encoding="utf-8")

        total, problems = selfcheck.count_demonstrations(path)

        assert total == 1
        assert problems
        assert "cannot be determined statically" in problems[0]


# ---------------------------------------------------------------------------------------------
# Baseline provenance, against a synthetic ref store
# ---------------------------------------------------------------------------------------------


BASELINE_TAG = "refs/tags/zayclass-pre-code-baseline-v1"

# The recovered anchor introduced when this repository was reconstructed from an exported snapshot on
# 2026-09-11. It is a separate name from the historical tag on purpose: the historical tag object is
# absent here and is not re-created, and the demonstrations below that drive the promoted state name
# the recovered tag so they keep attacking the form this repository will actually hold.
RECOVERED_BASELINE_TAG = "refs/tags/zayclass-recovered-baseline-v1"

# Object ids for the synthetic store. Any 40 hex characters would do - nothing here reads the object
# graph - and they are written as literals so a demonstration never depends on a git binary being
# installed or on this repository's own history.
OID_A = "1f0c2b3a4d5e6f708192a3b4c5d6e7f809a1b2c3"
OID_B = "2a1b0c9d8e7f60514233445566778899aabbccdd"


def write_ref(root: Path, ref: str, value: str) -> None:
    """Create a loose ref, the way git stores one before a `gc`."""
    path = root / ".git" / ref
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value + "\n", encoding="utf-8")


def write_packed_refs(root: Path, entries: dict[str, str]) -> None:
    lines = ["# pack-refs with: peeled fully-peeled sorted "]
    lines += [f"{oid} {ref}" for ref, oid in entries.items()]
    (root / ".git").mkdir(parents=True, exist_ok=True)
    (root / ".git" / "packed-refs").write_text("\n".join(lines) + "\n", encoding="utf-8")


def set_anchor(root: Path, key: str, ref: str) -> None:
    """Rewrite the anchor row of the sign-off record in place.

    The row is found by its first cell rather than by line number, so this keeps working when the
    document is edited - and it edits the real document the real check reads, rather than appending a
    second anchor somewhere convenient. Appending would test a case the check reports separately (two
    anchors are no anchor) instead of the case under attack.

    The first cell, not merely a line containing `Baseline-Ref`: the `B-06` row names both field forms
    in its closure condition, and matching on the substring rewrote that row instead - silently turning
    three demonstrations into tests of a mangled blocker table.
    """
    path = root / "docs" / "architecture" / "14-ACCEPTANCE-CRITERIA.md"
    lines = path.read_text(encoding="utf-8").splitlines()
    for index, line in enumerate(lines):
        if not line.startswith("|"):
            continue
        cells = line.strip().strip("|").split("|")
        if not cells[0].strip().strip("`").startswith("Baseline-Ref"):
            continue
        cells[0] = f" {key}: `{ref}` "
        lines[index] = "|" + "|".join(cells) + "|"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return
    pytest.fail("no baseline anchor row found in the sign-off record")


def set_b06_state(root: Path, state: str) -> None:
    path = root / "docs" / "architecture" / "14-ACCEPTANCE-CRITERIA.md"
    lines = path.read_text(encoding="utf-8").splitlines()
    for index, line in enumerate(lines):
        if line.startswith("| `B-06`"):
            cells = line.strip().strip("|").split("|")
            cells[4] = f" {state} "
            lines[index] = "|" + "|".join(cells) + "|"
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            return
    pytest.fail("no B-06 row found in the sign-off record")


def remove_b06_row(root: Path) -> None:
    path = root / "docs" / "architecture" / "14-ACCEPTANCE-CRITERIA.md"
    lines = path.read_text(encoding="utf-8").splitlines()
    kept = [line for line in lines if not line.startswith("| `B-06`")]
    assert len(kept) == len(lines) - 1, "expected exactly one B-06 row"
    path.write_text("\n".join(kept) + "\n", encoding="utf-8")


def remove_authority(root: Path) -> None:
    """Remove the attribution row, and only that row.

    Matched on the row prefix rather than on the substring anywhere in the line. §7's prose names the
    field while explaining what it is for, so filtering every line containing the words deleted the
    explanation along with the row - a demonstration attacking two things and asserting one, which is
    the imprecision `test_an_absent_anchor_fails_prv_001` records in the other direction.
    """
    path = root / "docs" / "architecture" / "14-ACCEPTANCE-CRITERIA.md"
    lines = path.read_text(encoding="utf-8").splitlines()
    kept = [line for line in lines if not line.startswith("| Baseline-Bootstrap-Authority")]
    assert len(kept) == len(lines) - 1, "expected exactly one Baseline-Bootstrap-Authority row"
    path.write_text("\n".join(kept) + "\n", encoding="utf-8")


def enter_bootstrap(root: Path) -> None:
    """Put a working copy back into the state §7 calls the bootstrap: anchor pending, `B-06` Open.

    Every demonstration below that attacks the bootstrap gate calls this first, and none of them may
    take that precondition from the sign-off record. The record is no longer in it: the anchor was
    promoted to `Baseline-Ref` and `B-06` was Closed on 2026-09-05, and nine demonstrations that had
    silently read their starting state out of the document turned red in that commit. Each was still
    asserting a real finding; none was still attacking the case its name claims.

    That is the numeric failure of `CI_GATES.md` §9.1 in a different currency. A demonstration whose
    precondition is "whatever the document currently says" tests something different every time the
    document moves, and the day it stops testing the hostile change is not the day anybody is told.
    """
    set_anchor(root, "Baseline-Ref-Pending", BASELINE_TAG)
    set_b06_state(root, "**Open, reopened 2026-09-05.** Bootstrap state, restored by this fixture")


def _repo_with_store(
    tmp_path: Path,
    *,
    refs: dict[str, str] | None = None,
    packed: dict[str, str] | None = None,
) -> Path:
    """A working copy of this repository plus a synthetic ref store.

    The real documents, because `PRV-001` reads the real sign-off record and a synthetic stand-in would
    verify the check against a document that does not exist. The ref store is hand-written: loose ref
    files under `.git/`, `packed-refs` in git's own format, and no git binary involved. That mirrors how
    the check reads refs, which it does to avoid `subprocess` in a gate - so a demonstration that
    shelled out to `git tag` would be exercising a code path the check does not have.
    """
    root = copy_repo(tmp_path / "repo-with-store")
    (root / ".git").mkdir()
    for ref, value in (refs or {}).items():
        write_ref(root, ref, value)
    if packed:
        write_packed_refs(root, packed)
    return root


class TestBaselineProvenance:
    """`PRV-001`: the anchor a signed approval rests on, and the check `DOC-007` named as the residual.

    The defect this drives against is not hypothetical and was not found by a check. §7 of
    `14-ACCEPTANCE-CRITERIA.md` recorded the architecture baseline against
    `architecture/2026-09-03-baseline`, no ref of that name has ever existed in this repository, and
    `B-06` was recorded **Closed** on it. `DOC-004` resolves document citations; a git ref is a
    different resolver and nothing resolved it.

    The attacks fall into four groups, and the grouping is the argument for the check's shape. No count
    of them is stated: this class grew as the check did, and a number here is a claim nothing parses.

    The anchor is not a resolvable immutable ref. A `Baseline-Ref` naming a tag that does not exist -
    the recorded defect, restated as a test. A short name, which git resolves through a search order
    that depends on what else exists. A branch, which is a pointer meant to move. A ref name git itself
    would refuse.

    The bootstrap does not hold. `Baseline-Ref-Pending` is admissible only while `B-06` is Open, no
    anchor resolves anywhere, and the authorisation is recorded. Each is attacked separately, because
    "the bootstrap is not authorised" sends an agent looking for a switch while "B-06 is recorded
    Closed, so the bootstrap has ended" says what was actually done. Deleting the `B-06` row is driven
    too: an unreadable state must be refused exactly as a Closed one is, or deletion becomes the way
    through.

    The record and the store disagree. A pending field whose tag now exists - the direction that would
    otherwise rot silently, since nothing else would ever ask for the promotion. `B-06` Closed with the
    field still pending. And a tag shadowed by a branch of the same short name, where git's tie-break
    would decide what the approval means.

    The store itself is unusual or broken. A dangling ref file, a symbolic-ref cycle, and `.git` held as
    a `gitdir:` pointer file the way a worktree or submodule checkout holds it. The last is the one that
    matters most in practice: a check that only understood the directory form would report every ref as
    missing in a worktree, so `Baseline-Ref` could never be promoted from one, and a control whose
    verdict depends on how the repository was checked out carries a location-shaped exemption.

    Every case runs against a synthetic ref store built in a temporary directory: loose ref files and
    `packed-refs` written by hand, no git binary in the loop. That is not a shortcut. The check reads
    ref storage directly precisely so it needs no `subprocess` in a gate, and a demonstration that
    shelled out to `git tag` would be testing something the check does not do.

    What is deliberately *not* asserted anywhere here: that the tag points at `HEAD`. The promotion of
    the pending field is a commit made after the tagged commit, so a check demanding `tag == HEAD`
    would be unsatisfiable in exactly the commit that closes the bootstrap. A test written to that
    expectation would have forced the check into a rule that can only be satisfied by moving the tag,
    which is rewriting what was approved.

    Every case states the anchor state it attacks, and none of them reads it out of the sign-off
    record. `enter_bootstrap` exists for that reason and its docstring records what happened when nine
    of these did read it: the baseline was tagged, `B-06` closed, the anchor promoted, and nine
    demonstrations quietly stopped attacking the case their names claim.
    """

    def test_the_unmodified_repository_passes(self, tmp_path: Path) -> None:
        """The clean-run half, in the promoted state, with its precondition stated here.

        The state is set explicitly rather than read from the sign-off record. The record moved back
        into the bootstrap on 2026-09-11, when this repository was reconstructed without its original
        git objects, and a clean-run demonstration that took its state from the document would have
        stopped testing the promoted form the moment the document moved. The synthetic store holds the
        recovered anchor the promoted field names, so the pass is a pass on the form that must resolve.
        """
        root = _repo_with_store(tmp_path, refs={RECOVERED_BASELINE_TAG: OID_A})
        set_anchor(root, "Baseline-Ref", RECOVERED_BASELINE_TAG)
        set_b06_state(root, "**Closed 2026-09-11.**")

        result = run_check(provenance.BaselineProvenanceCheck(), root)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]
        assert f"resolved: {RECOVERED_BASELINE_TAG} -> {OID_A[:12]}" in result.summary

    def test_the_bootstrap_state_passes_while_all_three_conditions_hold(
        self, repo_copy: Path
    ) -> None:
        """The other clean run, and the state the baseline commit was made from.

        Kept as its own case now that the repository has left the bootstrap. Without it the admissible
        pending state would have no demonstration at all, and the four cases below asserting that the
        gate *refuses* a pending anchor would be unopposed - a gate demonstrated only by its refusals
        is indistinguishable from one that refuses everything, which is the point
        `test_a_promoted_anchor_that_resolves_passes` makes about the promoted form.

        `repo_copy` has no `.git`, so no ref resolves, which is the second bootstrap condition holding
        rather than an accident of the fixture.
        """
        enter_bootstrap(repo_copy)

        result = run_check(provenance.BaselineProvenanceCheck(), repo_copy)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]
        assert "pending under authorised bootstrap" in result.summary
        assert "B-06 is Open" in result.summary
        assert "no anchor in this repository resolves" in result.summary
        assert "authorised by Founder" in result.summary

    def test_a_required_anchor_that_does_not_resolve_fails_prv_001(self, tmp_path: Path) -> None:
        """The recorded defect, restated exactly: `B-06` Closed over an anchor that resolves to nothing.

        Run against a working ref store holding a different tag, not against a copy with no `.git`. The
        distinction is the whole finding. "No git metadata here" is a statement about the checkout; "the
        store is readable and this tag is not in it" is the defect §7 had, and only the second is what a
        reviewer would have needed to see in 2026-09-03.

        Two findings are asserted because the defect was two things at once, and the second is the one
        that made it more than a typo: the row requiring an anchor was recorded Closed on it.
        """
        root = _repo_with_store(tmp_path, refs={"refs/tags/some-unrelated-tag": OID_B})
        set_anchor(root, "Baseline-Ref", BASELINE_TAG)
        set_b06_state(root, "**Closed 2026-09-03.**")

        result = run_check(provenance.BaselineProvenanceCheck(), root)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert "Baseline-Ref does not resolve" in rendered
        assert "does not exist in this repository" in rendered
        assert "reads as provenance and is not" in rendered
        assert "the commit is the one requirement a check can verify" in rendered

    @pytest.mark.parametrize(
        ("ref", "expected"),
        [
            ("architecture/2026-09-03-baseline", "is not fully qualified"),
            ("zayclass-pre-code-baseline-v1", "is not fully qualified"),
            ("refs/heads/main", "is a branch"),
            ("refs/remotes/origin/main", "is neither a tag nor a branch"),
            ("refs/tags/baseline v1", "a control character, a space"),
            ("refs/tags/baseline..v1", "'..'"),
            ("refs/tags/baseline.lock", "'.lock'"),
            ("refs/tags/.hidden", "starting with '.'"),
            ("", "records nothing"),
        ],
    )
    def test_a_malformed_or_mutable_anchor_fails_prv_001(
        self, repo_copy: Path, ref: str, expected: str
    ) -> None:
        """Nine shapes, and the first is the literal string this repository had.

        A branch and a short name are the two that read as provenance without being it, so they are
        refused by name rather than by a generic "malformed" verdict - a message that sends the reader
        to git's manual for a rule this project has already decided is a message that gets ignored.

        `B-06` is put back to Open first so each case yields exactly the one finding it attacks. Left
        Closed - which is what the record now says - every one of these would also report "B-06 is
        Closed and no anchor resolves", true but not the subject, and a demonstration that passes on a
        finding it did not aim at is one that keeps passing after the aimed-at clause is deleted.
        """
        enter_bootstrap(repo_copy)
        set_anchor(repo_copy, "Baseline-Ref", ref)

        result = run_check(provenance.BaselineProvenanceCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert len(result.findings) == 1, [f.render() for f in result.findings]
        assert expected in " ".join(f.render() for f in result.findings)

    def test_a_pending_anchor_whose_tag_exists_fails_prv_001(self, tmp_path: Path) -> None:
        """The direction that would otherwise rot silently, and the one that fired for real.

        Once the tag exists the pending field is a false statement about the present, and nothing else
        in the pipeline would ever ask for the promotion. This is what makes the promotion the one step
        the build demands rather than the one step nobody notices - and on 2026-09-05 it is what the
        build did: step 4 of §7's sequence went red the moment the tag was created, and the field was
        promoted rather than the check widened.
        """
        root = _repo_with_store(tmp_path, refs={BASELINE_TAG: OID_A})
        enter_bootstrap(root)

        result = run_check(provenance.BaselineProvenanceCheck(), root)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert "which now resolves to" in rendered
        assert "promote it to Baseline-Ref" in rendered

    def test_a_promoted_anchor_that_resolves_passes(self, tmp_path: Path) -> None:
        """Step 5 of §7's sequence, and it must pass or the bootstrap can never be closed.

        Deliberately paired with the test above: the same store, the same tag, and the opposite verdict
        depending only on which form the field is in. A check that failed both would leave no way out
        of the pending state, and a control with no satisfiable exit gets removed.
        """
        root = _repo_with_store(tmp_path, refs={BASELINE_TAG: OID_A})
        set_anchor(root, "Baseline-Ref", BASELINE_TAG)
        set_b06_state(root, "**Closed 2026-09-05.**")

        result = run_check(provenance.BaselineProvenanceCheck(), root)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]
        assert f"{BASELINE_TAG} -> {OID_A[:12]}" in result.summary

    def test_a_packed_ref_resolves_as_readily_as_a_loose_one(self, tmp_path: Path) -> None:
        """After a `gc` the tag lives in `packed-refs`, and a check that read only loose files would
        report a real tag as missing - then accept the pending field over an established baseline."""
        root = _repo_with_store(tmp_path, packed={BASELINE_TAG: OID_A})
        set_anchor(root, "Baseline-Ref", BASELINE_TAG)
        set_b06_state(root, "**Closed 2026-09-05.**")

        result = run_check(provenance.BaselineProvenanceCheck(), root)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]

    def test_a_ref_defined_twice_with_different_ids_fails_prv_001(self, tmp_path: Path) -> None:
        """git prefers the loose file. A repository where the two layers disagree is one where the
        anchor's meaning depends on which layer the reader asked, which is not provenance."""
        root = _repo_with_store(tmp_path, refs={BASELINE_TAG: OID_A}, packed={BASELINE_TAG: OID_B})
        set_anchor(root, "Baseline-Ref", BASELINE_TAG)

        result = run_check(provenance.BaselineProvenanceCheck(), root)

        assert result.status is Status.FAILED
        assert "is defined twice and the two disagree" in " ".join(
            f.render() for f in result.findings
        )

    def test_a_branch_shadowing_the_tag_fails_prv_001(self, tmp_path: Path) -> None:
        """The tag resolves, so nothing is missing - and the short name is now ambiguous.

        `git rev-parse` has a documented tie-break for this, and a tie-break is not a provenance
        decision. The finding names the branch, because the fix is to delete the branch rather than to
        edit the approval.
        """
        root = _repo_with_store(
            tmp_path,
            refs={
                BASELINE_TAG: OID_A,
                "refs/heads/zayclass-pre-code-baseline-v1": OID_B,
            },
        )
        set_anchor(root, "Baseline-Ref", BASELINE_TAG)

        result = run_check(provenance.BaselineProvenanceCheck(), root)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert "also exists" in rendered
        assert "git's tie-break is not a provenance decision" in rendered

    def test_b06_closed_over_a_pending_anchor_fails_prv_001(self, repo_copy: Path) -> None:
        """The founder instruction, as configuration: do not close it because the name appears in prose.

        Two findings, and both are the point. The bootstrap has ended, so the pending field is no longer
        admissible; and `B-06`'s row requires a commit, which is the one of its three requirements a
        check can verify.

        This is the shortcut that was available on 2026-09-05 and refused. `B-06`'s closure condition
        named three things; had this case not been driven, closing the row while the field still read
        `Baseline-Ref-Pending` would have satisfied a reader and nothing else.
        """
        enter_bootstrap(repo_copy)
        set_b06_state(repo_copy, "**Closed 2026-09-05.**")

        result = run_check(provenance.BaselineProvenanceCheck(), repo_copy)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert "A tag name in prose is not a tag" in rendered
        assert "no baseline anchor resolves" in rendered

    def test_a_pending_anchor_beside_a_resolving_one_fails_prv_001(self, tmp_path: Path) -> None:
        """The load-bearing bootstrap condition, and the only one an agent cannot satisfy by writing.

        A resolving anchor means a baseline exists. A pending field beside it is not a bootstrap, it is
        a second baseline being introduced - and keeping the pending form admissible from here would
        require deleting the tag from the ref store, which is a destructive act against the object
        store rather than an edit to prose.

        The resolving anchor is placed in a document other than the sign-off record on purpose: the
        condition asks whether a baseline exists anywhere, so scoping it to the sign-off record would
        leave exactly this arrangement admissible.
        """
        root = _repo_with_store(tmp_path, refs={"refs/tags/established-baseline": OID_A})
        enter_bootstrap(root)
        target = root / "docs" / "testing" / "TEST_STRATEGY.md"
        target.write_text(
            target.read_text(encoding="utf-8")
            + "\n\n| Anchor | Value |\n|---|---|\n"
            + "| Baseline-Ref: `refs/tags/established-baseline` | an earlier baseline |\n",
            encoding="utf-8",
        )

        result = run_check(provenance.BaselineProvenanceCheck(), root)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert "outside the authorised bootstrap" in rendered
        assert "second baseline rather than a bootstrap" in rendered

    def test_an_unrecorded_bootstrap_authority_fails_prv_001(self, repo_copy: Path) -> None:
        """Attribution, and the finding says so rather than overclaiming.

        An agent with commit access can write a name and a date, so this field prevents nothing. What
        it buys is that a pending anchor asserted on an agent's own initiative is a visible line in a
        diff. A check that described this as access control would be earning trust it has not got, so
        the message states the limit.
        """
        enter_bootstrap(repo_copy)
        remove_authority(repo_copy)

        result = run_check(provenance.BaselineProvenanceCheck(), repo_copy)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert "no Baseline-Bootstrap-Authority field" in rendered
        assert "attribution, not access control" in rendered

    def test_deleting_the_b06_row_does_not_widen_the_bootstrap(self, repo_copy: Path) -> None:
        """The obvious way through, if the condition were "B-06 is not Closed".

        It is written as "B-06 is recorded Open", so a row that cannot be read fails the condition
        exactly as a Closed one does. Deleting the row that requires an anchor is not a way to keep the
        anchor provisional forever.
        """
        enter_bootstrap(repo_copy)
        remove_b06_row(repo_copy)

        result = run_check(provenance.BaselineProvenanceCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert "no B-06 row" in " ".join(f.render() for f in result.findings)

    def test_a_reworded_b06_state_does_not_widen_the_bootstrap(self, repo_copy: Path) -> None:
        """An unparseable state is refused for the same reason a missing one is."""
        enter_bootstrap(repo_copy)
        set_b06_state(repo_copy, "In progress, anchor pending")

        result = run_check(provenance.BaselineProvenanceCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert "not Open" in " ".join(f.render() for f in result.findings)

    def test_two_anchors_in_the_sign_off_record_fails_prv_001(self, repo_copy: Path) -> None:
        """Two anchors are no anchor: a reader cannot tell which state was approved."""
        path = repo_copy / "docs" / "architecture" / "14-ACCEPTANCE-CRITERIA.md"
        path.write_text(
            path.read_text(encoding="utf-8")
            + "\n| Baseline-Ref-Pending: `refs/tags/another-baseline` | a second anchor |\n",
            encoding="utf-8",
        )

        result = run_check(provenance.BaselineProvenanceCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert "more than one baseline anchor" in " ".join(f.render() for f in result.findings)

    def test_an_absent_anchor_fails_prv_001(self, repo_copy: Path) -> None:
        """A signed approval with no anchor at all. The state before this check existed.

        Only the anchor row is removed. Filtering every line containing `Baseline-Ref` also deletes the
        `B-06` row, which names both field forms in its closure condition, and the demonstration would
        then be attacking two things and asserting one - the imprecision that makes a green result
        uninformative.
        """
        path = repo_copy / "docs" / "architecture" / "14-ACCEPTANCE-CRITERIA.md"
        kept = [
            line
            for line in path.read_text(encoding="utf-8").splitlines()
            if not line.startswith("| Baseline-Ref")
        ]
        path.write_text("\n".join(kept) + "\n", encoding="utf-8")

        result = run_check(provenance.BaselineProvenanceCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert "cites no baseline anchor" in " ".join(f.render() for f in result.findings)

    def test_a_ref_cited_in_prose_is_not_an_anchor(self, tmp_path: Path) -> None:
        """The false ref must stay quotable, or recording the defect becomes impossible.

        `13-CONTRADICTIONS-AND-ASSUMPTIONS.md` names `architecture/2026-09-03-baseline` as the ref that
        was found to be false. A check that turned every historical mention into a required ref would
        fail the build on accurate writing, and §5.3 records what happens to such a control: it gets
        removed. So the field is canonical and prose is never scanned.

        Run against a store holding the real baseline tag, because the assertion is PASS and the
        promoted anchor must resolve for that to mean anything. Against a copy with no ref store this
        would have gone green on a repository where the anchor was broken, which is a demonstration
        asserting the opposite of what it claims.
        """
        root = _repo_with_store(tmp_path, refs={RECOVERED_BASELINE_TAG: OID_A})
        set_anchor(root, "Baseline-Ref", RECOVERED_BASELINE_TAG)
        set_b06_state(root, "**Closed 2026-09-11.**")
        target = root / "docs" / "testing" / "TEST_STRATEGY.md"
        target.write_text(
            target.read_text(encoding="utf-8")
            + "\n\nThe anchor once read `architecture/2026-09-03-baseline`, and refs/tags/nonexistent\n"
            + "was never created either. Neither is a provenance field.\n",
            encoding="utf-8",
        )

        result = run_check(provenance.BaselineProvenanceCheck(), root)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]

    def test_a_dangling_ref_file_is_not_a_bootstrap(self, tmp_path: Path) -> None:
        """The name is occupied and does not resolve.

        Without this the pending field would stay admissible while a ref of that name sat in the store
        holding something that is not an object id - a corrupt store reported as "no tag yet".
        """
        root = _repo_with_store(tmp_path, refs={BASELINE_TAG: "not-an-object-id"})
        enter_bootstrap(root)

        result = run_check(provenance.BaselineProvenanceCheck(), root)

        assert result.status is Status.FAILED
        rendered = " ".join(f.render() for f in result.findings)
        assert "a ref of that name exists but does not resolve" in rendered

    def test_a_symbolic_ref_cycle_is_reported_as_corruption(self, tmp_path: Path) -> None:
        """A cycle is a corrupt store, not a missing tag, and the difference decides what a reviewer
        goes and checks: the tag, or the repository."""
        root = _repo_with_store(
            tmp_path,
            refs={
                BASELINE_TAG: "ref: refs/tags/loop-b",
                "refs/tags/loop-b": f"ref: {BASELINE_TAG}",
            },
        )
        set_anchor(root, "Baseline-Ref", BASELINE_TAG)

        result = run_check(provenance.BaselineProvenanceCheck(), root)

        assert result.status is Status.FAILED
        assert "the store is corrupt" in " ".join(f.render() for f in result.findings)

    def test_a_gitdir_file_is_followed(self, tmp_path: Path) -> None:
        """A worktree or submodule checkout holds `.git` as a file, not a directory.

        A check that only handled the directory form would report every ref as missing in a worktree,
        which means `Baseline-Ref` could never be promoted from one - and a control whose verdict
        depends on how the repository was checked out is a control with a location-shaped exemption.
        """
        root = _repo_with_store(tmp_path, refs={BASELINE_TAG: OID_A})
        real = root / ".git"
        moved = tmp_path / "actual-git-dir"
        shutil.move(str(real), str(moved))
        real.write_text(f"gitdir: {moved}\n", encoding="utf-8")
        set_anchor(root, "Baseline-Ref", BASELINE_TAG)
        set_b06_state(root, "**Closed 2026-09-05.**")

        result = run_check(provenance.BaselineProvenanceCheck(), root)

        assert result.status is Status.PASSED, [f.render() for f in result.findings]

    def test_a_missing_sign_off_document_fails_prv_001(self, repo_copy: Path) -> None:
        """Deleting the record is not a way to have no anchor problem."""
        path = repo_copy / "docs" / "architecture" / "14-ACCEPTANCE-CRITERIA.md"
        path.rename(path.with_suffix(".md.moved"))

        result = run_check(provenance.BaselineProvenanceCheck(), repo_copy)

        assert result.status is Status.FAILED
        assert "sign-off record missing" in result.summary
