# ADR-0009 — Immutable result publication with versioned amendments

Status: Accepted 2026-09-03 (`../architecture/14-ACCEPTANCE-CRITERIA.md` §7)
Date: 2026-09-02
Traces to: MASTER_PRODUCT_SPEC.md — RESULT WORKFLOW, RESULT INTEGRITY, RESULT SECURITY, AUDIT LOGGING, AI-GENERATED CODE

## Context

"Published results must not be silently overwritten. Corrections require controlled amendments and
audit history. Historical publication versions/configurations must remain reproducible."
(RESULT SECURITY)

"Published result must retain sufficient configuration/input snapshot/version references to reproduce
what was originally published." (RESULT INTEGRITY)

"Overwrite published result history" is forbidden for coding agents (AI-GENERATED CODE).

A published result is a document a family has already seen, may have printed, and may have submitted
to another institution. If the platform silently changes what it shows, the school cannot answer the
question "what did you tell us in March?" — and the platform has destroyed the evidence.

Reproducibility is harder than immutability. Storing the numbers is not enough: the grading scale,
assessment weights and configuration in force at publication time all shaped those numbers. A school
that changes its grade boundaries next term must not retroactively change last term's grades.

## Decision

Publication is an immutable, versioned, self-describing artifact.

1. **`ResultPublication` is append-only.** Publishing creates a record; it is never updated in place.
2. **Amendments create version N+1.** Version N remains readable with its own audit trail. Both
   versions are retrievable, and it is always visible that an amendment occurred
   (RESULT WORKFLOW: "Corrections require amendment workflows").
3. **Self-describing snapshot.** Each publication stores: session, term, class and arm scope, version
   number, published-by, published-at, a reference to the exact `AssessmentScheme` version, a
   reference to the exact `GradeScale` version, and a serialized snapshot of the configuration inputs
   that affected computation.
4. **Content hash.** A hash over the canonical serialization of the published figures provides
   tamper evidence: a stored or printed artifact can be re-derived and compared. It is explicitly
   **not** an access control — "Never pretend hashing replaces authorization" (RESULT INTEGRITY).
5. **Scheme and scale versions are frozen once referenced.** Editing an assessment scheme or grade
   scale that a publication references creates a new version rather than mutating the referenced one.
6. **Amendment is a workflow, not an edit.** Request, authorization, reason, recomputation,
   republication — each step permissioned, reason-bound and audited. Amendment permissions are
   MFA-gated and step-up protected (`../security/PERMISSION-MATRIX.md` §6).
7. **Publication is idempotent** and concurrency-controlled with row locks, so a retried job or two
   simultaneous approvals cannot produce two publications for the same scope and version
   (ACID: "Result publication races").
8. **No delete.** There is no permission and no code path to delete a result or a publication.

## Consequences

Positive:

- The school can always answer "what did we publish, when, and under which rules".
- A historical result can be re-derived and verified against its hash, which makes disputes
  resolvable with evidence rather than assertion.
- Changing this term's grading configuration cannot retroactively alter last term's published
  grades. This is a subtle bug class that this design eliminates structurally.
- Amendments are visible to the family, which is the honest behaviour. A correction that hides
  itself is a worse outcome than a correction that is acknowledged.

Negative, and accepted:

- Storage grows with versions and snapshots. Small relative to the value; result data is compact
  compared with the files already stored.
- Amendment is deliberately more work than an edit. That friction is the control.
- Schools accustomed to quietly fixing a report card will find this restrictive. The countervailing
  interest — a child's academic record being trustworthy — is stronger, and it is what a school is
  buying.
- Snapshot design requires care. Anything affecting computation must be captured, or reproducibility
  silently fails. A test verifies re-derivation from the snapshot alone.
- Versioned scheme and scale references complicate the data model relative to mutable configuration.

## Alternatives considered

| Alternative | Rejected because |
|---|---|
| Mutable publication with audit of changes | Audit records that history was rewritten; the original artifact is still gone. The spec forbids silent overwriting |
| Soft-delete and republish | Loses the original figures and the rules that produced them |
| Store rendered PDFs only, as the historical record | A rendered file is not queryable, not verifiable against inputs, and cannot be re-derived. Useful as an artifact, insufficient as the record |
| Recompute historical results on demand from current configuration | Directly produces retroactive grade changes. The failure mode this ADR exists to prevent |
| Full event-sourcing of the results domain | Would give reproducibility, at a large complexity cost across the whole domain. Versioned snapshots achieve the required property at the point where it is needed |

## Verification

- "Published result cannot be silently changed" (TESTING) — any in-place mutation attempt is
  rejected.
- Amendment produces version N+1; version N remains readable with its own audit trail.
- A publication can be fully re-derived from its stored snapshot, matching its content hash.
- Changing a grade scale or assessment scheme after publication does not alter the published figures.
- Concurrent publication attempts produce exactly one publication.
- No code path deletes a result or a publication.
- Amendment without a reason fails; amendment without step-up fails.
