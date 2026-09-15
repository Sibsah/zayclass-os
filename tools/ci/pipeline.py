"""Pipeline entry point.

Run with:

    python3 -m tools.ci.pipeline

Exit status is 0 only if no check failed. INERT does not fail the build on its own - `PRE-001` is what
fails it if an inert check should have been running. That division is deliberate: this module decides
nothing about whether a control is adequate, it only aggregates and reports. The judgements live in
the checks, where they can be read next to the specification clause they implement.

Stage ordering follows `CI_GATES.md` section 3. The ordering is economic rather than security-related -
"every check below is required, and a later position confers no leniency" - so this runner executes
every stage regardless of earlier failures and reports the complete picture. A runner that stopped at
the first failure would hide the second, and a contributor fixing one problem at a time learns less
than one shown all of them.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .checks import (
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
from .framework import Check, CheckResult, Context, Finding, Status

STAGE_NAMES = {
    1: "Static: documents and secrets",
    2: "Architecture: registers and obligations",
    3: "Unit and integration suites",
    4: "Isolation and authorization suites",
    5: "Integrity and security suites",
    6: "Traceability and suite integrity",
    7: "Schema and migration safety",
    8: "Pipeline self-verification",
}


def all_checks() -> list[Check]:
    """The staged checks, in `CI_GATES.md` section 3 order.

    Does not include the final gate: `PRE-001` takes the other checks' results as input, so it can only
    be constructed once they have run. `pipeline_checks` is the list of everything a full run reports.
    """
    collected: list[Check] = []
    for module in (
        stage1_docs,
        provenance,
        architecture,
        registers,
        applicability,
        obligations,
        traceability,
        suites,
        selfcheck,
        preconditions,
    ):
        collected.extend(module.CHECKS)
    return sorted(collected, key=lambda c: (c.stage, c.check_id))


def final_gate(results: list[CheckResult] | None = None) -> Check:
    """`PRE-001`, which judges the others and therefore runs last."""
    return preconditions.InertPreconditionCheck(results or [])


def pipeline_checks() -> list[Check]:
    """Every check a full run reports, final gate included.

    `DOC-007` counts this, and it exists so that the count in a document, the count in the run summary
    and the list of checks are one number rather than three. Composing it from `all_checks` plus the
    gate - rather than a literal - is what stops it drifting the moment a check is added.
    """
    return [*all_checks(), final_gate()]


def write_baseline(ctx: Context) -> None:
    """Record the current register ids and coverage floors as the protected baseline.

    Separated from the checks and never called during a normal run. A pipeline that refreshed its own
    baseline would detect nothing: the removal it is meant to catch would be absorbed into the same
    commit that performed it. `CI_GATES.md` section 5.2 requires deletion to be a distinct event, so
    updating the baseline has to be a distinct act.
    """
    from .checks.registers import CoverageFloorCheck, all_rows

    baseline_dir = ctx.root / "tools" / "ci" / "baseline"
    baseline_dir.mkdir(parents=True, exist_ok=True)

    ids = sorted({row.id for row in all_rows(ctx)})
    registers_path = baseline_dir / "registers.json"
    existing_withdrawn: list[dict[str, str]] = []
    if registers_path.exists():
        existing_withdrawn = json.loads(registers_path.read_text(encoding="utf-8")).get(
            "withdrawn", []
        )
    registers_path.write_text(
        json.dumps(
            {
                "note": (
                    "Protected baseline for REG-003. Every register id that has existed. Removing "
                    "an id from a register without recording it under 'withdrawn' fails the build. "
                    "Regenerate deliberately, never as part of the change that removes a row."
                ),
                "ids": ids,
                "withdrawn": existing_withdrawn,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    floors = CoverageFloorCheck()._parse(ctx)
    (baseline_dir / "coverage_floors.json").write_text(
        json.dumps(
            {
                "note": (
                    "Protected baseline for REG-004, parsed from TEST_STRATEGY.md section 7. Floors "
                    "may be raised freely; lowering one requires an ADR and a deliberate update "
                    "here."
                ),
                "floors": floors.floors,
                "excluded": floors.excluded,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"baseline written: {len(ids)} register ids, {len(floors.floors)} coverage floors")


def run(ctx: Context, only_stage: int | None = None) -> tuple[list[CheckResult], int]:
    results: list[CheckResult] = []
    checks = [c for c in all_checks() if only_stage is None or c.stage == only_stage]

    current_stage: int | None = None
    for check in checks:
        if check.stage != current_stage:
            current_stage = check.stage
            label = STAGE_NAMES.get(current_stage, "Unnamed stage")
            print(f"\n=== Stage {current_stage}: {label} ===")
        try:
            result = check.run(ctx)
        except Exception as exc:
            result = CheckResult(
                check.check_id,
                Status.FAILED,
                f"check raised {type(exc).__name__}",
                [Finding(str(exc))],
            )
        results.append(result)
        print(f"  [{result.status.marker}] {check.check_id}  {result.summary}")
        if result.status is Status.INERT:
            print(f"          precondition: {result.precondition_text}")
        for finding in result.findings[:25]:
            print(f"          - {finding.render()}")
        if len(result.findings) > 25:
            print(f"          ... {len(result.findings) - 25} further findings")

    if only_stage is None:
        gate = final_gate(results)
        print(f"\n=== Stage {gate.stage}: {STAGE_NAMES[gate.stage]} (final) ===")
        gate_result = gate.run(ctx)
        results.append(gate_result)
        print(f"  [{gate_result.status.marker}] {gate.check_id}  {gate_result.summary}")
        for finding in gate_result.findings:
            print(f"          - {finding.render()}")

    failed = sum(1 for r in results if r.status is Status.FAILED)
    inert = sum(1 for r in results if r.status is Status.INERT)
    passed = sum(1 for r in results if r.status is Status.PASSED)

    print(
        f"\n{'-' * 78}\n"
        f"{passed} passed, {inert} inert, {failed} failed  "
        f"({len(results)} checks)\n"
        f"{'-' * 78}"
    )
    if inert and not failed:
        print(
            "\nINERT is not a pass. Those checks did not run, because what they assert against does\n"
            "not exist yet. B-07 is not closed by this pipeline alone; CI_GATES.md section 9 requires\n"
            "each control to be demonstrated against a hostile change before the gates may be\n"
            "described as operational."
        )
    return results, 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ZayClass OS gate pipeline")
    parser.add_argument("--root", default=".", help="repository root")
    parser.add_argument("--stage", type=int, default=None, help="run one stage only")
    parser.add_argument(
        "--write-baseline",
        action="store_true",
        help="record current register ids and coverage floors as the protected baseline",
    )
    parser.add_argument(
        "--json", dest="as_json", action="store_true", help="machine-readable output"
    )
    args = parser.parse_args(argv)

    ctx = Context(Path(args.root))

    if args.write_baseline:
        write_baseline(ctx)
        return 0

    results, code = run(ctx, args.stage)

    if args.as_json:
        print(
            json.dumps(
                [
                    {
                        "id": r.check_id,
                        "status": r.status.value,
                        "summary": r.summary,
                        "precondition": r.precondition_text or None,
                        "findings": [f.render() for f in r.findings],
                    }
                    for r in results
                ],
                indent=2,
            )
        )
    return code


if __name__ == "__main__":
    sys.exit(main())
