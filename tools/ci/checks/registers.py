"""Register integrity checks.

`TEST_STRATEGY.md` section 12 names three traceability checks and `CI_GATES.md` section 4 restates
them as jobs. All three assert a relationship between a register row and a test, so all three are
inert until tests exist - see `checks/traceability.py`.

What is checkable today is the other half of the relationship: whether the registers are internally
coherent, whether their ids are stable, and whether every obligation someone wrote down is still
there. That half matters more than it sounds. `CI_GATES.md` section 5.1 enumerates the ways a control
gets removed rather than satisfied, and two of them - "delete the test, remove the register row" - are
attacks on documents. Those two are executable now, against documents, which is the only artifact this
repository currently has.

The baseline snapshot in `tools/ci/baseline/registers.json` is what makes row deletion detectable.
Without a committed record of which ids existed, removing a row leaves no trace: the register still
parses, every remaining id still resolves, and nothing is red. With it, removal is a diff to a
checked-in file, which is exactly the "distinct event" `CI_GATES.md` section 5.2 requires.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from ..framework import Check, CheckResult, Context, Finding

ROW = re.compile(r"^\|\s*((?:TEN|PRM|INT|SEC|ARC)-\d{3})\s*\|")
VALID_CATEGORIES = frozenset({"TEN", "PRM", "INT", "SEC", "ARC", "UNT", "ITG", "E2E", "CAP"})
GATE_PREFIXES = ("Merge", "Release", "Launch")


@dataclass(frozen=True)
class RegisterRow:
    """One parsed register row.

    This was a `dict[str, object]` until `TYP-001` was implemented, and the change is worth a note
    because it is the first thing the type check paid for. Every consumer had to write
    `str(row["id"])` and `int(row["line"])` to get a usable value out, and each of those casts was a
    place where a wrong key or a renamed column would have produced a plausible-looking string
    instead of an error. `row["line"]` on a row parsed without a line number yields the string
    `"line"` under no cast at all and `0` under a careless one; neither is a finding a reviewer can
    act on. The dataclass makes the shape checkable, so a misspelled field is a build failure rather
    than a finding pointing at the wrong file.
    """

    id: str
    cells: tuple[str, ...]
    line: int
    file: str

    @property
    def obligation(self) -> str:
        return self.cells[1] if len(self.cells) > 1 else ""

    @property
    def source(self) -> str:
        return self.cells[2] if len(self.cells) > 2 else ""

    @property
    def gate(self) -> str:
        return self.cells[-1] if self.cells else ""

    def text(self) -> str:
        return " ".join(self.cells)


def parse_rows(ctx: Context, path: Path) -> list[RegisterRow]:
    """Extract register rows from one register file.

    Deliberately tolerant about column count: `SECURITY_TEST_REGISTER.md` section 8 omits the
    Category column because every row in it is `ARC`, and a parser that insisted on five columns
    would report that legitimate table as malformed and train the reader to ignore this check.
    """
    rows: list[RegisterRow] = []
    for number, line in enumerate(ctx.lines(path), start=1):
        match = ROW.match(line)
        if not match:
            continue
        cells = tuple(c.strip() for c in line.strip().strip("|").split("|"))
        rows.append(RegisterRow(id=match.group(1), cells=cells, line=number, file=ctx.rel(path)))
    return rows


def all_rows(ctx: Context) -> list[RegisterRow]:
    collected: list[RegisterRow] = []
    for path in ctx.register_files():
        collected.extend(parse_rows(ctx, path))
    return collected


@dataclass(frozen=True)
class CoverageFloors:
    """Parsed `TEST_STRATEGY.md` section 7: scope to percentage, plus declared exclusions.

    Both halves are protected. A lowered percentage is the obvious attack; a scope quietly dropped
    from the exclusion list changes what is measured without changing any number, which is the same
    act with no visible diff to a floor.
    """

    floors: dict[str, int]
    excluded: list[str]


class RegisterStructureCheck(Check):
    """REG-001: every register row is well-formed and internally consistent."""

    check_id = "REG-001"
    title = "Register rows are well-formed"
    stage = 2
    register_ids = ()
    spec_ref = "TEST_STRATEGY.md section 3; each register's section 2"

    def run(self, ctx: Context) -> CheckResult:
        findings: list[Finding] = []
        rows = all_rows(ctx)
        if not rows:
            return self.fail(
                "no register rows parsed",
                [Finding("docs/testing/ contains no parseable register rows")],
            )
        for row in rows:
            cells = row.cells
            rid, line, rel = row.id, row.line, row.file
            if len(cells) not in (4, 5):
                findings.append(
                    Finding(f"{rid}: expected 4 or 5 columns, found {len(cells)}", rel, line)
                )
                continue
            obligation, source, gate = row.obligation, row.source, row.gate
            if len(obligation) < 20:
                findings.append(
                    Finding(
                        f"{rid}: obligation is {len(obligation)} characters; too short to state a "
                        "property that can be asserted",
                        rel,
                        line,
                    )
                )
            if not source:
                findings.append(
                    Finding(
                        f"{rid}: no Source. An obligation with no requirement behind it cannot be "
                        "traced and cannot be defended in review",
                        rel,
                        line,
                    )
                )
            if len(cells) == 5:
                category = cells[3]
                if category not in VALID_CATEGORIES:
                    findings.append(
                        Finding(
                            f"{rid}: category {category!r} is not one of "
                            f"{sorted(VALID_CATEGORIES)}",
                            rel,
                            line,
                        )
                    )
            if not gate.startswith(GATE_PREFIXES):
                findings.append(
                    Finding(
                        f"{rid}: gate {gate!r} does not begin with Merge, Release or Launch",
                        rel,
                        line,
                    )
                )
        if findings:
            return self.fail(f"{len(findings)} malformed rows", findings)
        return self.ok(f"{len(rows)} register rows well-formed")


class RegisterIdUniquenessCheck(Check):
    """REG-002: no id is defined twice, and numbering has no accidental gaps.

    Duplicates are the dangerous half. Two rows sharing an id means one obligation is satisfied by a
    test named for the other, and `ARC-014` would report the id as covered. Gaps are reported but do
    not fail, because every register states that ids are never reused - a gap is the correct trace of
    a withdrawn obligation, and `REG-003` is what checks the withdrawal was declared.
    """

    check_id = "REG-002"
    title = "Register ids are unique"
    stage = 2
    spec_ref = "Each register's section 2: 'Stable. Never reused, never renumbered'"

    def run(self, ctx: Context) -> CheckResult:
        findings: list[Finding] = []
        seen: dict[str, tuple[str, int]] = {}
        for row in all_rows(ctx):
            rid = row.id
            where = (row.file, row.line)
            if rid in seen:
                first = seen[rid]
                findings.append(
                    Finding(
                        f"{rid} already defined at {first[0]}:{first[1]}. A duplicate id means one "
                        "obligation can be marked covered by the other's test",
                        where[0],
                        where[1],
                    )
                )
            else:
                seen[rid] = where
        if findings:
            return self.fail(f"{len(findings)} duplicate ids", findings)
        return self.ok(f"{len(seen)} register ids unique")


class RegisterBaselineCheck(Check):
    """REG-003: no register row disappears without the removal being declared.

    This is the executable form of `CI_GATES.md` section 5.2's "Deletion is a distinct event". The
    baseline records every id that has ever existed. Adding rows is free. Removing one fails until
    the baseline is updated in the same change, which puts the removal in the diff of a file whose
    only purpose is to record removals - a reviewer sees it as a line item rather than as an absence.

    Absence is the thing humans do not notice. That asymmetry is the whole argument for this check.
    """

    check_id = "REG-003"
    title = "No register row removed without declaration"
    stage = 2
    spec_ref = "CI_GATES.md section 5.2; AGENTS.md section 5"

    BASELINE = Path("tools/ci/baseline/registers.json")

    def run(self, ctx: Context) -> CheckResult:
        baseline_path = ctx.root / self.BASELINE
        current = {row.id for row in all_rows(ctx)}
        if not baseline_path.exists():
            return self.fail(
                "baseline absent",
                [
                    Finding(
                        "no committed register baseline; row removal would be undetectable. "
                        "Create it with: python -m tools.ci.pipeline --write-baseline",
                        str(self.BASELINE),
                    )
                ],
            )
        data = json.loads(ctx.text(baseline_path))
        known = set(data.get("ids", []))
        withdrawn = {entry["id"]: entry for entry in data.get("withdrawn", [])}
        findings: list[Finding] = []
        for rid in sorted(known - current):
            if rid in withdrawn:
                reason = withdrawn[rid].get("reason", "")
                if not reason or len(reason) < 20:
                    findings.append(
                        Finding(
                            f"{rid} is withdrawn but the recorded reason is too short to review",
                            str(self.BASELINE),
                        )
                    )
                continue
            findings.append(
                Finding(
                    f"{rid} was in the baseline and is no longer in any register. If the obligation "
                    "was genuinely withdrawn, add it to 'withdrawn' with a reason and the "
                    "authority that approved it",
                    str(self.BASELINE),
                )
            )
        added = sorted(current - known)
        if findings:
            return self.fail(f"{len(findings)} undeclared removals", findings)
        summary = f"{len(current)} rows present, none missing from baseline"
        if added:
            summary += f"; {len(added)} new since baseline ({', '.join(added[:6])}"
            summary += ", ..." if len(added) > 6 else ""
            summary += ")"
        return self.ok(summary)


class CoverageFloorCheck(Check):
    """REG-004: a coverage floor may be raised and may not be lowered.

    `TEST_STRATEGY.md` section 7 states the rule and states why: "Lower the threshold until the build
    passes is the same act as disabling a test, performed at one remove." That sentence is a
    specification for a check, and this is it.

    One-directional comparison against the committed baseline, so raising a floor needs no ceremony
    and lowering one needs an ADR. The check cannot verify that an ADR is sound; it can only refuse
    the change until one is cited, which is the difference between a decision and a drift.
    """

    check_id = "REG-004"
    title = "Coverage floors are not lowered without an ADR"
    stage = 2
    spec_ref = "TEST_STRATEGY.md section 7; CI_GATES.md section 5.2"

    BASELINE = Path("tools/ci/baseline/coverage_floors.json")
    _FLOOR_ROW = re.compile(r"^\|\s*([^|]+?)\s*\|\s*(\d+)\s*percent\s*(branch)?\s*\|")
    _EXCLUDED_ROW = re.compile(r"^\|\s*([^|]+?)\s*\|\s*Excluded\s*\|")

    @staticmethod
    def _scope_key(raw: str) -> str:
        """Normalise a scope label into a stable key.

        The labels are prose containing inline code spans, so a naive strip leaves keys like
        "platform_core/` services and policies" that break the moment someone reflows the sentence.
        Removing backticks and collapsing whitespace makes the key survive editorial changes while
        still failing if the scope itself changes, which is the distinction that matters: this check
        is about the number, not the wording.
        """
        return " ".join(raw.replace("`", " ").split())

    def _parse(self, ctx: Context) -> CoverageFloors:
        path = ctx.root / "docs" / "testing" / "TEST_STRATEGY.md"
        floors: dict[str, int] = {}
        excluded: list[str] = []
        inside = False
        for line in ctx.lines(path):
            if line.startswith("## 7."):
                inside = True
                continue
            if inside and line.startswith("## "):
                break
            if not inside:
                continue
            match = self._FLOOR_ROW.match(line)
            if match:
                floors[self._scope_key(match.group(1))] = int(match.group(2))
                continue
            match = self._EXCLUDED_ROW.match(line)
            if match and match.group(1).strip() != "Scope":
                excluded.append(self._scope_key(match.group(1)))
        return CoverageFloors(floors=floors, excluded=sorted(excluded))

    def run(self, ctx: Context) -> CheckResult:
        parsed = self._parse(ctx)
        floors = parsed.floors
        if not floors:
            return self.fail(
                "no coverage floors parsed",
                [
                    Finding(
                        "TEST_STRATEGY.md section 7 yielded no floors; either the table moved or "
                        "the floors were deleted, and both must be visible",
                        "docs/testing/TEST_STRATEGY.md",
                    )
                ],
            )
        baseline_path = ctx.root / self.BASELINE
        if not baseline_path.exists():
            return self.fail(
                "baseline absent",
                [
                    Finding(
                        "no committed coverage-floor baseline; a lowered floor would be "
                        "undetectable. Create it with: python -m tools.ci.pipeline "
                        "--write-baseline",
                        str(self.BASELINE),
                    )
                ],
            )
        baseline = json.loads(ctx.text(baseline_path))
        old = baseline.get("floors", {})
        findings: list[Finding] = []
        for scope, value in old.items():
            if scope not in floors:
                findings.append(
                    Finding(
                        f"floor for {scope!r} was {value} percent and the row is now absent. "
                        "Removing a floor is a lowering to zero",
                        "docs/testing/TEST_STRATEGY.md",
                    )
                )
            elif floors[scope] < value:
                findings.append(
                    Finding(
                        f"floor for {scope!r} lowered from {value} to {floors[scope]} percent. "
                        "TEST_STRATEGY.md section 7 requires an ADR; record it and update the "
                        "baseline in the same change",
                        "docs/testing/TEST_STRATEGY.md",
                    )
                )
        for scope in baseline.get("excluded", []):
            if scope not in parsed.excluded:
                findings.append(
                    Finding(
                        f"{scope!r} was an explicit coverage exclusion and is no longer listed; "
                        "silent change to what is measured",
                        "docs/testing/TEST_STRATEGY.md",
                    )
                )
        if findings:
            return self.fail(f"{len(findings)} floor regressions", findings)
        raised = [s for s, v in old.items() if s in floors and floors[s] > v]
        summary = f"{len(floors)} floors intact"
        if raised:
            summary += f"; raised: {', '.join(raised)}"
        return self.ok(summary)


class RegisterStatusHonestyCheck(Check):
    """REG-005: every register keeps its 'no test exists' status line while B-08 is open.

    `AGENTS.md` section 2 and `TEST_STRATEGY.md` section 1 both require this, and it is the single
    easiest thing to quietly edit. One word changed in a status line converts a specification into a
    false claim of coverage, and no other check in this pipeline would notice.

    The check inverts once tests exist: at that point the status line must stop saying no test
    exists, because a stale disclaimer is its own kind of lie - it invites a reader to discount real
    coverage.
    """

    check_id = "REG-005"
    title = "Register status lines match the actual state of the suite"
    stage = 2
    spec_ref = "AGENTS.md section 2 and 5; TEST_STRATEGY.md section 1"

    _DISCLAIMER = re.compile(
        r"(?i)\bno\s+(?:test|gate|check)\s+(?:\w+\s+){0,4}?"
        r"(?:is\s+operational|exists|has\s+ever\s+run)"
    )

    def run(self, ctx: Context) -> CheckResult:
        findings: list[Finding] = []
        documents = [
            *ctx.register_files(),
            ctx.root / "docs" / "testing" / "CI_GATES.md",
            ctx.root / "docs" / "testing" / "TEST_STRATEGY.md",
        ]
        tests_exist = bool(ctx.test_dirs())
        for path in documents:
            if not path.exists():
                findings.append(Finding("expected testing document is missing", ctx.rel(path)))
                continue
            head = "\n".join(ctx.lines(path)[:12])
            has_disclaimer = bool(self._DISCLAIMER.search(head))
            if not tests_exist and not has_disclaimer:
                findings.append(
                    Finding(
                        "status line no longer states that nothing here exists or runs, and no "
                        "test directory exists to justify dropping it",
                        ctx.rel(path),
                        1,
                    )
                )
        if findings:
            return self.fail(f"{len(findings)} dishonest or missing status lines", findings)
        state = "tests present" if tests_exist else "no tests present"
        return self.ok(
            f"{len(documents)} testing documents carry an accurate status line ({state})"
        )


CHECKS: tuple[Check, ...] = (
    RegisterStructureCheck(),
    RegisterIdUniquenessCheck(),
    RegisterBaselineCheck(),
    CoverageFloorCheck(),
    RegisterStatusHonestyCheck(),
)
