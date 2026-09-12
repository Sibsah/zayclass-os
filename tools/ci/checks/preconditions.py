"""The check that makes INERT honest.

Every inert check names a precondition that is absent. This module asserts that each of those
preconditions really is absent. The two together are what stop INERT from becoming a hiding place:

    An inert check says       "I cannot run because X does not exist."
    This module says          "X does not exist. If it did, that check would be lying."

Without this, INERT is strictly worse than omitting the check, because it produces a line of output
that reads like diligence. `CI_GATES.md` section 7 already rules that "a check that is skipped counts
as failed"; an inert check that should be running is exactly a skipped check, and this module is what
turns it red.

The practical consequence for an agent: adding `tests/tenancy/` without wiring the traceability checks
does not get a green build. It gets `PRE-001` failing with the name of the check that went quiet and
the precondition that no longer holds. That is the intended behaviour, not an inconvenience to route
around - `AGENTS.md` section 5 names "disable a failing security test" first among the prohibitions,
and a check quietly declining to run is the same act with better manners.

Preconditions are enum keys rather than prose, and `framework.Precondition` records why: prose could be
reworded until it no longer matched, and the rewording would look like editing. The enum makes the
mapping from "cannot run" to "is that still true" total, so there is no phrasing that escapes it.

`PRE-002` and `PRE-003` guard the other half of the same property, in prose rather than in checks. A
control can be undermined by a document as easily as by code: one that denies the pipeline exists teaches
a reader that removing a gate costs nothing, and one that describes a settled decision as still open
manufactures an escalation over a question that has an answer. Both were live in this repository -
`PRE-002` was scanning five enumerated files and four of the stale claims sat outside them - which is
why `PRE-002` now scans every document except the ones whose job is to record history.
`PRE-004` closes the third costume of the same defect, and it runs the resolution the other way round.
`PRE-001`'s population is the checks that exist, so an obligation nobody wrote is invisible to it - a check
that was never written declares no precondition. `PRE-004`'s population is the obligations, read out of
`SECURITY_TEST_REGISTER.md` section 8 and the stage table of `CI_GATES.md` section 3, and it resolves each
against the checks the pipeline constructs. Every obligation must be in exactly one of two legitimate
states: implemented by a check that reports a verdict, or deferred by a row of the section 2.1 registry
whose prerequisite is still genuinely absent.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar

from ..framework import Check, CheckResult, Context, Finding, Precondition, Status


class InertPreconditionCheck(Check):
    """PRE-001: no check is inert whose precondition has become satisfiable, or undeclared.

    Runs last and receives the results of every other check, which is why it takes them as a
    constructor argument rather than discovering them. The pipeline is responsible for ordering; this
    check is responsible for the judgement.

    Two judgements, and the second was documented in `framework.Check.inert_preconditions` before it
    was implemented, which is the failure this whole module exists to prevent one level down.

        A precondition that now holds. The artifact arrived and the check stayed quiet. `CI_GATES.md`
        section 7 counts a skipped check as failed, and a check declining to run is skipped.

        A precondition that was never declared. `inert_preconditions` is what `DOC-007` counts and what
        the first judgement is scoped by, so a check reporting INERT on a key absent from its own
        declaration is invisible to both. It would be reported as live by `DOC-007` while never
        producing a verdict - an inert check that no longer even admits to being inert.
    """

    check_id = "PRE-001"
    title = "No check is inert on a precondition that now holds or was never declared"
    stage = 8
    spec_ref = "CI_GATES.md section 2 and section 7; AGENTS.md section 5"

    def __init__(self, results: list[CheckResult] | None = None) -> None:
        self.results = results or []

    @staticmethod
    def _declared() -> dict[str, tuple[Precondition, ...]]:
        """Each check's declared preconditions, by id.

        Imported inside the function because `pipeline` imports this module; by the time this check
        runs, `pipeline` is already imported.
        """
        from ..pipeline import pipeline_checks

        return {check.check_id: check.inert_preconditions for check in pipeline_checks()}

    def run(self, ctx: Context) -> CheckResult:
        inert = [r for r in self.results if r.status is Status.INERT]
        findings: list[Finding] = []
        declared = self._declared()

        for result in inert:
            precondition = result.precondition
            if precondition is None:
                continue
            if precondition.satisfied(ctx):
                findings.append(
                    Finding(
                        f"{result.check_id} reports INERT on precondition "
                        f"{precondition.value!r}, which no longer holds. The check must be wired to "
                        "run. An inert check over an artifact that now exists is a control that has "
                        "silently stopped enforcing, and CI_GATES.md section 7 counts a skipped "
                        "check as failed"
                    )
                )
            if result.check_id in declared and precondition not in declared[result.check_id]:
                names = ", ".join(p.value for p in declared[result.check_id]) or "none"
                findings.append(
                    Finding(
                        f"{result.check_id} reports INERT on precondition "
                        f"{precondition.value!r}, which it does not declare in "
                        f"inert_preconditions (declared: {names}). An undeclared precondition is "
                        "outside every other control: this check scopes itself by the declaration, "
                        "and DOC-007 counts the check as live"
                    )
                )

        if findings:
            return self.fail(
                f"{len(findings)} checks inert on preconditions that no longer hold or were never "
                "declared",
                findings,
            )

        if not inert:
            return self.ok("no inert checks")
        return self.ok(
            f"{len(inert)} inert checks, every precondition declared and verified absent: "
            + "; ".join(f"{r.check_id} ({r.precondition_text})" for r in inert)
        )


class BlockerConsistencyCheck(Check):
    """PRE-002: this pipeline's own status claims match the acceptance-criteria blocker table.

    `AGENTS.md` section 2 makes `docs/architecture/14-ACCEPTANCE-CRITERIA.md` section 6 the authority
    on project state, above `AGENTS.md` itself. So this pipeline must not describe `B-07` as closed
    while that table says open, and equally must not keep describing it as open once the table says
    otherwise. The check is symmetric for a reason: a stale "still blocked" claim is what lets
    genuinely finished work go unrecognised, and an early "closed" claim is what lets unfinished work
    pass as finished. Both are drift between the record and reality.
    """

    check_id = "PRE-002"
    title = "Pipeline status claims agree with the blocker table"
    stage = 8
    spec_ref = "AGENTS.md section 2; 14-ACCEPTANCE-CRITERIA.md section 6"

    # Prose that asserts no pipeline exists. Kept narrow: it matches an assertion of absence about a
    # pipeline, a gate or a check, not the words "pipeline" and "no" in the same sentence.
    # `CI_GATES.md` section 5.3 records what happens to a control that fires on ordinary writing - it
    # gets removed - and the surrounding documents are full of legitimate sentences about what the
    # pipeline does not do, which must keep passing.
    #
    # The first pattern is one alternation rather than three because of how the four stale claims this
    # check failed to catch were actually worded: "No CI gate runs", "No CI pipeline exists", "gates
    # that do not run", "None of them runs". Each was a paraphrase of a pattern already listed here,
    # separated from it by a word. A control that a synonym walks past is not a control, so the noun
    # and the verb are both alternations and the optional "CI" sits between them.
    _ABSENCE_CLAIMS: ClassVar[tuple[re.Pattern[str], ...]] = (
        re.compile(
            r"(?i)\bno\s+(?:ci\s+)?(?:pipelines?|gates?|checks?)\s+"
            r"(?:runs?|exists?|is\s+running|are\s+running|is\s+implemented|are\s+implemented)\b"
        ),
        re.compile(r"(?i)\b(?:no|none)\s+(?:check|gate)?\s*has\s+ever\s+(?:blocked|run)\b"),
        re.compile(
            r"(?i)\b(?:ci\s+)?(?:pipelines?|gates?|checks?)\s+that\s+"
            r"(?:do\s+not\s+run|does\s+not\s+run|(?:have|has)\s+never\s+run|never\s+run)\b"
        ),
        re.compile(r"(?i)\bnone\s+of\s+them\s+runs?\b"),
        re.compile(r"(?i)\bpipeline\s+is\s+not\s+implemented\b"),
        re.compile(r"(?i)\bnothing\s+here\s+runs\b"),
    )

    # Every markdown file is scanned, except the documents whose job is to record what was true when
    # they were written. `Context.is_document_of_record` holds that exemption, shared with `DOC-007`,
    # which asks the same question about numbers that this check asks about prose.
    #
    # An earlier version of this check enumerated the documents to scan instead. That is what let the
    # drift through: `README.md`, `docs/decisions/README.md`, `docs/product/PRODUCT_OVERVIEW.md` and
    # `docs/architecture/README.md` all told a reader that nothing in this repository runs, and four
    # of those files were outside the list, so the check reported clean over the exact claim it exists
    # to refuse. An allowlist of scanned files fails silently as documents are added; an exemption
    # list fails loudly, because a new document is covered the moment it exists.

    def _pipeline_exists(self, ctx: Context) -> bool:
        return (ctx.root / "tools" / "ci" / "pipeline.py").exists()

    def run(self, ctx: Context) -> CheckResult:
        path = ctx.root / "docs" / "architecture" / "14-ACCEPTANCE-CRITERIA.md"
        if not path.exists():
            return self.fail(
                "acceptance criteria document missing",
                [Finding("the authority on project state is absent", ctx.rel(path))],
            )
        states: dict[str, str] = {}
        for line in ctx.lines(path):
            if not line.startswith("| `B-"):
                continue
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) < 5:
                continue
            states[cells[0].strip("` ")] = cells[4]

        findings: list[Finding] = []
        if not states:
            return self.fail(
                "blocker table unreadable",
                [
                    Finding(
                        "no blocker rows parsed from section 6; the table that governs project "
                        "state cannot be read",
                        ctx.rel(path),
                    )
                ],
            )

        b07 = states.get("B-07", "")
        b08 = states.get("B-08", "")
        tests_exist = bool(ctx.test_dirs())
        pipeline_exists = self._pipeline_exists(ctx)

        if b08.startswith("**Open") and tests_exist:
            findings.append(
                Finding(
                    "B-08 is recorded Open but a test tree exists. Either the tests are not real "
                    "coverage, in which case say so, or the row is stale",
                    ctx.rel(path),
                )
            )
        if b07.startswith("**Closed") and not pipeline_exists:
            findings.append(
                Finding(
                    "B-07 is recorded Closed with no pipeline entry point present",
                    ctx.rel(path),
                )
            )

        # The reverse direction, and the reason this check is worth more than a lint. Overclaiming is
        # the failure everyone anticipates, so it gets guarded first and guarded twice. Underclaiming
        # is guarded here because it has the same root cause - the record and the repository drifting
        # apart - and a worse failure mode in practice: a document that says no gate protects this
        # repository teaches every future reader to skip the gate, and teaches an agent that removing
        # it costs nothing. The prose was true when it was written. It is a claim about the present.
        scanned = 0
        if pipeline_exists:
            for doc in ctx.markdown_files():
                if ctx.is_document_of_record(doc):
                    continue
                scanned += 1
                for number, line in enumerate(ctx.lines(doc), start=1):
                    # One finding per line, not per matching pattern. Two of these patterns land on
                    # the same sentence in several documents, and a finding list that repeats itself
                    # is a finding list a reviewer learns to skim.
                    if not any(pattern.search(line) for pattern in self._ABSENCE_CLAIMS):
                        continue
                    findings.append(
                        Finding(
                            "states that no pipeline, gate or check runs, but "
                            "tools/ci/pipeline.py is present and runs. State what the "
                            "pipeline does and does not cover instead of denying it exists",
                            ctx.rel(doc),
                            number,
                        )
                    )
        if findings:
            return self.fail(f"{len(findings)} inconsistencies with the blocker table", findings)
        state = "pipeline present" if pipeline_exists else "no pipeline"
        return self.ok(
            f"{len(states)} blocker rows read; B-07 and B-08 states consistent with the "
            f"repository ({state}); {scanned} documents carry no absence claim"
        )


class ClosedBlockerCheck(Check):
    """PRE-003: a blocker the table records as Closed is not described elsewhere as still blocking.

    This exists because of a specific failure, and the failure is worth stating plainly rather than
    generalising. `B-11` (`C-16`, the platform-principal representation) was resolved during the
    Security Phase: `docs/database/ERD.md` section 1.1 now defines a separate `PLATFORM_PRINCIPAL`
    entity, `USER.is_platform_principal` is gone, and section 6 of the acceptance criteria records the
    row Closed. Four other documents were never updated. They still told a reader that the identity
    module is blocked, that the ERD implements a boolean discriminator, and - in one case - to "flag it;
    do not silently pick one" about a question that has an answer.

    Why that is a control and not a tidiness matter: the identity module is the first module in the V1
    sequence, and `AGENTS.md` section 10 tells an agent to stop and escalate when two documents
    conflict. Stale "still open" prose therefore does not merely misinform, it manufactures an
    escalation. The agent that obeys its instructions correctly halts on a decision that was already
    taken, and the likeliest repair - re-deciding it from whichever document was read first - is how a
    settled architectural boundary gets quietly reopened. `AGENTS.md` section 5's addition, "never mark
    a control operational because it is written down", has this as its mirror: never leave a decision
    recorded as open because closing it was done somewhere else.

    Scope discipline matters more here than for most checks, because the words are ordinary. Only the
    stated-blocking constructions fire - "blocked on B-11", "B-11 is open", "B-11 blocks" - and only
    for ids the table itself records as Closed. Documents of record are exempt for the same reason as
    in `PRE-002`. Prose that narrates the closure keeps passing, which is what makes the check
    survivable: the sentence "B-11 was closed in favour of ADR-0016" must never be what turns the
    build red.
    """

    check_id = "PRE-003"
    title = "No closed blocker is described as still blocking"
    stage = 8
    spec_ref = "AGENTS.md section 2 and section 10; 14-ACCEPTANCE-CRITERIA.md section 6"

    # Built per id, because the id has to be adjacent to the claim. A pattern that accepted the id
    # anywhere on the line would fire on every sentence recording the closure, and a check that fires
    # on the correction is a check that gets reverted along with it.
    _BLOCKING_TEMPLATES: ClassVar[tuple[str, ...]] = (
        r"blocked\s+(?:on|by)\s+`?{id}`?",
        r"`?{id}`?\s+(?:is|remains|stays)\s+(?:still\s+)?open\b",
        r"`?{id}`?\s+(?:blocks|is\s+blocking)\b",
        r"(?:open|outstanding|unresolved)\s+(?:blocker|item|contradiction)\s+`?{id}`?",
        r"`?{id}`?\s+is\s+the\s+only\s+(?:architectural\s+)?(?:contradiction|blocker)\b",
    )

    # A blocker id ends where the id ends. `re.escape("B-11")` alone matches the first four characters
    # of `B-11A`, so "blocked on `B-11A`" would be reported against a closed `B-11` - failing the build
    # on an accurate sentence about a genuinely open blocker, which is the false-positive class that
    # gets a check deleted rather than corrected.
    #
    # `\b` is not sufficient. It rejects `B-11A`, but a hyphen and a full stop are both word boundaries,
    # so `B-11-BIS` and `B-11.2` would still match. This repository already numbers conditions that way
    # (`C-01.1`, `C-02.1`), so the dotted form is a real id shape rather than a hypothetical one. The
    # `\.[0-9]` arm is deliberately narrow: excluding every full stop would stop the check matching
    # "blocked on `B-11`." at the end of a sentence, which is the ordinary way the claim is written.
    _ID_END = r"(?![0-9A-Za-z-]|\.[0-9])"

    # The correction reads as a claim of openness if the tense is dropped, so tense is what the check
    # looks for. These are checked on the same line and suppress a hit: "B-11 is closed", "resolved
    # 2026-09-03", "was the only architectural contradiction". Suppressing on the line rather than the
    # sentence is deliberate imprecision in the safe direction - a false negative here leaves prose
    # that is at worst ambiguous, while a false positive fails the build on an accurate sentence.
    _RESOLVED = re.compile(
        r"(?i)\b(?:closed|resolved|answered|decided|settled|superseded|no\s+longer|was|were|"
        r"until|before|would|had\s+been|formerly|previously|at\s+sign-?off)\b"
    )

    def run(self, ctx: Context) -> CheckResult:
        path = ctx.root / "docs" / "architecture" / "14-ACCEPTANCE-CRITERIA.md"
        if not path.exists():
            return self.fail(
                "acceptance criteria document missing",
                [Finding("the authority on project state is absent", ctx.rel(path))],
            )

        closed: list[str] = []
        for line in ctx.lines(path):
            if not line.startswith("| `B-"):
                continue
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) < 5:
                continue
            if cells[4].startswith("**Closed"):
                closed.append(cells[0].strip("` "))

        if not closed:
            return self.fail(
                "no closed blocker rows parsed",
                [
                    Finding(
                        "section 6 records no blocker as Closed. Either the table is unreadable or "
                        "the project has regressed; both need a human",
                        ctx.rel(path),
                    )
                ],
            )

        patterns = {
            bid: tuple(
                re.compile("(?i)" + template.format(id=re.escape(bid) + self._ID_END))
                for template in self._BLOCKING_TEMPLATES
            )
            for bid in closed
        }

        findings: list[Finding] = []
        for doc in ctx.markdown_files():
            if ctx.is_document_of_record(doc):
                continue
            rel = ctx.rel(doc)
            for number, line in enumerate(ctx.lines(doc), start=1):
                if self._RESOLVED.search(line):
                    continue
                for bid, compiled in patterns.items():
                    if any(pattern.search(line) for pattern in compiled):
                        findings.append(
                            Finding(
                                f"{bid} is recorded Closed in 14-ACCEPTANCE-CRITERIA.md section 6, "
                                f"but this line states it is still blocking: "
                                f"{line.strip()[:90]}",
                                rel,
                                number,
                            )
                        )
                        break

        if findings:
            return self.fail(f"{len(findings)} lines describe a closed blocker as open", findings)
        return self.ok(
            f"{len(closed)} closed blockers ({', '.join(closed)}); no document describes one as "
            "still blocking"
        )


@dataclass(frozen=True)
class DeferralRow:
    """One row of the `CI_GATES.md` section 2.1 registry.

    `obligations` is the row's first column expanded: "`ARC-001` to `ARC-013`" is thirteen obligations
    and a stage row ("Stage 3 — unit and integration suites") is none, because a stage is not a register
    id. `stages` holds what the Required stage column names, which is how the stage rows stay checkable.
    Each stage has its own row and its own prerequisite so the three activate independently.
    """

    obligations: tuple[str, ...]
    stages: tuple[int, ...]
    state: str
    prerequisite: Precondition | None
    line: int
    raw: str


class ObligationCompletenessCheck(Check):
    """PRE-004: every mandatory obligation is implemented or validly deferred, and never both.

    `PRE-001` and this check are the two halves of one property, and the halves are not symmetric.
    `PRE-001` iterates the checks that exist and asks whether any is still declining to run. That
    population cannot contain an obligation nobody wrote: an absent check declares no precondition, has
    no result, and appears in no output. `CI_GATES.md` section 2.1 recorded the consequence plainly -
    `ARC-014` was watched because it reports `INERT`, `ARC-003` was not because it is absent - and named
    it the same defect as sections 9.1 and 9.2 in a third costume. In all three the control was accurate
    about its own intent and blind in the direction nobody was looking, and in all three the build was
    green.

    So this check iterates the obligations. The population is the `ARC` rows of
    `SECURITY_TEST_REGISTER.md` section 8 and the merge-gating stages of `CI_GATES.md` section 3, and
    the invariant is that each one is in exactly one legitimate state:

        IMPLEMENTED. A check exists, declares the obligation in `implements`, and is wired no later
        than the stage section 3 assigns.

        DEFERRED. A row of the section 2.1 registry accounts for it, and the prerequisite that row
        names is still genuinely absent.

    Six ways to fail, each a real failure mode rather than a symmetry:

        Unaccounted. Neither implemented nor deferred. This is the state `ARC-001` to `ARC-013` were in
        when section 2.1 was written, and the row that recorded it said "Unenforced".

        Activated. The prerequisite arrived and the obligation is still unwritten. The `B-07B` deadline
        is a same-pull-request deadline, so this is the failure that has to be loud: "the analysis lands
        next sprint" is how a module merges with nothing checking its boundaries.

        Unknown obligation. A row defers an id no register defines. A deferral for a nonexistent
        obligation is a row that will never come due, which is a permanent exemption wearing a
        temporary label.

        Stale deferral. The obligation is implemented and a row still defers it. Harmless-looking, and
        it is how the registry stops being readable: once one row is wrong about the present, the rest
        are prose.

        Inconsistent. Two rows claim the same obligation in incompatible states.

        Wrong stage. Implemented, but wired later than section 3 assigns. Later is a finding and earlier
        is not, and section 2.1 records why: the stages are ordered by dependency, so moving a check
        earlier is self-limiting, while moving it later puts it behind stages that may not exist - and a
        check behind a stage that does not exist produces no verdict, which section 7 counts as failed.

    What it does not do: it cannot tell whether an implementation asserts the right thing. A check named
    `ARC-003` that returns `ok()` unconditionally satisfies this control. Section 9's demonstrations are
    what close that, and the division is deliberate - this check answers "does the control exist and run
    at the right time", the suite answers "does it refuse the hostile change".
    """

    check_id = "PRE-004"
    title = "Every obligation is implemented or validly deferred"
    stage = 8
    register_ids = ("ARC-016",)
    spec_ref = "CI_GATES.md section 2.1, section 3 and section 7; AGENTS.md section 5"

    _REGISTRY_HEADING = re.compile(r"^###\s+2\.1\s")
    _NEXT_HEADING = re.compile(r"^###?\s")

    # The registry table's columns are located by name rather than by position, so reordering them is
    # safe and removing one is a finding. Positional parsing is what makes a table edit silently change
    # a control's meaning, and `RegisterRow` already carries the note about what untyped cell access
    # cost this pipeline once.
    _REQUIRED_COLUMNS: ClassVar[tuple[str, ...]] = (
        "Obligation",
        "State",
        "Required stage",
        "Prerequisite",
        "Activation event",
        "Required evidence",
        "Latest permissible gate",
    )

    _VALID_STATES: ClassVar[frozenset[str]] = frozenset({"IMPLEMENTED", "DEFERRED", "HOST"})

    # "`ARC-001` to `ARC-013`" in the Obligation column. Written as a range in the document because
    # thirteen ids in one cell is unreadable, expanded here because the invariant is per obligation.
    _RANGE = re.compile(r"`(ARC)-(\d{3})`\s*(?:to|through|-|\u2013)\s*`ARC-(\d{3})`")
    _SINGLE = re.compile(r"`((?:TEN|PRM|INT|SEC|ARC)-\d{3})`")
    _STAGE_NUMBER = re.compile(r"\b(\d)\b")

    # The `ARC` obligations section 3 assigns to a stage, which is the population this check holds the
    # registry to. Parsed from the stage table rather than listed, so a stage reassignment in the
    # document moves the requirement instead of leaving this out of date.
    _STAGE_ROW = re.compile(r"^\|\s*(\d)\s*\|")

    def _registry_lines(self, ctx: Context, path: Path) -> list[tuple[int, str]]:
        """The section 2.1 lines, so a table elsewhere in the document cannot be read as the registry."""
        collected: list[tuple[int, str]] = []
        inside = False
        for number, line in enumerate(ctx.lines(path), start=1):
            if self._REGISTRY_HEADING.match(line):
                inside = True
                continue
            if inside and self._NEXT_HEADING.match(line):
                break
            if inside:
                collected.append((number, line))
        return collected

    def _expand(self, cell: str) -> tuple[str, ...]:
        found: list[str] = []
        for prefix, start, end in self._RANGE.findall(cell):
            found.extend(f"{prefix}-{n:03d}" for n in range(int(start), int(end) + 1))
        if found:
            return tuple(found)
        return tuple(self._SINGLE.findall(cell))

    def _parse_registry(self, ctx: Context, path: Path) -> tuple[list[DeferralRow], list[Finding]]:
        lines = self._registry_lines(ctx, path)
        findings: list[Finding] = []
        rows: list[DeferralRow] = []
        header: list[str] | None = None
        header_line = 0
        for number, line in lines:
            if not line.startswith("|"):
                continue
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if header is None:
                # The registry is the first table in the section whose header carries every required
                # column. The State table above it has two columns and is skipped by that test rather
                # than by counting tables, so inserting explanatory prose or another small table
                # between them does not silently repoint this check.
                if all(column in cells for column in self._REQUIRED_COLUMNS):
                    header = cells
                    header_line = number
                continue
            if set(line.strip()) <= set("|- "):
                continue
            if len(cells) != len(header):
                findings.append(
                    Finding(
                        f"registry row has {len(cells)} cells against a {len(header)}-column header; "
                        "a row this check cannot parse is a row that defers nothing and accounts for "
                        "nothing",
                        ctx.rel(path),
                        number,
                    )
                )
                continue
            values = dict(zip(header, cells, strict=True))
            state = values["State"].strip("* ")
            if state not in self._VALID_STATES:
                findings.append(
                    Finding(
                        f"registry row states {state!r}, which is not one of "
                        f"{', '.join(sorted(self._VALID_STATES))}. The three states are what make the "
                        "invariant decidable; a fourth is an obligation in no state at all",
                        ctx.rel(path),
                        number,
                    )
                )
                continue
            prerequisite: Precondition | None = None
            key = values["Prerequisite"].strip("` ")
            if key not in {"", "\u2014", "-"}:
                try:
                    prerequisite = Precondition(key)
                except ValueError:
                    findings.append(
                        Finding(
                            f"registry row names prerequisite {key!r}, which is not a "
                            "Precondition key in tools/ci/framework.py. A prose prerequisite cannot "
                            "be re-tested, so a row carrying one defers indefinitely",
                            ctx.rel(path),
                            number,
                        )
                    )
                    continue
            rows.append(
                DeferralRow(
                    obligations=self._expand(values["Obligation"]),
                    stages=tuple(
                        int(n) for n in self._STAGE_NUMBER.findall(values["Required stage"])
                    ),
                    state=state,
                    prerequisite=prerequisite,
                    line=number,
                    raw=values["Obligation"],
                )
            )
        if header is None:
            findings.append(
                Finding(
                    "no table in section 2.1 carries the required columns "
                    f"({', '.join(self._REQUIRED_COLUMNS)}). Without the registry every obligation is "
                    "unaccounted for, which is a worse state than any single stale row",
                    ctx.rel(path),
                )
            )
        elif not rows:
            findings.append(
                Finding(
                    "the section 2.1 registry has a header and no rows",
                    ctx.rel(path),
                    header_line,
                )
            )
        return rows, findings

    def _required_stages(self, ctx: Context, path: Path) -> dict[str, int]:
        """`ARC` obligation to the stage `CI_GATES.md` section 3 assigns it.

        Read from the stage table, so the document remains the single statement of where a check
        belongs. A hard-coded mapping here would let the table and the enforcement disagree, which is
        the class of drift `PRE-002` and `DOC-007` both exist to refuse.
        """
        assigned: dict[str, int] = {}
        for line in ctx.lines(path):
            match = self._STAGE_ROW.match(line)
            if not match:
                continue
            stage = int(match.group(1))
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) < 2:
                continue
            for obligation in self._expand(cells[1]):
                assigned.setdefault(obligation, stage)
        return assigned

    def _arc_obligations(self, ctx: Context) -> list[str]:
        from .registers import all_rows

        return sorted({row.id for row in all_rows(ctx) if row.id.startswith("ARC-")})

    @staticmethod
    def _implementations(
        ctx: Context,
    ) -> tuple[dict[str, list[tuple[str, int]]], dict[str, list[str]]]:
        """Obligation to the checks discharging it, split by whether a precondition still excuses it.

        The split is the difference between a written check and a discharged obligation, and
        collapsing it would have made this control certify `ARC-014` as implemented while it reports
        `INERT`. That class is written, wired at stage 6 and declares the obligation; it also resolves
        nothing, because there is no test tree to resolve against. `CI_GATES.md` section 2 states the
        rule in one line - INERT is not a pass - and a completeness control that reads the declaration
        without reading whether the check can run is the exact mechanism by which "written down"
        becomes "operational", which `AGENTS.md` section 5 names as a prohibition.

        So a check with an absent declared precondition leaves its obligation legitimately deferred,
        on the same terms as any other deferral: only while the prerequisite is absent.

        `would_be_inert` answers "does a declared precondition remain absent", not "did this check
        return a verdict", and after activation the two can disagree - a check whose preconditions all
        hold and which still returns `INERT` is precisely what `PRE-001` fails on. This check
        deliberately treats that case as discharged and lets `PRE-001` own it, because the alternative
        is two controls reporting the same defect with neither able to be relied on alone. The pair is
        total: this check refuses an obligation with nothing behind it, `PRE-001` refuses a check that
        stops answering, and no state escapes both.

        Imported inside the function for the reason `PRE-001._declared` gives: `pipeline` imports this
        module, and by the time a check runs `pipeline` is already imported.
        """
        from ..pipeline import pipeline_checks

        live: dict[str, list[tuple[str, int]]] = {}
        excused: dict[str, list[str]] = {}
        for check in pipeline_checks():
            for obligation in check.implements:
                if check.would_be_inert(ctx):
                    excused.setdefault(obligation, []).append(check.check_id)
                else:
                    live.setdefault(obligation, []).append((check.check_id, check.stage))
        return live, excused

    def run(self, ctx: Context) -> CheckResult:
        path = ctx.root / "docs" / "testing" / "CI_GATES.md"
        if not path.exists():
            return self.fail(
                "the document that assigns obligations to stages is absent",
                [Finding("CI_GATES.md section 2.1 holds the registry", ctx.rel(path))],
            )

        rows, findings = self._parse_registry(ctx, path)
        obligations = self._arc_obligations(ctx)
        if not obligations:
            return self.fail(
                "no ARC obligations parsed",
                [
                    Finding(
                        "SECURITY_TEST_REGISTER.md section 8 defines the architecture obligations "
                        "this check holds the registry to; none was found",
                        "docs/testing/SECURITY_TEST_REGISTER.md",
                    )
                ],
            )
        implementations, inert_implementations = self._implementations(ctx)
        required_stage = self._required_stages(ctx, path)
        known = set(obligations)

        deferred: dict[str, DeferralRow] = {}
        claimed: dict[str, DeferralRow] = {}
        for row in rows:
            for obligation in row.obligations:
                if obligation not in known:
                    findings.append(
                        Finding(
                            f"registry row defers {obligation}, which no register defines. A "
                            "deferral for an obligation that does not exist never comes due",
                            ctx.rel(path),
                            row.line,
                        )
                    )
                    continue
                previous = claimed.get(obligation)
                if previous is not None and previous.state != row.state:
                    findings.append(
                        Finding(
                            f"{obligation} is claimed as {previous.state} at line {previous.line} "
                            f"and {row.state} here. Two rows disagreeing about one obligation means "
                            "whichever a reader finds first decides whether it is due",
                            ctx.rel(path),
                            row.line,
                        )
                    )
                    continue
                claimed[obligation] = row
                if row.state == "DEFERRED":
                    deferred[obligation] = row

        for obligation in obligations:
            implemented = implementations.get(obligation, [])
            claim = claimed.get(obligation)
            findings.extend(
                self._judge(
                    ctx,
                    path,
                    obligation,
                    implemented,
                    inert_implementations.get(obligation, []),
                    claim,
                    required_stage.get(obligation),
                )
            )

        findings.extend(self._judge_stages(ctx, path, rows))

        if findings:
            return self.fail(
                f"{len(findings)} obligations neither implemented nor validly deferred", findings
            )
        implemented_count = sum(1 for o in obligations if implementations.get(o))
        keys = sorted({r.prerequisite.value for r in deferred.values() if r.prerequisite})
        return self.ok(
            f"{len(obligations)} architecture obligations accounted for: {implemented_count} "
            f"implemented at or before the stage section 3 assigns, {len(deferred)} deferred on a "
            f"prerequisite verified absent ({', '.join(keys)}); {len(rows)} registry rows parsed"
        )

    def _judge(
        self,
        ctx: Context,
        path: Path,
        obligation: str,
        implemented: list[tuple[str, int]],
        inert: list[str],
        row: DeferralRow | None,
        required_stage: int | None,
    ) -> list[Finding]:
        findings: list[Finding] = []
        if implemented and row is not None and row.state == "DEFERRED":
            names = ", ".join(check_id for check_id, _ in implemented)
            findings.append(
                Finding(
                    f"{obligation} is implemented by {names}, which reports a verdict, and the "
                    "registry still defers it. A stale row makes the rest of the table prose: once "
                    "one entry is wrong about the present, none of them can be relied on to say what "
                    "is still owed",
                    ctx.rel(path),
                    row.line,
                )
            )
        if not implemented:
            if row is None:
                findings.append(
                    Finding(
                        f"{obligation} has no check declaring it in `implements` and no row in the "
                        "section 2.1 registry. An obligation in neither state is indistinguishable "
                        "from one nobody remembered, which is the gap section 2.1 recorded as "
                        "Unenforced",
                        "docs/testing/SECURITY_TEST_REGISTER.md",
                    )
                )
            elif row.state == "DEFERRED":
                if row.prerequisite is None:
                    findings.append(
                        Finding(
                            f"{obligation} is deferred with no prerequisite. A deferral with nothing "
                            "to re-test is an exemption",
                            ctx.rel(path),
                            row.line,
                        )
                    )
                elif row.prerequisite.satisfied(ctx):
                    written = f" {', '.join(inert)} is written but inert" if inert else ""
                    findings.append(
                        Finding(
                            f"{obligation} is deferred on {row.prerequisite.value!r}, which now "
                            f"holds, and nothing discharges it.{written} B-07B's deadline is the "
                            "same pull request as the artifact, never after: the analysis ships "
                            "with the code it analyses",
                            ctx.rel(path),
                            row.line,
                        )
                    )
            elif row.state == "IMPLEMENTED":
                detail = (
                    f" {', '.join(inert)} declares it and reports INERT, which is not a verdict"
                    if inert
                    else ""
                )
                findings.append(
                    Finding(
                        f"{obligation} is recorded IMPLEMENTED and nothing discharges it.{detail} "
                        "Marking a control operational because it is written down is what "
                        "AGENTS.md section 5 forbids",
                        ctx.rel(path),
                        row.line,
                    )
                )
        for check_id, stage in implemented:
            if required_stage is None or stage <= required_stage:
                continue
            findings.append(
                Finding(
                    f"{obligation} is implemented by {check_id} at stage {stage}, later than the "
                    f"stage {required_stage} section 3 assigns it. A check behind a stage that fails "
                    "or does not exist produces no verdict, and section 7 counts that as failed",
                    ctx.rel(path),
                    row.line if row else None,
                )
            )
        return findings

    def _judge_stages(self, ctx: Context, path: Path, rows: list[DeferralRow]) -> list[Finding]:
        """A deferred *stage* is due once its own prerequisite holds, exactly as an obligation is.

        The stage rows are the reason this is separate. They carry no register id - they are whole
        suites, not obligations - so the loop above cannot see them, and they were the second row
        section 2.1 recorded as Unenforced. Each stage now has a row with a distinct prerequisite
        keyed to a distinct artifact (a package, a migration, a service), so stage 3 coming due cannot
        activate or mask stage 4 or stage 5. The test is the same as for an obligation: the
        prerequisite holds and no check occupies that stage.
        """
        from ..pipeline import pipeline_checks

        occupied = {check.stage for check in pipeline_checks() if check.implements}
        live = {
            check.stage
            for check in pipeline_checks()
            if not check.would_be_inert(ctx) and check.stage
        }
        findings: list[Finding] = []
        for row in rows:
            if row.state != "DEFERRED" or row.obligations or not row.stages:
                continue
            if row.prerequisite is None or not row.prerequisite.satisfied(ctx):
                continue
            for stage in row.stages:
                if stage in occupied or stage in live:
                    continue
                findings.append(
                    Finding(
                        f"stage {stage} is deferred on {row.prerequisite.value!r}, which now holds, "
                        "and no check runs at that stage. A stage in the section 3 ordering that "
                        "enforces nothing is a gate in name",
                        ctx.rel(path),
                        row.line,
                    )
                )
        return findings


CHECKS: tuple[Check, ...] = (
    BlockerConsistencyCheck(),
    ClosedBlockerCheck(),
    ObligationCompletenessCheck(),
)
