"""Checks that inspect this pipeline rather than the documents it guards.

Two controls live here, and they answer the same question from opposite ends: is the gate still the gate
it says it is?

`CFG-002` reads the stage 1 declaration in `tools/ci/toolchain.py` and asserts the repository still
matches it - the tools are pinned exactly, they are invoked, their failures propagate, and neither the
SAST rule families nor the type check has been quietly relaxed. `CI_GATES.md` section 5.2 lists "no
pipeline self-modification" as a control and assigns it to code-ownership review, which is a host
setting. This is the part that does not need a host: a diff that weakens stage 1 fails stage 1.

`DOC-007` reads the claims documents make about the size and coverage of this pipeline and asserts they
are true. That sounds like tidiness and is not. `AGENTS.md` section 9 requires that the gates be
described as neither operational nor absent, and every document that draws that line does it with a
number. A number that drifts is how "23 checks run" survives the deletion of four of them, and a
universal - "each control is demonstrated" - is how eleven undemonstrated controls survive being
counted as covered.

Both are deliberately narrow about what they will call a failure, for the reason `CI_GATES.md`
section 5.3 records: a control that fires on ordinary work gets removed.
"""

from __future__ import annotations

import ast
import re
import tomllib
from pathlib import Path
from typing import Any, ClassVar

from ..framework import Check, CheckResult, Context, Finding
from ..toolchain import (
    ALLOWED_SECURITY_SUPPRESSIONS,
    FORBIDDEN_MYPY_SETTINGS,
    REQUIRED_INVOCATIONS,
    REQUIRED_MYPY_SETTINGS,
    REQUIRED_RUFF_FAMILIES,
    STAGE1_REQUIREMENTS,
    STAGE1_TOOLS,
)

SECURITY_RULE_PREFIXES = tuple(family for family, _ in REQUIRED_RUFF_FAMILIES)

# Ways a shell script keeps running after a step failed. `run.sh` propagates failure by wrapping each
# step in `run_step`, which sets `FAILED=1`; every pattern below defeats that while leaving the step
# visible in the log, which is the property that makes them worth naming individually.
FAILURE_SWALLOWING = (
    (re.compile(r"\|\|\s*true\b"), "`|| true` discards the step's exit status"),
    (re.compile(r"\|\|\s*:\s*$"), "`|| :` discards the step's exit status"),
    (re.compile(r"\bset\s+\+e\b"), "`set +e` stops the script exiting on an unchecked failure"),
    (re.compile(r"--exit-zero\b"), "`--exit-zero` makes the tool report success regardless"),
    (re.compile(r"\bcontinue-on-error\b"), "the step is marked advisory rather than required"),
)


def _requirement_pin(entry: str) -> tuple[str, str, str]:
    """Split a requirement string into name, operator and version.

    Returns empty strings for the parts that are absent, so an unpinned entry is representable rather
    than an exception. `CFG-002` needs to report `ruff` and `ruff>=0.6.9` differently, and both differ
    from a malformed line.
    """
    match = re.match(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(==|>=|<=|~=|>|<|!=)?\s*([^\s;]*)", entry)
    if not match:
        return "", "", ""
    name, operator, version = match.groups()
    return name.lower().replace("_", "-"), operator or "", version or ""


class ToolchainConfigCheck(Check):
    """CFG-002: stage 1 runs the tools it claims to, pinned exactly, with nothing relaxed.

    Six obligations sit in the stage 1 row of `CI_GATES.md` section 3: format, lint, type check, secret
    scan, dependency vulnerability scan, SAST. Three of them were prose for as long as that table
    existed. This check is what stops them becoming prose again, and it is written to catch the
    plausible-looking version of each removal rather than the obvious one:

        Dropping a tool from `pyproject.toml` is caught, but so is loosening its pin to a range, which
        leaves a pipeline whose behaviour changes with no diff here (`AGENTS.md` section 8).

        Dropping `ruff check` from `run.sh` is caught, but so is leaving it in place with `|| true`,
        which keeps the step in the log and removes the gate.

        Switching off `mypy` is caught, but so is `strict = true` next to a `disable_error_code`
        entry, which is the same act with a green build and a reassuring setting.

        Removing `S` from the ruff `select` list is caught, and so is a per-file suppression that
        exempts a path from it. Every allowed suppression is listed in `toolchain.py` next to the
        reason it is allowed, so adding one is a reviewable act rather than a line in a config file.

    The last obligation is the one that closes the loop. The check parses the stage 1 row of
    `CI_GATES.md` itself and asserts every requirement named there has something behind it. Deleting a
    tool from the declaration in `toolchain.py` therefore does not silence this check; it makes the
    document's own list unsatisfied.
    """

    check_id = "CFG-002"
    title = "Stage 1 toolchain is declared, pinned, invoked and unrelaxed"
    stage = 6
    spec_ref = "CI_GATES.md section 3 stage 1, section 5.2, section 7; AGENTS.md section 8"

    def _pyproject(self, ctx: Context) -> tuple[dict[str, Any], list[str]]:
        path = ctx.root / "pyproject.toml"
        data: dict[str, Any] = tomllib.loads(ctx.text(path))
        return data, ctx.lines(path)

    def _check_pins(self, entries: list[str], findings: list[Finding]) -> None:
        declared = {tool.package.lower().replace("_", "-"): tool for tool in STAGE1_TOOLS}
        seen: dict[str, str] = {}
        for entry in entries:
            name, operator, version = _requirement_pin(entry)
            if not name:
                findings.append(
                    Finding(f"unparseable dependency entry {entry!r}", "pyproject.toml")
                )
                continue
            seen[name] = version
            if operator != "==":
                findings.append(
                    Finding(
                        f"{entry!r} is not pinned with '=='. AGENTS.md section 8 requires exact pins "
                        "for this toolchain: an open range means the gate's behaviour can change "
                        "with no diff in this repository",
                        "pyproject.toml",
                    )
                )
                continue
            tool = declared.get(name)
            if tool is not None and version != tool.pin:
                findings.append(
                    Finding(
                        f"{name} is pinned {version} here and {tool.pin} in tools/ci/toolchain.py. "
                        "The two must move together; a pipeline that installs a version its own "
                        "declaration does not name is running an unreviewed toolchain",
                        "pyproject.toml",
                    )
                )
        for name, tool in declared.items():
            if name not in seen:
                findings.append(
                    Finding(
                        f"{tool.requirement} is declared in tools/ci/toolchain.py for "
                        f"{tool.obligation} but absent from the ci dependency group",
                        "pyproject.toml",
                    )
                )

    def _check_ruff(self, data: dict[str, Any], findings: list[Finding]) -> None:
        ruff = data.get("tool", {}).get("ruff", {})
        lint = ruff.get("lint", {}) if isinstance(ruff, dict) else {}
        select = [str(code) for code in lint.get("select", [])]
        for family, reason in REQUIRED_RUFF_FAMILIES:
            if family not in select:
                findings.append(
                    Finding(
                        f"ruff rule family {family!r} is not selected. {reason}. Without it "
                        "`ruff check` is a style step and the SAST obligation in the stage 1 row of "
                        "CI_GATES.md section 3 has nothing behind it",
                        "pyproject.toml",
                    )
                )
        for code in (str(c) for c in lint.get("ignore", [])):
            if code.startswith(SECURITY_RULE_PREFIXES):
                findings.append(
                    Finding(
                        f"{code!r} is ignored repository-wide. A security rule switched off globally "
                        "is indistinguishable from one that was never selected",
                        "pyproject.toml",
                    )
                )
        for path, codes in lint.get("per-file-ignores", {}).items():
            allowed = ALLOWED_SECURITY_SUPPRESSIONS.get(str(path), ())
            for code in (str(c) for c in codes):
                if code.startswith(SECURITY_RULE_PREFIXES) and code not in allowed:
                    findings.append(
                        Finding(
                            f"{code!r} is suppressed for {path!r}, which "
                            "tools/ci/toolchain.py does not permit. Add it to "
                            "ALLOWED_SECURITY_SUPPRESSIONS with the reason if it is genuinely "
                            "needed, so the exemption is reviewed where it is granted",
                            "pyproject.toml",
                        )
                    )
        for key in ("exclude", "extend-exclude"):
            if key in ruff:
                findings.append(
                    Finding(
                        f"[tool.ruff] {key!r} exempts paths from lint and SAST. Nothing in this "
                        "repository needs one, and a path excluded here is a path no security rule "
                        "reaches",
                        "pyproject.toml",
                    )
                )

    def _check_mypy(self, data: dict[str, Any], lines: list[str], findings: list[Finding]) -> None:
        mypy = data.get("tool", {}).get("mypy", {})
        for key, expected in REQUIRED_MYPY_SETTINGS:
            if mypy.get(key) != expected:
                findings.append(
                    Finding(
                        f"[tool.mypy] {key} is {mypy.get(key)!r}, expected {expected!r}. The type "
                        "check is a stage 1 obligation of CI_GATES.md section 3",
                        "pyproject.toml",
                    )
                )
        # Scanned as text rather than read from the parsed table, because every one of these defeats
        # the type check from a different table. `ignore_errors` under `[[tool.mypy.overrides]]`
        # leaves `strict = true` sitting in the file looking correct.
        for number, line in enumerate(lines, start=1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            for key, reason in FORBIDDEN_MYPY_SETTINGS:
                if re.match(rf"^{re.escape(key)}\s*=", stripped):
                    findings.append(Finding(f"{key}: {reason}", "pyproject.toml", number))

    def _check_run_sh(self, ctx: Context, findings: list[Finding]) -> None:
        path = ctx.root / "tools" / "ci" / "run.sh"
        if not path.exists():
            findings.append(Finding("the pipeline entry point is absent", "tools/ci/run.sh"))
            return
        lines = ctx.lines(path)
        active = [
            (number, line)
            for number, line in enumerate(lines, start=1)
            if not line.strip().startswith("#")
        ]
        for invocation, obligation in REQUIRED_INVOCATIONS:
            matching = [(number, line) for number, line in active if invocation in line]
            if not matching:
                findings.append(
                    Finding(
                        f"{invocation!r} is not invoked. It discharges {obligation}",
                        "tools/ci/run.sh",
                    )
                )
                continue
            if not any(line.strip().startswith("run_step") for _, line in matching):
                number = matching[0][0]
                findings.append(
                    Finding(
                        f"{invocation!r} is invoked outside run_step, so its exit status does not "
                        "reach FAILED. A step whose failure is not recorded is a step that does not "
                        "gate",
                        "tools/ci/run.sh",
                        number,
                    )
                )
        for number, line in active:
            for pattern, reason in FAILURE_SWALLOWING:
                if pattern.search(line):
                    findings.append(Finding(reason, "tools/ci/run.sh", number))

    def _check_stage1_row(self, ctx: Context, findings: list[Finding]) -> None:
        """Every requirement the stage 1 row names has something behind it.

        This is what makes the declaration in `toolchain.py` non-removable. A check that only read its
        own declaration would go quiet the moment the declaration shrank.
        """
        path = ctx.root / "docs" / "testing" / "CI_GATES.md"
        row: str | None = None
        for line in ctx.lines(path):
            if line.startswith("| 1 |"):
                row = line
                break
        if row is None:
            findings.append(
                Finding(
                    "the stage 1 row of section 3 could not be found, so the obligations this "
                    "check exists to satisfy cannot be read",
                    "docs/testing/CI_GATES.md",
                )
            )
            return
        cells = [c.strip() for c in row.strip().strip("|").split("|")]
        named = [part.strip().lower() for part in cells[1].split(",") if part.strip()]
        evidence = {phrase.lower(): token for phrase, token in STAGE1_REQUIREMENTS}
        invocations = {invocation for invocation, _ in REQUIRED_INVOCATIONS}
        check_ids = {check.check_id for check in _pipeline_checks()}
        for phrase in named:
            token = evidence.get(phrase)
            if token is None:
                findings.append(
                    Finding(
                        f"stage 1 names {phrase!r}, which tools/ci/toolchain.py does not map to any "
                        "tool or check. Either the pipeline does not do it, or the mapping was not "
                        "updated when it started to",
                        "docs/testing/CI_GATES.md",
                    )
                )
                continue
            if token not in invocations and token not in check_ids:
                findings.append(
                    Finding(
                        f"stage 1 names {phrase!r}, mapped to {token!r}, which is neither invoked by "
                        "run.sh nor a check in this pipeline",
                        "docs/testing/CI_GATES.md",
                    )
                )

    def run(self, ctx: Context) -> CheckResult:
        findings: list[Finding] = []
        data, lines = self._pyproject(ctx)
        groups = data.get("dependency-groups", {})
        entries = [str(e) for e in groups.get("ci", [])] if isinstance(groups, dict) else []
        if not entries:
            findings.append(
                Finding(
                    "the ci dependency group is empty or absent; stage 1 has no declared toolchain",
                    "pyproject.toml",
                )
            )
        self._check_pins(entries, findings)
        self._check_ruff(data, findings)
        self._check_mypy(data, lines, findings)
        self._check_run_sh(ctx, findings)
        self._check_stage1_row(ctx, findings)

        if findings:
            return self.fail(f"{len(findings)} problems with the stage 1 toolchain", findings)
        return self.ok(
            f"{len(STAGE1_TOOLS)} tools pinned exactly, "
            f"{len(REQUIRED_INVOCATIONS)} invocations present and failure-propagating, "
            f"{len(REQUIRED_RUFF_FAMILIES)} SAST families selected, type check strict"
        )


def _pipeline_checks() -> tuple[Check, ...]:
    """Every check a full run reports, `PRE-001` included.

    Imported inside the function because `pipeline` imports this module. By the time either check here
    runs, `pipeline` is already imported, so this is a dictionary lookup rather than a cycle.
    """
    from ..pipeline import pipeline_checks

    return tuple(pipeline_checks())


def demonstrated_check_ids(path: Path, checks: tuple[Check, ...]) -> set[str]:
    """Check ids the hostile-change suite actually drives.

    Read from the suite rather than from a list someone maintains, because a list of which controls are
    demonstrated is exactly the kind of claim that rots into a false reassurance - `CI_GATES.md` §9.1 is
    the recorded instance of it. A check is counted only if the suite constructs it: instantiating the
    real check is what every demonstration in `tools/ci/selftest/` does, and nothing else in that file
    looks like it.

    Matched by class name, so a demonstration cannot claim coverage of a check it never runs, and a
    check that is renamed loses its demonstration credit until the suite is updated.
    """
    by_class = {type(check).__name__: check.check_id for check in checks}
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = (
            func.attr
            if isinstance(func, ast.Attribute)
            else func.id
            if isinstance(func, ast.Name)
            else ""
        )
        if name in by_class:
            found.add(by_class[name])
    return found


def count_demonstrations(path: Path) -> tuple[int, list[str]]:
    """Number of test cases in the hostile-change suite, expanding parametrization.

    Counts cases rather than functions, because that is the number the suite reports and therefore
    the number a document quoting it is quoting. A `parametrize` argument that is not a literal list
    is returned as a problem rather than guessed at: a count this function cannot verify is worse
    than no count, since it would read as verified.
    """
    problems: list[str] = []
    tree = ast.parse(path.read_text(encoding="utf-8"))
    total = 0

    def walk(node: ast.Module | ast.ClassDef) -> None:
        nonlocal total
        for child in node.body:
            if isinstance(child, ast.ClassDef):
                walk(child)
            elif isinstance(child, ast.FunctionDef) and child.name.startswith("test_"):
                cases = 1
                for decorator in child.decorator_list:
                    if not isinstance(decorator, ast.Call):
                        continue
                    if "parametrize" not in ast.unparse(decorator.func):
                        continue
                    values = decorator.args[1] if len(decorator.args) > 1 else None
                    if isinstance(values, ast.List | ast.Tuple):
                        cases *= len(values.elts)
                    else:
                        problems.append(
                            f"{child.name} is parametrized with a non-literal argument, so its case "
                            "count cannot be determined statically"
                        )
                total += cases

    walk(tree)
    return total, problems


WORD_NUMBERS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}
NUMBER = r"\b(\d+|" + "|".join(WORD_NUMBERS) + r")\b"
"""A whole number, never a fragment of one.

The word boundaries are load-bearing rather than tidy. Without the leading one, this pattern matches the
`5` inside `25`, so "23 of the 25 checks are demonstrated" reported a claim of five demonstrated checks -
a finding naming a number that appears nowhere in the sentence, against a sentence that is true. A control
whose failures are not reproducible in the text a reader can see is a control a reviewer learns to ignore.
"""


def _as_int(token: str) -> int:
    return WORD_NUMBERS.get(token.lower(), 0) or int(token)


class PipelineClaimCheck(Check):
    """DOC-007: what a document claims about this pipeline is what the pipeline is.

    `AGENTS.md` section 9 requires the gates to be described as neither operational nor absent, and
    every document that manages that does it with a number: so many checks run, so many pass, so many
    are inert, so many hostile-change demonstrations exist, so many controls are demonstrated. The
    numbers are the load-bearing part of an honest description and the part that rots first. Six
    documents state them; a change that adds a check touches one.

    Five quantities are verified rather than one, because they fail differently. A stale total
    understates the pipeline. A stale pass count is the interesting one: `passed` and `inert` sum to
    the total, so a document that keeps saying "19 pass" after four inert checks were wired to run is
    describing a pipeline whose inert checks are still inert. That is `AGENTS.md` section 5's "never
    mark a control operational because it is written down" in its reverse form, and `PRE-001` catches it
    only in the code.

    Two things beyond arithmetic are verified, and they are the ones that were actually wrong here.

    A universal is a count without a number. "Each control is demonstrated" asserts something stronger
    than any figure and was false in thirteen cases while reading as reassurance, so the universals are
    matched and held to the same standard: the checks the sentence covers must all be driven by the
    suite, or the sentence is a finding.

    Which checks a universal covers is read from the sentence rather than fixed, because the two
    populations in this repository differ and both are written about. "21 checks pass, each with a
    hostile-change demonstration" is true - every check that reports a verdict is driven. "Every check is
    demonstrated" is false, because `ARC-017` and `ARC-018` introspect a built schema and nothing drives
    them. A single population would get one of those two wrong, and getting the first one wrong is worse:
    a check that fails the build on an accurate sentence is a check somebody deletes (`CI_GATES.md`
    section 5.3).

    That replaced an earlier rule that excluded any check declaring `Precondition.NO_DATABASE` from the
    population entirely, on the reasoning that a check with no drivable assertion logic cannot be
    demanded of the suite. The reasoning holds and the consequence did not: it made the residual empty,
    and an empty residual makes every universal unfireable, so the control that exists to refuse "every
    check is demonstrated" would have passed that exact sentence while two checks had no demonstration.
    An honest exemption applied to the wrong quantity is indistinguishable from a disabled check.

    A row of `CI_GATES.md` section 9 that reads **Demonstrated** and names a check id is the same claim
    in table form, and section 9.1 exists because such a row read Demonstrated over a control that was
    not covering this repository. So the rows are parsed and the ids in them are resolved against the
    checks the suite actually constructs. A row that names no check id is not verified by this, which is
    a real limit: the table's own prose is what makes a row auditable, and the alternative - failing
    every row without an id - would force id noise into cells describing whole stages.

    This is `PRE-002` applied to arithmetic, and it inherits that check's hard-won scoping rule: every
    Markdown file is scanned and only documents of record are exempt, because an allowlist of scanned
    files degrades silently as documents are added while an exemption list degrades loudly. `run.sh` is
    scanned too. Its closing note states a count, a shell script is not exempt from being accurate, and
    the alternative is that the pipeline's own terminal output is the one claim nothing checks.

    It is deliberately literal about phrasing, and that is a real limit rather than a hidden one: a
    document inventing a new way to say the same thing escapes it. Under-enforcement was chosen over
    the alternative, which is a pattern loose enough to fire on `TEST_STRATEGY.md` section 12's "Three
    checks keep them honest" - a true sentence about a different three - because a check that fires on
    ordinary prose gets removed (`CI_GATES.md` section 5.3). Each pattern therefore requires a verb
    that makes the sentence a claim about this pipeline's size.
    """

    check_id = "DOC-007"
    title = "Stated pipeline counts and coverage claims match the pipeline"
    stage = 1
    spec_ref = "AGENTS.md section 5 and section 9; CI_GATES.md section 2 and section 9"

    # (label, patterns, key into the computed counts). Every pattern is anchored on a verb, never on
    # the noun alone.
    _CLAIMS: tuple[tuple[str, tuple[str, ...], str], ...] = (
        (
            "checks in the pipeline",
            (
                NUMBER + r"\s+checks?\s+(?:report|run\b|and\b)",
                r"runs?\s+" + NUMBER + r"\s+checks?\b",
                # The denominator of a coverage fraction is a claim about the pipeline's size, and it is
                # the form the honest sentences take: "of the 25 checks, 23 are demonstrated", "23 of the
                # 25 checks are driven". Without this the denominator would be the one number in those
                # sentences that nothing verified.
                r"\bof\s+(?:the\s+|those\s+)?" + NUMBER + r"\s+checks?\b",
            ),
            "total",
        ),
        ("checks that pass", (NUMBER + r"\s+checks?\s+pass(?:es)?\b",), "passing"),
        (
            "inert checks",
            (
                NUMBER + r"\s+checks?\s+are\s+INERT\b",
                NUMBER + r"\s+inert\s+checks?\b",
                NUMBER + r"\s+report\s+\W*INERT",
            ),
            "inert",
        ),
        (
            "hostile-change demonstrations",
            # `(?<!at least )` keeps a distributive sentence writable. "23 of the 25 checks are driven
            # by at least one demonstration" counts demonstrations per check, not demonstrations in the
            # suite, and without the guard this pattern read it as a claim that the suite holds one. The
            # residual risk is the reverse phrasing - "the suite holds at least 46 demonstrations" now
            # escapes - and that trade is the one `CI_GATES.md` section 5.3 dictates: a control that
            # fails the build on an accurate sentence is a control somebody deletes.
            (
                r"(?<!at least )"
                + NUMBER
                + r"\s+(?:executable\s+|hostile-change\s+)*demonstrations?\b",
            ),
            "demonstrations",
        ),
        (
            "demonstrated checks",
            (
                NUMBER + r"\s+(?:live\s+|of\s+them\s+)?(?:checks?|controls?)\s+"
                r"(?:carry|carries|have|has)\s+(?:a|an)\s+(?:hostile-change\s+)?demonstration",
                # The lookbehinds keep the numerator and the denominator apart. In "23 of the 25 checks
                # are demonstrated" the number adjacent to "checks are demonstrated" is the total, not the
                # covered count, and reading it as the covered count is how this check reported that
                # `README.md` claimed 25 demonstrated checks in a sentence that says 23.
                r"(?<!of )(?<!of the )(?<!of those )" + NUMBER + r"\s+(?:checks?|controls?)\s+"
                r"(?:are|is)\s+demonstrated\b",
                NUMBER + r"\s+of\s+(?:the\s+|those\s+)?(?:\d+\s+)?(?:live\s+)?"
                r"(?:checks?|controls?)\s+(?:are|is)\s+demonstrated\b",
                # The inverted fraction, which is the form `CI_GATES.md` section 9 uses: "Of the 25
                # checks, 23 are demonstrated". Its numerator sits after the noun, so none of the patterns
                # above reach it, and the sentence that states this pipeline's coverage residual in the
                # document that owns the residual was the one whose numerator nothing verified.
                r"\bof\s+(?:the\s+|those\s+)?\d+\s+(?:checks?|controls?),?\s+"
                + NUMBER
                + r"\s+(?:are|is)\s+demonstrated\b",
            ),
            "demonstrated",
        ),
    )

    # Claims of total coverage. No number, and a stronger assertion than any of the counts above: each
    # of these is false unless every check in the population it names is driven by the suite. Kept as
    # narrow as the numeric patterns - "each control is demonstrated" is caught, "each control should be
    # demonstrated" is not, because a statement of the rule is not a claim that the rule is satisfied.
    _UNIVERSALS: ClassVar[tuple[str, ...]] = (
        r"\b(?:each|every)\s+(?:one\s+of\s+)?(?:those\s+|the\s+)?(?:checks?|controls?)\s+"
        r"(?:is|are)\s+demonstrated\b",
        r"\b(?:each|every)\s+(?:check|control|one)\s+with\s+(?:a|an)\s+"
        r"(?:hostile-change\s+)?demonstration\b",
        r"\beach\s+with\s+(?:a|an)\s+(?:hostile-change\s+)?demonstration\b",
        r"\bdrives?\s+(?:each|every)\s+(?:one\s+of\s+)?(?:those|the)\s+(?:checks?|controls?)\b",
        r"\b(?:each|every)\s+(?:one\s+of\s+)?(?:those|the)\s+(?:checks?|controls?)\s+refuses\b",
    )

    # A universal narrowed to the checks that report a verdict, rather than to all of them. `CI_GATES.md`
    # section 2's first row - "21 checks pass, each with a hostile-change demonstration" - is true, and
    # "every check is demonstrated" is false, because `ARC-017` and `ARC-018` introspect a schema that
    # does not exist. Both sentences match the same universal pattern, so the population has to come
    # from the sentence.
    #
    # This can only narrow a universal that already matched, so it cannot manufacture a finding. It can
    # miss one - "every check passes and each is demonstrated" would be held to the live population - and
    # that direction was chosen deliberately: a check that fails the build on an accurate sentence is a
    # check somebody deletes, which `CI_GATES.md` section 5.3 records as the way controls are lost.
    _LIVE_SCOPE = re.compile(r"(?i)\b(?:pass(?:es|ing)?|running|live|reports?\s+a\s+verdict)\b")

    _NOT_A_CLAIM = re.compile(r"(?i)\b(?:must|should|shall|until|unless|would|cannot|not\s+yet)\b")

    # `CI_GATES.md` section 9 rows, and the ids inside them. `SEC-SCAN` is matched explicitly because
    # it is the one check id that is not three letters and three digits.
    #
    # `_STATE_ROW` is wider than `_DEMONSTRATED_ROW` on purpose. The first answers "does this table
    # account for the check at all", for which a **Deferred** row counts - `ARC-017` is accounted for by
    # being recorded as deferred, and demanding a demonstration of it would demand the impossible. The
    # second answers "does this row's claim of coverage hold", for which only a demonstration counts.
    # A row reading **Partly demonstrated** makes both claims at once and has to appear in both, which
    # is why the pattern is written to match the word wherever the bold run starts.
    _DEMONSTRATED_ROW = re.compile(r"(?i)\*\*(?:partly\s+)?demonstrated")
    _STATE_ROW = re.compile(r"(?i)\*\*(?:partly\s+)?(?:demonstrated|deferred)")
    _ID_IN_ROW = re.compile(r"\b(SEC-SCAN|[A-Z]{3}-\d{3})\b")

    def _compiled(self) -> tuple[tuple[str, tuple[re.Pattern[str], ...], str], ...]:
        return tuple(
            (label, tuple(re.compile("(?i)" + p) for p in patterns), key)
            for label, patterns, key in self._CLAIMS
        )

    def _scanned_files(self, ctx: Context) -> list[Path]:
        files = [p for p in ctx.markdown_files() if not ctx.is_document_of_record(p)]
        run_sh = ctx.root / "tools" / "ci" / "run.sh"
        if run_sh.exists():
            files.append(run_sh)
        return files

    def _scan_units(self, lines: list[str]) -> list[tuple[int, str]]:
        """Every line, plus every line joined to the one after it.

        Reading one line at a time is how `README.md`'s stale "46 demonstrations" survived this check:
        the number sat at the end of one line and the noun it counted at the start of the next, so no
        line contained the claim. A wrapped document is the normal case here, and a control that a line
        break walks past is not a control - the same lesson `PRE-002` paid for with a synonym.

        Pairwise is sufficient rather than arbitrary. A number and the noun it counts are adjacent
        words, so at most one wrap can separate them. Joining whole paragraphs would invent adjacency
        the prose does not have, and false positives are what get a check deleted.
        """
        units = list(enumerate(lines, start=1))
        for index, current in enumerate(lines[:-1]):
            following = lines[index + 1]
            if not following.strip():
                continue
            # Table rows and headings are line-oriented: their text does not wrap into the next line,
            # so a join across one is adjacency that does not exist.
            if current.lstrip().startswith(("|", "#")):
                continue
            if following.lstrip().startswith(("|", "#", "```")):
                continue
            units.append((index + 1, f"{current.rstrip()} {following.lstrip()}"))
        return units

    def _row_findings(self, ctx: Context, demonstrated: set[str], known: set[str]) -> list[Finding]:
        """Section 9's table must be accurate about each check, and must account for all of them.

        Two questions, and they need separate populations. Whether a row claiming coverage has coverage
        behind it - the failure section 9.1 records. And whether the table says anything at all about
        each check in the pipeline, which is the gap that let `PRV-001` sit in the pipeline, fully
        demonstrated, with no row anywhere in the table that records it. Nothing was numerically false
        while that held: the counts above are computed from the suite and the code, so they were right,
        and the sentence stating the residual was right too. The table simply did not mention the check,
        and a table that omits a control is the artifact a reviewer uses to decide the control does not
        exist.

        Accounted for is deliberately weaker than demonstrated. A **Deferred** row accounts for
        `ARC-017` honestly - it introspects a schema that does not exist - and demanding a demonstration
        of it would demand the impossible, which is how a gate gets waived whole rather than met.
        """
        path = ctx.root / "docs" / "testing" / "CI_GATES.md"
        if not path.exists():
            return [
                Finding(
                    "the document that records which controls are demonstrated is absent",
                    "docs/testing/CI_GATES.md",
                )
            ]
        findings: list[Finding] = []
        accounted: set[str] = set()
        for number, line in enumerate(ctx.lines(path), start=1):
            if not line.startswith("|") or not self._STATE_ROW.search(line):
                continue
            named = {i for i in self._ID_IN_ROW.findall(line) if i in known}
            accounted |= named
            if not self._DEMONSTRATED_ROW.search(line):
                continue
            for check_id in sorted(named - demonstrated):
                findings.append(
                    Finding(
                        f"row reads Demonstrated and names {check_id}, which "
                        "tools/ci/selftest/test_hostile_changes.py never constructs. Section 9.1 is "
                        "the recorded instance of exactly this: a row reading Demonstrated over a "
                        "control that was not covered",
                        ctx.rel(path),
                        number,
                    )
                )
        for check_id in sorted(known - accounted):
            findings.append(
                Finding(
                    f"{check_id} runs in the pipeline and no section 9 row records its state. A "
                    "control the table omits is a control a reviewer reads as absent, whatever the "
                    "counts above it say. Add a row stating Demonstrated or Deferred, and why",
                    ctx.rel(path),
                )
            )
        return findings

    def run(self, ctx: Context) -> CheckResult:
        selftest = ctx.root / "tools" / "ci" / "selftest" / "test_hostile_changes.py"
        if not selftest.exists():
            return self.fail(
                "the hostile-change suite is absent",
                [
                    Finding(
                        "CI_GATES.md section 9 requires the demonstrations to run on every pull "
                        "request; there is nothing to count",
                        "tools/ci/selftest/test_hostile_changes.py",
                    )
                ],
            )

        checks = _pipeline_checks()
        demonstrations, problems = count_demonstrations(selftest)
        demonstrated = demonstrated_check_ids(selftest, checks)
        inert = sum(1 for check in checks if check.would_be_inert(ctx))
        # Two populations, because both are written about and a universal is only as true as the set it
        # ranges over. `undemonstrated` is every check with no demonstration at all - the set "every check
        # is demonstrated" claims is empty. `undemonstrated_live` excludes the checks that cannot produce
        # a verdict here, which is the set "21 checks pass, each with a hostile-change demonstration"
        # claims is empty. Collapsing them is what let a false universal through: scoping to the live set
        # alone left no residual, and no residual means no universal can ever fail.
        undemonstrated = sorted({c.check_id for c in checks} - demonstrated)
        undemonstrated_live = sorted(
            {c.check_id for c in checks if not c.would_be_inert(ctx)} - demonstrated
        )
        counts = {
            "total": len(checks),
            "inert": inert,
            "passing": len(checks) - inert,
            "demonstrations": demonstrations,
            "demonstrated": len(demonstrated),
        }

        findings: list[Finding] = [
            Finding(problem, "tools/ci/selftest/test_hostile_changes.py") for problem in problems
        ]
        claims = self._compiled()
        keys = {label: key for label, _, key in self._CLAIMS}
        universals = tuple(re.compile("(?i)" + p) for p in self._UNIVERSALS)
        scanned = self._scanned_files(ctx)
        for path in scanned:
            rel = ctx.rel(path)
            # Accumulated per line and per quantity, then reported once. Two patterns for the same
            # quantity land on the same sentence in `AGENTS.md`, and the joined scan unit sees every
            # match the line already produced, so without this a single stale number would be reported
            # three times. A finding list that repeats itself is a finding list a reviewer skims - the
            # lesson `PRE-002` paid for.
            stated: dict[tuple[int, str], set[int]] = {}
            claimed_all: dict[int, list[str]] = {}
            for number, text in self._scan_units(ctx.lines(path)):
                for label, patterns, key in claims:
                    values = {
                        _as_int(group)
                        for pattern in patterns
                        for match in pattern.finditer(text)
                        for group in match.groups()
                        if group
                    }
                    if values - {counts[key]}:
                        stated.setdefault((number, label), set()).update(values)
                if self._NOT_A_CLAIM.search(text):
                    continue
                if not any(pattern.search(text) for pattern in universals):
                    continue
                residual = undemonstrated_live if self._LIVE_SCOPE.search(text) else undemonstrated
                if residual:
                    claimed_all[number] = residual
            for (number, label), values in sorted(stated.items()):
                for value in sorted(values - {counts[keys[label]]}):
                    findings.append(
                        Finding(
                            f"states {value} {label}; the pipeline has {counts[keys[label]]}",
                            rel,
                            number,
                        )
                    )
            for number, residual in sorted(claimed_all.items()):
                findings.append(
                    Finding(
                        f"claims every control is demonstrated; {len(residual)} are not: "
                        + ", ".join(residual[:8])
                        + ("..." if len(residual) > 8 else "")
                        + ". Either drive them from tools/ci/selftest/ or state the residual",
                        rel,
                        number,
                    )
                )

        findings.extend(self._row_findings(ctx, demonstrated, {c.check_id for c in checks}))

        if findings:
            return self.fail(f"{len(findings)} inaccurate claims about the pipeline", findings)
        stated_residual = (
            f"{len(undemonstrated)} undemonstrated: " + ", ".join(undemonstrated)
            if undemonstrated
            else "every check driven"
        )
        return self.ok(
            f"{counts['total']} checks ({counts['passing']} live, {counts['inert']} inert), "
            f"{demonstrations} demonstrations covering {counts['demonstrated']} checks "
            f"({stated_residual}); every count stated across {len(scanned)} files agrees"
        )


CHECKS: tuple[Check, ...] = (ToolchainConfigCheck(), PipelineClaimCheck())
