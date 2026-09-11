"""Traceability checks: `ARC-014`, `ARC-015`, the schema checks `ARC-017` and `ARC-018`, and the
migration-safety check `MIG-001`.

Every check here reports a verdict over an artifact that exists in this repository: `ARC-014` and
`ARC-015` resolve the protected `tests/` tree, `ARC-017` and `ARC-018` introspect the migration-built
schema through `tools/ci/schema_state.py`, and `MIG-001` reads the migration modules themselves. None
of them is inert today, and none can report `PASS` over an absent artifact: the `NO_*` precondition a
check still declares is what `checks/preconditions.py` re-tests, and a check that stayed inert once its
artifact arrived is the failure `PRE-001` exists to catch.
"""

from __future__ import annotations

import ast
import re
from typing import ClassVar

from ..framework import Check, CheckResult, Context, Finding, Precondition

REGISTER_ID = re.compile(r"\b((?:TEN|PRM|INT|SEC|ARC)-\d{3})\b")
CLAUSE_ID = re.compile(r"\b((?:TEN|PRM|INT|SEC)-\d{3})\.([a-z][a-z0-9_]*)\b")

SKIP_MARKERS = (
    "@pytest.mark.skip",
    "@pytest.mark.skipif",
    "@pytest.mark.xfail",
    "pytest.skip(",
    "pytest.xfail(",
    "unittest.skip",
    "@skip",
    "@expectedFailure",
)

PROTECTED_TEST_DIRS = (
    "tests/security",
    "tests/tenancy",
    "tests/authorization",
    "tests/integrity",
)


def ids_declared_in(source: str) -> set[str]:
    """Register ids a test module declares.

    Accepts the id anywhere in the file - in a marker, a docstring, or the test name. Being liberal
    here is correct: the obligation `ARC-015` states is that a security test is *accountable to a
    document*, and any unambiguous citation achieves that. Prescribing one syntax would reject
    reasonable code and teach contributors that the traceability check is an obstacle.

    A clause citation (``PRM-059.revoked_or_expired_session_rejected``) also yields its base id, so a
    compound obligation still counts as cited by the test.
    """
    return set(REGISTER_ID.findall(source))


def clauses_declared_in(source: str) -> set[tuple[str, str]]:
    """Clause-qualified citations, as ``(obligation_id, clause_label)`` pairs.

    A compound row has more than one security property and they come due at different times. The
    bare id cannot say which clause a test covers, so a compound clause must be cited in full; this
    is what stops one tested clause from making an untested sibling clause green.
    """
    return {(match.group(1), match.group(2)) for match in CLAUSE_ID.finditer(source)}


def skip_markers_in(source: str) -> list[str]:
    """Skip, xfail and conditional-exclusion markers present in a source file.

    `CI_GATES.md` section 4: a skipped test is green, so `ARC-014` treats any of these on a
    registered test as a failure of that id rather than a passing test with a caveat.
    """
    return [marker for marker in SKIP_MARKERS if marker in source]


class RegisterCompletenessCheck(Check):
    """ARC-014: every register id resolves to a test that exists and is not skipped."""

    check_id = "ARC-014"
    title = "Every register id resolves to a live test"
    stage = 6
    register_ids = ("ARC-014",)
    implements = ("ARC-014",)
    spec_ref = "TEST_STRATEGY.md section 12; CI_GATES.md section 4"
    inert_preconditions = (Precondition.NO_TESTS,)

    def run(self, ctx: Context) -> CheckResult:
        from ..applicability import (
            ApplicabilityError,
            ClauseRule,
            applicable_clauses,
            load_map,
            present_capabilities,
        )
        from .registers import all_rows

        rows = [row for row in all_rows(ctx) if row.id.startswith(("TEN-", "PRM-", "INT-", "SEC-"))]
        if not ctx.test_dirs():
            return self.inert(
                f"{len(rows)} register ids parsed; none can be resolved because no protected "
                "test directory exists. Reported INERT rather than PASS: this check has looked "
                "for nothing and found nothing missing, which is not evidence of coverage",
                precondition=Precondition.NO_TESTS,
                detail="no tests/ subdirectory exists; B-08 open",
            )
        try:
            loaded = load_map(ctx)
            present = present_capabilities(ctx, loaded)
            due: dict[str, list[ClauseRule]] = {
                row.id: applicable_clauses(row.id, loaded, present) for row in rows
            }
        except ApplicabilityError as exc:
            return self.fail(
                "applicability map unusable, so which clauses are due cannot be decided",
                exc.findings,
            )

        declared_tokens: dict[str, list[str]] = {}
        skipped_tokens: dict[str, list[str]] = {}
        declared_clauses: set[tuple[str, str]] = set()
        for path in sorted((ctx.root / "tests").rglob("test_*.py")):
            source = ctx.text(path)
            rel = ctx.rel(path)
            markers = skip_markers_in(source)
            clause_pairs = clauses_declared_in(source)
            declared_clauses.update(clause_pairs)
            tokens = set(ids_declared_in(source))
            tokens.update(f"{rid}.{label}" for rid, label in clause_pairs)
            for token in tokens:
                declared_tokens.setdefault(token, []).append(rel)
                if markers:
                    skipped_tokens.setdefault(token, []).extend(markers)

        known_clauses = {
            (rid, clause.label)
            for rid, rule in loaded.rules.items()
            for clause in rule.clause_rules()
            if clause.label is not None
        }
        findings: list[Finding] = []
        for token_name in sorted(
            f"{rid}.{label}" for rid, label in declared_clauses if (rid, label) not in known_clauses
        ):
            findings.append(
                Finding(
                    f"declares clause {token_name}, which the applicability map does not define; an "
                    "unknown clause token is a citation no obligation can be checked against",
                    declared_tokens[token_name][0],
                )
            )

        due_clauses = 0
        resolved_clauses = 0
        for rid in sorted(due):
            for clause in due[rid]:
                due_clauses += 1
                token = f"{rid}.{clause.label}" if clause.label else rid
                if token not in declared_tokens:
                    findings.append(
                        Finding(
                            f"{token} is due but no test declares it",
                            "tools/ci/baseline/applicability.json",
                        )
                    )
                elif token in skipped_tokens:
                    findings.append(
                        Finding(
                            f"{token} is declared but its test carries "
                            f"{', '.join(sorted(set(skipped_tokens[token])))}; a skipped obligation "
                            "is green and is treated as a failure of the clause",
                            declared_tokens[token][0],
                        )
                    )
                else:
                    resolved_clauses += 1

        if findings:
            return self.fail(f"{len(findings)} unresolved or skipped clause citations", findings)
        due_rows = sum(1 for rid in due if due[rid])
        return self.ok(
            f"{due_clauses} applicable clauses across {due_rows} of {len(rows)} register ids "
            f"resolve to live tests ({resolved_clauses} clauses evidenced); the remaining "
            f"{len(rows) - due_rows} rows are SPECIFIED and not yet due"
        )


class OrphanTestCheck(Check):
    """ARC-015: no test in a protected directory lacks a register id.

    `CI_GATES.md` section 4 states what this prevents, and it is worth restating because the value is
    counter-intuitive: an unregistered test in `tests/tenancy/` is not harmless. It is a test no
    document claims, so deleting it breaks no traceability check, which makes it the safest place in
    the repository to put a control someone intends to remove later.
    """

    check_id = "ARC-015"
    title = "No orphan security tests"
    stage = 6
    register_ids = ("ARC-015",)
    implements = ("ARC-015",)
    spec_ref = "TEST_STRATEGY.md section 12; CI_GATES.md section 4"
    inert_preconditions = (Precondition.NO_TESTS,)

    def run(self, ctx: Context) -> CheckResult:
        from .registers import all_rows

        present = [d for d in PROTECTED_TEST_DIRS if (ctx.root / d).exists()]
        if not present:
            return self.inert(
                "no protected test directory exists, so no test can be an orphan",
                precondition=Precondition.NO_TESTS,
                detail=f"none of {', '.join(PROTECTED_TEST_DIRS)} exists; B-08 open",
            )
        known = {row.id for row in all_rows(ctx)}
        findings: list[Finding] = []
        counted = 0
        for directory in present:
            for path in sorted((ctx.root / directory).rglob("test_*.py")):
                counted += 1
                declared = ids_declared_in(ctx.text(path))
                if not declared:
                    findings.append(
                        Finding(
                            "test in a protected directory declares no register id; it is "
                            "accountable to no document",
                            ctx.rel(path),
                        )
                    )
                    continue
                unknown = declared - known
                if unknown:
                    findings.append(
                        Finding(
                            f"declares {', '.join(sorted(unknown))}, which no register defines",
                            ctx.rel(path),
                        )
                    )
        if findings:
            return self.fail(f"{len(findings)} orphan tests", findings)
        return self.ok(f"{counted} protected tests all carry known register ids")


class SchemaPlaneSeparationCheck(Check):
    """ARC-017: the identity planes are separate in the built schema.

    Added by the `C-16` resolution. The behavioural counterparts `PRM-070` to `PRM-073` prove the
    current code path is correct; this one proves the wrong path is not expressible, which is what
    ADR-0016's Alternatives table chose separate principal types to achieve.

    It reads the schema the migrations build rather than the model definitions, because a hand-written
    migration is where the regression would arrive. `tools/ci/schema_state.py` supplies that schema
    from Django's migration graph, so the check needs no provisioned database; the real-PostgreSQL
    isolation suite covers the raw-SQL row-level-security migrations, which project state cannot see.
    """

    check_id = "ARC-017"
    title = "Identity planes are separate in the schema"
    stage = 7
    register_ids = ("ARC-017", "PRM-070", "PRM-073")
    implements = ("ARC-017",)
    spec_ref = "ADR-0016 section 1; ERD.md section 1.1; CI_GATES.md section 3 stage 7"
    inert_preconditions = (Precondition.NO_MIGRATIONS,)

    def run(self, ctx: Context) -> CheckResult:
        if not ctx.migration_files():
            return self.inert(
                "no migrations exist, so there is no built schema to introspect for plane "
                "separation",
                precondition=Precondition.NO_MIGRATIONS,
                detail="no migration module exists; nothing to introspect",
            )
        from .. import schema_state

        reasons = schema_state.plane_separation_findings(schema_state.project_state())
        if reasons:
            return self.fail(
                f"{len(reasons)} identity-plane separations missing from the built schema",
                [Finding(reason, "platform_core/identity/migrations") for reason in reasons],
            )
        return self.ok(
            "tenant user and platform principal are separate tables, and no platform marker exists on "
            "the tenant user"
        )


class PermissionNamespaceCheck(Check):
    """ARC-018: the permission namespaces are disjoint by database constraint.

    `PRM-071` asserts the same property behaviourally. The distinction is that a database check
    constraint refuses the insert regardless of which code path attempts it, including a data
    migration and a manual fix in production. ADR-0016 section 2 requires the separation; a
    constraint is what makes it hold when the application is not in the loop.
    """

    check_id = "ARC-018"
    title = "Permission namespaces are disjoint and constrained"
    stage = 7
    register_ids = ("ARC-018", "PRM-071")
    implements = ("ARC-018",)
    spec_ref = "ADR-0016 section 2; PERMISSION-MATRIX.md section 14"
    inert_preconditions = (Precondition.NO_MIGRATIONS,)

    def run(self, ctx: Context) -> CheckResult:
        if not ctx.migration_files():
            return self.inert(
                "no migrations exist, so no permission table and no check constraint can be "
                "verified",
                precondition=Precondition.NO_MIGRATIONS,
                detail="no migration module exists; no constraint to verify",
            )
        from .. import schema_state

        reasons = schema_state.namespace_findings(schema_state.project_state())
        if reasons:
            return self.fail(
                f"{len(reasons)} permission-namespace separations missing from the built schema",
                [Finding(reason, "platform_core/authorization/migrations") for reason in reasons],
            )
        return self.ok(
            "tenant and platform permission models are separate tables, and a check constraint "
            "refuses a tenant codename in the platform namespace"
        )


class MigrationSafetyCheck(Check):
    """MIG-001: migrations are reversible, and a destructive operation cites a decision.

    `CI_GATES.md` section 3 gives stage 7 two halves: the two schema obligations above, and "migration
    safety and reversibility". The registry row recorded that the second half becomes due with the
    first migration, and the RLS migration that lands the tenant boundary is that first migration, so
    the check exists now rather than being deferred behind the artifact it would inspect.

    Two properties, and each is a distinct way a migration loses the ability to be undone:

        Reversibility. `RunSQL` without `reverse_sql` and `RunPython` without `reverse_code` leave a
        migration that `migrate` cannot roll back. The row-level-security migration states its reverse
        explicitly; a data migration that forgets one is the ordinary case this refuses.

        Destructive intent. `RemoveField`, `DeleteModel`, `RemoveIndex` and `RemoveConstraint` discard
        schema or data. They are not forbidden - ADR-0017 makes restriction and tombstoning the rule
        because deletion is sometimes correct - but a migration that destroys must cite the decision
        that authorised it, so the justification is reviewable where the destruction is written and a
        later reader can find it. The signal is an `ADR-NNNN` reference in the same module.

    It reads the migration source rather than a database, which is what lets it run in stage 7 without
    a provisioned host and what makes it the static half of the stage. The dynamic half - that the
    policies actually deny a cross-tenant read - is the real-PostgreSQL suite, not this check.
    """

    check_id = "MIG-001"
    title = "Migrations are reversible and destructive operations cite a decision"
    stage = 7
    register_ids = ()
    implements = ("MIG-001",)
    spec_ref = "CI_GATES.md section 3 stage 7; ADR-0017; TEST_STRATEGY.md section 9"
    inert_preconditions = (Precondition.NO_MIGRATIONS,)

    _REVERSIBLE_OPERATIONS: ClassVar[dict[str, str]] = {
        "RunSQL": "reverse_sql",
        "RunPython": "reverse_code",
    }
    _DESTRUCTIVE_OPERATIONS = (
        "RemoveField",
        "DeleteModel",
        "RemoveIndex",
        "RemoveConstraint",
    )
    _ADR_REFERENCE = re.compile(r"\bADR-\d{4}\b")

    @staticmethod
    def _called_name(node: ast.Call) -> str:
        func = node.func
        if isinstance(func, ast.Attribute):
            return func.attr
        if isinstance(func, ast.Name):
            return func.id
        return ""

    def _reverse_keyword(self, node: ast.Call, name: str) -> bool:
        keyword = self._REVERSIBLE_OPERATIONS[name]
        if any(kw.arg == keyword and kw.value is not None for kw in node.keywords):
            return True
        # `RunSQL(sql, reverse_sql)` and `RunPython(code, reverse_code)` accept the reverse as the
        # second positional argument. A call with two or more positional arguments therefore names it,
        # and treating that as reversible keeps the check from failing an accurate migration.
        return len(node.args) >= 2

    def run(self, ctx: Context) -> CheckResult:
        migrations = ctx.migration_files()
        if not migrations:
            return self.inert(
                "no migration exists, so there is no reversibility or destructive operation to "
                "check. The precondition is the migration set, not the schema: a migration that "
                "cannot be rolled back is refused where it is written",
                precondition=Precondition.NO_MIGRATIONS,
                detail="no migration module exists; nothing to inspect",
            )

        findings: list[Finding] = []
        for path in migrations:
            rel = ctx.rel(path)
            text = ctx.text(path)
            try:
                tree = ast.parse(text)
            except SyntaxError:
                continue
            adr_cited = bool(self._ADR_REFERENCE.search(text))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                name = self._called_name(node)
                if name in self._REVERSIBLE_OPERATIONS and not self._reverse_keyword(node, name):
                    findings.append(
                        Finding(
                            f"{name} has no {self._REVERSIBLE_OPERATIONS[name]}; the migration "
                            "cannot be rolled back. State the reverse, or use the explicit no-op if "
                            "there is genuinely nothing to undo",
                            rel,
                            node.lineno,
                        )
                    )
                elif name in self._DESTRUCTIVE_OPERATIONS and not adr_cited:
                    findings.append(
                        Finding(
                            f"{name} destroys schema or data without citing an ADR. Deletion is "
                            "sometimes correct (ADR-0017), but the decision that authorised it must "
                            "be findable from the migration that performs it",
                            rel,
                            node.lineno,
                        )
                    )

        if findings:
            return self.fail(f"{len(findings)} unsafe migration operations", findings)
        return self.ok(
            f"{len(migrations)} migrations are reversible, and every destructive operation cites a "
            "decision"
        )


class NoQuarantineConfigCheck(Check):
    """CFG-001: no retry or quarantine configuration exists for stages 4, 5 and 6.

    `CI_GATES.md` section 5.2 gives this no exceptions, and section 5.2's own commentary predicts it
    is "the one most likely to be argued against under delivery pressure". A check that reads the
    pipeline configuration is what makes the argument have to happen in review rather than in a
    settings panel.

    Runnable today, because the thing it inspects is configuration, and configuration exists as soon
    as this pipeline does.
    """

    check_id = "CFG-001"
    title = "No retry or quarantine on isolation, security or integrity stages"
    stage = 6
    spec_ref = "CI_GATES.md section 5.2; TEST_STRATEGY.md section 8"

    _RETRY_PATTERNS = (
        re.compile(r"(?i)\bretries?\s*[:=]\s*[1-9]"),
        re.compile(r"(?i)\breruns?\s*[:=]\s*[1-9]"),
        re.compile(r"(?i)\bflaky[_-]?retry\b"),
        re.compile(r"(?i)--reruns[= ]\s*[1-9]"),
        re.compile(r"(?i)\bpytest-rerunfailures\b"),
        re.compile(r"(?i)\bquarantine\s*[:=]\s*true"),
    )

    _CONFIG_GLOBS = ("*.yml", "*.yaml", "*.toml", "*.cfg", "*.ini")

    def run(self, ctx: Context) -> CheckResult:
        findings: list[Finding] = []
        scanned = 0
        for pattern in self._CONFIG_GLOBS:
            for path in sorted(ctx.root.rglob(pattern)):
                parts = path.relative_to(ctx.root).parts
                if not {".git", "node_modules", "__pycache__"}.isdisjoint(parts):
                    continue
                scanned += 1
                try:
                    text = ctx.text(path)
                except UnicodeDecodeError:
                    continue
                for number, line in enumerate(text.splitlines(), start=1):
                    if line.lstrip().startswith("#"):
                        continue
                    for retry in self._RETRY_PATTERNS:
                        if retry.search(line):
                            findings.append(
                                Finding(
                                    "retry or quarantine configuration present; stages 4, 5 and 6 "
                                    "get zero retries because a re-run is indistinguishable from a "
                                    "suppression",
                                    ctx.rel(path),
                                    number,
                                )
                            )
        if findings:
            return self.fail(f"{len(findings)} retry configurations", findings)
        return self.ok(f"{scanned} configuration files carry no retry or quarantine directive")


CHECKS: tuple[Check, ...] = (
    RegisterCompletenessCheck(),
    OrphanTestCheck(),
    SchemaPlaneSeparationCheck(),
    PermissionNamespaceCheck(),
    MigrationSafetyCheck(),
    NoQuarantineConfigCheck(),
)
