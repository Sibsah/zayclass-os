# ADR-0008 — Ranking is derived server-side and never writable

Status: Accepted 2026-09-03 (`../architecture/14-ACCEPTANCE-CRITERIA.md` §7)
Date: 2026-09-02
Traces to: MASTER_PRODUCT_SPEC.md — RESULT SECURITY, RESULT INTEGRITY, BROADSHEET, GRADING, ACID, AI-GENERATED CODE

## Context

"Student ranking/position, when enabled, is calculated SERVER-SIDE from authoritative approved
values. There must not be a normal API allowing someone to directly type/change calculated overall
position. Changing a score can change multiple students' positions, so affected ranking must be
consistently recalculated." (RESULT SECURITY)

"Directly edit calculated rank" is on the forbidden list for coding agents (AI-GENERATED CODE).

Position matters enormously in this market. It appears on report cards, it is discussed by parents,
and it creates direct pressure on staff to adjust it. A writable rank field is not a convenience —
it is the mechanism by which academic records get quietly falsified.

There is also a correctness problem independent of malice: rank is a property of a cohort, not of a
student. One score change can reorder many students. Any design that treats rank as a per-student
attribute will drift out of correctness through ordinary use.

## Decision

Rank is a pure function of approved scores, the assessment scheme version, the grade scale version,
and the school's configured tie rules. It is computed by the results engine and by nothing else.

1. **No writable rank anywhere.** No API accepts a position value. No serializer exposes a writable
   rank field. No admin form. No management command. No import path. There is no permission for it
   in `../security/PERMISSION-MATRIX.md`, because a permission would imply an endpoint.
2. **Materialization is allowed; authorship is not.** A computed rank may be stored for query
   performance, written exclusively by the engine inside its transaction.
3. **Cohort recalculation on change.** A score change recalculates the entire affected ranking
   cohort — the class or arm, subject and term combination — in one transaction, with
   `SELECT FOR UPDATE` on the affected result set (ACID: "Position calculation inconsistencies").
4. **Deterministic ties.** Tie behaviour is school configuration (GRADING: "Tie behavior"), and the
   ordering used to resolve ties is fully specified. No reliance on database row order. The same
   inputs always produce the same output.
5. **One engine, two renderings.** Report cards and broadsheets call the same function
   (BROADSHEET: "Never implement independent calculation rules"). A test asserts figure-for-figure
   equality across both outputs for the same cohort.
6. **Ranking may be disabled.** Some schools deliberately do not rank. Disabling is a first-class
   configuration state, not a UI toggle hiding a computed value.
7. **Inputs are correctable, outputs are not.** If a rank is wrong, the score is wrong. Correcting
   the score through the proper workflow recalculates the rank. That is the only path.

## Consequences

Positive:

- Position cannot be falsified through any normal interface. Changing it requires changing an
  approved score, which is itself permissioned, reason-bound and audited.
- Ranking is always internally consistent, because it is always derived from current approved
  values rather than maintained incrementally.
- Report card and broadsheet cannot disagree, which is a common and embarrassing class of bug.
- Reproducibility: with the scheme version, grade scale version and configuration snapshot recorded
  on the publication, a historical rank can be re-derived and verified
  (`../architecture/02-DOMAIN-MODEL.md` §7).

Negative, and accepted:

- Recalculation cost. A late score change near publication recomputes a cohort. Bounded by cohort
  size, which is a class rather than a school, and run as a job for large scopes.
- Lock contention during term-end bursts. Mitigated by narrow lock scope, short transactions and a
  dedicated critical queue.
- No manual override, ever. A school that wants to hand-adjust a position cannot. That is the
  intent, and it will occasionally be resisted. The correct response is to fix the underlying score
  through the amendment workflow, where it is visible.
- Tie configuration must be decided per school during onboarding rather than left implicit.

## Alternatives considered

| Alternative | Rejected because |
|---|---|
| Writable rank field with audit | Audit records that falsification happened; it does not prevent it. The spec forbids the API outright |
| Rank computed in the client for display | Client-side calculation cannot be trusted and would diverge from the broadsheet |
| Incremental rank maintenance on each score change | Drifts out of correctness; concurrent updates interleave; cohort-level correctness is not achievable per row |
| Separate calculation paths for report card and broadsheet | Explicitly forbidden by BROADSHEET; guarantees eventual divergence |
| Privileged override permission for the principal | Creates the exact endpoint the spec prohibits. A legitimate correction is a score amendment, which already exists and is auditable |

## Verification

These gate release:

- No API, form, serializer, import path or command accepts a rank value. Asserted by inspection test
  across all write schemas.
- "Positions cannot be manually manipulated" (TESTING) — a direct write attempt is rejected.
- Changing one student's score updates all affected students' positions in the cohort.
- Tie configuration produces deterministic, repeatable output.
- Broadsheet and report card figures match exactly for the same cohort.
- Concurrent score submissions do not produce inconsistent rankings.
- Disabling ranking removes it from all outputs without altering scores.
- A published historical rank can be re-derived from the publication snapshot.
