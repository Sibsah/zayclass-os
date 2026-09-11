"""`APP-001`: the canonical applicability map is total, known and fail-closed.

`docs/testing/APPLICABILITY.md` states the contract. The registers specify every obligation; the map
decides which of those are currently due; `ARC-014` decides which are evidenced. This check is the
first of those three transitions and the only one that is executable today.

It is deliberately total in both directions. A register id with no mapping is a silent exemption, and
a mapping for an id no register defines is a stale rule that would resurrect an obligation nobody
specified. Either one fails the build, because `APPLICABILITY.md` section 3 says neither is a
not-due.
"""

from __future__ import annotations

from ..applicability import (
    ApplicabilityError,
    applicable_clauses,
    evidence_is_protected,
    is_applicable,
    load_map,
    mapped_ids,
    present_capabilities,
    referenced_capabilities,
    register_obligation_ids,
)
from ..framework import Check, CheckResult, Context, Finding

MAP_REL = "tools/ci/baseline/applicability.json"


class ApplicabilityMapCheck(Check):
    """APP-001: every register obligation is mapped, and only to known capabilities.

    Five fail-closed directions. The first two are totality: an unmapped obligation and a mapping for
    an id no register defines. The rest close the granularity gaps that motivated splitting broad
    package capabilities into named primitives and compound rows into labelled clauses:

        A present capability no clause references. Marking it present would otherwise be a silent
        switch, and the reason granularity matters is that a present capability makes clauses due.

        An applicable clause with no protected evidence. Due-ness is not evidence, and a due clause
        that points at a document has discharged itself against prose.

        A compound clause whose evidence is not protected. Checking only the row's top-level evidence
        would let a clause that points at a document inherit a sibling clause's protection.
    """

    check_id = "APP-001"
    title = "Applicability map is total, known and fail-closed"
    stage = 2
    register_ids = ()
    spec_ref = "APPLICABILITY.md section 3; CI_GATES.md section 4"

    def run(self, ctx: Context) -> CheckResult:
        from .registers import all_rows

        rows = all_rows(ctx)
        register_ids = register_obligation_ids(rows)
        try:
            loaded = load_map(ctx)
            present = present_capabilities(ctx, loaded)
            applicable = {rid for rid in register_ids if is_applicable(rid, loaded, present)}
            bad_evidence = [
                (rid, clause)
                for rid in sorted(applicable)
                for clause in applicable_clauses(rid, loaded, present)
                if not evidence_is_protected(clause.evidence)
            ]
        except ApplicabilityError as exc:
            return self.fail("applicability map unusable", exc.findings)

        mapped = mapped_ids(loaded)
        findings: list[Finding] = [
            Finding(
                f"{rid} has no applicability mapping; an unmapped obligation is not a not-due row",
                MAP_REL,
            )
            for rid in sorted(register_ids - mapped)
        ]
        findings.extend(
            Finding(
                f"{rid} is mapped but no register row defines it; a stale mapping is an exemption "
                "that outlives its obligation",
                MAP_REL,
            )
            for rid in sorted(mapped - register_ids)
        )
        idle = sorted(present - referenced_capabilities(loaded))
        findings.extend(
            Finding(
                f"capability {name!r} is present but no obligation clause depends on it; a present "
                "capability makes clauses due, so one that gates nothing is either a missing "
                "mapping or a capability that should not be marked present",
                MAP_REL,
            )
            for name in idle
        )
        findings.extend(
            Finding(
                f"{rid}{'.' + clause.label if clause.label else ''} is applicable but its evidence "
                f"{clause.evidence!r} is not a protected test directory; a due clause cannot be "
                "discharged against a document",
                MAP_REL,
            )
            for rid, clause in bad_evidence
        )
        if findings:
            return self.fail(f"{len(findings)} applicability map gaps", findings)

        applied_clauses = sum(len(applicable_clauses(rid, loaded, present)) for rid in register_ids)
        return self.ok(
            f"{len(register_ids)} register rows mapped over {len(loaded.capabilities)} capabilities; "
            f"{len(applicable)} rows / {applied_clauses} clauses applicable "
            f"({len(register_ids) - len(applicable)} rows specified), "
            f"{len(present)} capabilities present"
        )


CHECKS: tuple[Check, ...] = (ApplicabilityMapCheck(),)
