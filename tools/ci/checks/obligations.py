"""Obligation coverage: `ARC-016`, in the part that is executable today.

`ARC-016` asserts that every ADR verification bullet, every architecture "Testing obligations" row and
every `THREAT-MODEL.md` section 9 row maps to at least one register id. Half of that is checkable now.
The half that needs tests to exist is in `checks/traceability.py`; this module checks the documents
against each other, which requires nothing but the documents.

`TEST_STRATEGY.md` section 12 explains why this is the check that matters most: "Without it, a new ADR
adds a verification bullet that no test satisfies, and the gap is invisible until an incident finds
it." An architecture that grows obligations faster than it grows register rows is an architecture whose
documented safety is drifting away from its asserted safety, and nothing about that drift is visible in
any single diff.

The four-ADR exemption is implemented literally rather than generously. `TEST_STRATEGY.md` section 12
names ADR-0001, ADR-0002, ADR-0006 and ADR-0012 as carrying no verification section, and records why
each is acceptable. Any fifth ADR without one is a failure, because "this ADR has no verification
bullets" must never pass as "this ADR is covered".
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import ClassVar

from ..framework import Check, CheckResult, Context, Finding

ID_IN_TEXT = re.compile(r"\b((?:TEN|PRM|INT|SEC|ARC)-\d{3})\b")

EXEMPT_ADRS = {
    "ADR-0001": "structural; covered by the ARC register (TEST_STRATEGY.md section 12)",
    "ADR-0002": "structural; covered by the ARC register (TEST_STRATEGY.md section 12)",
    "ADR-0006": "obligations live in 09-EVENTS-AND-OUTBOX.md section 10 and INT-050 to INT-052",
    "ADR-0012": "defers a capability to V2; nothing to verify until then",
}


def register_index(ctx: Context) -> dict[str, set[str]]:
    """Map every token appearing in a register to the ids of rows mentioning it.

    Used for reverse lookups: given an obligation stated in an ADR, does any register row cite that
    ADR at all. Citation is a weak signal - a row can cite an ADR without covering the bullet in
    question - and the docstring says so rather than the check pretending otherwise. What it catches
    reliably is the strong failure: an ADR that no register row references anywhere.
    """
    index: dict[str, set[str]] = {}
    from .registers import all_rows

    for row in all_rows(ctx):
        for token in re.findall(r"\b(?:ADR-\d{4}|A-\d{2}|G-\d{2}(?:\.\d+)?)\b", row.text()):
            index.setdefault(token, set()).add(row.id)
    return index


class AdrVerificationCoverageCheck(Check):
    """OBL-001: every ADR with verification bullets is referenced by at least one register row."""

    check_id = "OBL-001"
    title = "Every ADR's verification obligations are claimed by a register"
    stage = 2
    register_ids = ("ARC-016",)
    implements = ("ARC-016",)
    spec_ref = "TEST_STRATEGY.md section 12; CI_GATES.md section 4"

    _VERIFICATION = re.compile(r"^##\s+Verification")
    _BULLET = re.compile(r"^\s*-\s+\S")
    _STATUS = re.compile(r"^Status:\s*(.+)$", re.MULTILINE)

    def _bullets(self, ctx: Context, path: Path) -> list[tuple[int, str]]:
        found: list[tuple[int, str]] = []
        inside = False
        for number, line in enumerate(ctx.lines(path), start=1):
            if self._VERIFICATION.match(line):
                inside = True
                continue
            if inside and line.startswith("## "):
                break
            if inside and self._BULLET.match(line):
                found.append((number, line.strip()[2:]))
        return found

    def run(self, ctx: Context) -> CheckResult:
        findings: list[Finding] = []
        index = register_index(ctx)
        total_bullets = 0
        covered_adrs = 0
        for path in ctx.adr_files():
            rel = ctx.rel(path)
            adr_id = path.name.split("-part")[0][:8]
            bullets = self._bullets(ctx, path)
            total_bullets += len(bullets)
            if not bullets:
                if adr_id not in EXEMPT_ADRS:
                    findings.append(
                        Finding(
                            f"{adr_id} has no Verification bullets and is not one of the four "
                            "exemptions recorded in TEST_STRATEGY.md section 12. An ADR with no "
                            "verification obligation must not read as an ADR that is covered",
                            rel,
                            1,
                        )
                    )
                continue
            if adr_id not in index:
                findings.append(
                    Finding(
                        f"{adr_id} states {len(bullets)} verification obligations and no register "
                        "row cites it. Every bullet is an untracked obligation",
                        rel,
                        bullets[0][0],
                    )
                )
            else:
                covered_adrs += 1
        if findings:
            return self.fail(f"{len(findings)} ADRs with unclaimed obligations", findings)
        return self.ok(
            f"{covered_adrs} ADRs with {total_bullets} verification bullets all cited by registers; "
            f"{len(EXEMPT_ADRS)} exempt by TEST_STRATEGY.md section 12"
        )


class AbuseCaseCoverageCheck(Check):
    """OBL-002: every abuse case in the threat model has a non-empty coverage row.

    `SECURITY_TEST_REGISTER.md` section 9 states the rule for itself: "A blank right-hand column is a
    gap and blocks sign-off." Two failure modes are checked, and the second is the one that would
    otherwise go unnoticed: a new abuse case added to the threat model with no corresponding row in
    the coverage table at all. An absent row is not a blank column, so the register's own rule does
    not catch it.
    """

    check_id = "OBL-002"
    title = "Every abuse case maps to at least one register id"
    stage = 2
    register_ids = ("ARC-016",)
    implements = ("ARC-016",)
    spec_ref = "SECURITY_TEST_REGISTER.md section 9; THREAT-MODEL.md section 6"

    _ABUSE_ROW = re.compile(r"^\|\s*(A-\d{2})\s*\|\s*([^|]+)\|")
    _COVER_ROW = re.compile(r"^\|\s*(A-\d{2})\s+([^|]*?)\s*\|\s*([^|]*)\|")

    # Declared exemptions. `SECURITY_TEST_REGISTER.md` section 9 argues each of these, and the
    # argument is sound: an abuse case against the test suite or against the deployment decision has
    # no test that could defend it, and inventing one would be the false coverage `ARC-016` exists to
    # prevent. Enumerated here rather than inferred from the row's shape, so that adding a
    # document-only row is a deliberate act that fails this check until it is argued in the register.
    DOCUMENT_ONLY: ClassVar[dict[str, str]] = {
        "A-50": "attack on the deployment decision; gated by the PRODUCTION-READINESS.md verdict",
        "A-57": "attack on the pipeline and supply chain; gated by CFG-002, SEC-SCAN and CI_GATES.md section 2",
    }

    def _abuse_cases(self, ctx: Context) -> dict[str, int]:
        path = ctx.root / "docs" / "security" / "THREAT-MODEL.md"
        cases: dict[str, int] = {}
        inside = False
        for number, line in enumerate(ctx.lines(path), start=1):
            if line.startswith("## 6."):
                inside = True
                continue
            if inside and line.startswith("## "):
                break
            if not inside:
                continue
            match = self._ABUSE_ROW.match(line)
            if match:
                cases[match.group(1)] = number
        return cases

    def _coverage(self, ctx: Context) -> dict[str, tuple[int, str]]:
        path = ctx.root / "docs" / "testing" / "SECURITY_TEST_REGISTER.md"
        rows: dict[str, tuple[int, str]] = {}
        inside = False
        for number, line in enumerate(ctx.lines(path), start=1):
            if re.match(r"^##\s+\d+\.\s+Abuse-case coverage", line):
                inside = True
                continue
            if inside and line.startswith("## "):
                break
            if not inside:
                continue
            match = self._COVER_ROW.match(line)
            if match:
                rows[match.group(1)] = (number, match.group(3).strip())
        return rows

    def run(self, ctx: Context) -> CheckResult:
        from .registers import all_rows

        findings: list[Finding] = []
        cases = self._abuse_cases(ctx)
        coverage = self._coverage(ctx)
        register_ids = {row.id for row in all_rows(ctx)}
        if not cases:
            return self.fail(
                "no abuse cases parsed",
                [
                    Finding(
                        "THREAT-MODEL.md section 6 yielded no abuse cases; the table moved or was "
                        "removed",
                        "docs/security/THREAT-MODEL.md",
                    )
                ],
            )
        register_rel = "docs/testing/SECURITY_TEST_REGISTER.md"
        for case in sorted(cases):
            if case not in coverage:
                findings.append(
                    Finding(
                        f"{case} exists in the threat model with no row in the coverage table. An "
                        "absent row is not a blank column, so the register's own rule does not "
                        "catch it",
                        register_rel,
                    )
                )
                continue
            row_line, cited = coverage[case]
            ids = ID_IN_TEXT.findall(cited)
            if not ids:
                if case in self.DOCUMENT_ONLY:
                    if not cited.strip():
                        findings.append(
                            Finding(
                                f"{case} is a declared document-only exemption but its coverage "
                                "column is empty; it must still name where the obligation is gated",
                                register_rel,
                                row_line,
                            )
                        )
                    continue
                findings.append(
                    Finding(f"{case} coverage column cites no register id", register_rel, row_line)
                )
                continue
            for rid in ids:
                if rid not in register_ids:
                    findings.append(
                        Finding(
                            f"{case} cites {rid}, which is not a row in any register",
                            register_rel,
                            row_line,
                        )
                    )
        for case, (row_line, _) in sorted(coverage.items()):
            if case not in cases:
                findings.append(
                    Finding(
                        f"{case} has a coverage row but no abuse case in the threat model; the "
                        "coverage table is asserting against something that no longer exists",
                        register_rel,
                        row_line,
                    )
                )
        if findings:
            return self.fail(f"{len(findings)} abuse-case coverage gaps", findings)
        exempt = sorted(set(self.DOCUMENT_ONLY) & set(cases))
        summary = f"{len(cases)} abuse cases each map to at least one live register id"
        if exempt:
            summary += f"; {len(exempt)} declared document-only ({', '.join(exempt)})"
        return self.ok(summary)


class ArchitectureObligationCheck(Check):
    """OBL-003: every architecture document that states testing obligations is cited by a register.

    Weaker than the per-row mapping `ARC-016` ultimately requires, and the summary says so. Per-row
    mapping needs each obligation to carry an id, which the architecture documents do not currently
    do; asserting it here would fail 172 rows on a formatting decision rather than a coverage gap.
    What this catches is a document whose obligations no register references at all, which is the
    version of the failure that loses whole sections.
    """

    check_id = "OBL-003"
    title = "Architecture testing obligations are referenced by registers"
    stage = 2
    register_ids = ("ARC-016",)
    implements = ("ARC-016",)
    spec_ref = "TEST_STRATEGY.md section 12; CI_GATES.md section 4"

    _HEADING = re.compile(r"^##\s+(\d+)\.\s+Testing obligations")

    def run(self, ctx: Context) -> CheckResult:
        findings: list[Finding] = []
        arch_dir = ctx.root / "docs" / "architecture"
        register_text = "\n".join(ctx.text(p) for p in ctx.register_files())
        checked = 0
        for path in sorted(arch_dir.glob("*.md")):
            section: str | None = None
            for line in ctx.lines(path):
                match = self._HEADING.match(line)
                if match:
                    section = match.group(1)
                    break
            if section is None:
                continue
            checked += 1
            needle = f"{path.name}` \u00a7{section}"
            alt = f"{path.name}` \u00a7 {section}"
            if needle not in register_text and alt not in register_text:
                findings.append(
                    Finding(
                        f"{path.name} section {section} states testing obligations that no register "
                        "cites. Either a register row must reference it or the obligations are "
                        "untracked",
                        ctx.rel(path),
                    )
                )
        if findings:
            return self.fail(f"{len(findings)} unreferenced obligation sections", findings)
        return self.ok(f"{checked} architecture obligation sections referenced by registers")


class MandatoryTestCoverageCheck(Check):
    """OBL-004: the thirteen tests the spec names by hand each resolve to a register id.

    `SECURITY_TEST_REGISTER.md` section 3 exists so the spec's list "can be verified as a list", and
    `SEC-001` to `SEC-013` are that list in the spec's own order. This check asserts the mapping has
    not silently lost an entry - a threat-model row whose `SEC` id disappeared would otherwise leave
    both documents individually well-formed.
    """

    check_id = "OBL-004"
    title = "The spec's thirteen mandatory tests each hold a register id"
    stage = 2
    register_ids = ("ARC-016", "ARC-014")
    spec_ref = "THREAT-MODEL.md section 9; SECURITY_TEST_REGISTER.md section 3"

    def run(self, ctx: Context) -> CheckResult:
        from .registers import all_rows

        rows = {r.id: r for r in all_rows(ctx)}
        expected = [f"SEC-{n:03d}" for n in range(1, 14)]
        findings: list[Finding] = []
        for rid in expected:
            if rid not in rows:
                findings.append(
                    Finding(
                        f"{rid} is absent. The spec names thirteen mandatory tests and "
                        "SEC-001 to SEC-013 are that list; a missing id means the list is no "
                        "longer verifiable as a list",
                        "docs/testing/SECURITY_TEST_REGISTER.md",
                    )
                )
                continue
            gate = rows[rid].gate
            if not gate.startswith("Release"):
                findings.append(
                    Finding(
                        f"{rid} is gated {gate!r}; THREAT-MODEL.md section 9 states a release with "
                        "any of these failing does not ship",
                        rows[rid].file,
                        rows[rid].line,
                    )
                )
        if findings:
            return self.fail(f"{len(findings)} problems with the mandatory thirteen", findings)
        return self.ok("SEC-001 to SEC-013 present and release-gated")


CHECKS: tuple[Check, ...] = (
    AdrVerificationCoverageCheck(),
    AbuseCaseCoverageCheck(),
    ArchitectureObligationCheck(),
    MandatoryTestCoverageCheck(),
)
