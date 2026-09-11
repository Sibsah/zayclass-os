# ADR-0021 — Retention holds block erasure and destruction

Status: Accepted
Date: 2026-09-03
Amends: ADR-0017
Implements: PD-035
Traces to: MASTER_PRODUCT_SPEC.md — ACADEMIC DATA MODEL, AUDIT LOGGING, EXPENSES, FINANCIAL SECURITY, SAFEGUARDING, RESULT SECURITY

## Context

ADR-0017 established that no hard delete exists, that erasure is satisfied by restriction plus
tombstoning, and that "retention overrides erasure where an obligation applies" (§4). The override was
recorded as two nullable columns on the restriction row: `retention_basis` and `retention_until`.

That is not enough, and the gap is exploitable in the direction that matters. The override lives on the
restriction, so it is asserted by whoever performs the restriction, at the moment of restriction. The
person with a motive to destroy a record is often the person raising the request, and nothing in
ADR-0017 requires an obligation to be recorded *before* an erasure attempt. Consider:

- A bursar under investigation for a financial irregularity submits an erasure request on the guardian
  account tied to the disputed transactions.
- A guardian who is the subject of a safeguarding concern requests erasure of the child's records.
  ADR-0017 §4 and abuse case A-34 cover this only if somebody remembers to set the basis.
- A school in a fee dispute wants a student's financial history gone before a tribunal.
- A member of staff facing a query erases the records that evidence it.

In each case the control is a field somebody had to fill in correctly under pressure. A hold has to be
an independent record, created by a different act, at a different time, by a different authority than
the erasure it blocks.

The reverse failure also has to be avoided. Building a full legal case-management system in V1 would be
scope inflation that delays the modules a school cannot operate without. What V1 needs is a hold record
whose presence is enforced everywhere destruction could occur, so that a future case-management module
has something to attach to instead of requiring the data model to be reopened.

## Decision

A **Retention Hold** is a first-class, independently created, reason-bound record that blocks
tombstoning and any future destruction path for its subject and scope while it is active.

1. **The hold is its own record, not a field on the restriction.** `RETENTION_HOLD` references a subject
   (person, financial record, academic record, restricted record, audit range, or a whole tenant) and a
   scope. It is created by an act separate from any erasure request, and it survives independently of
   restriction state.

2. **Recognized bases**, per PD-035. The basis is a closed vocabulary, because a free-text basis is a
   basis nobody can query:

   | Basis | Typical origin |
   |---|---|
   | `safeguarding_concern` | An active concern exists (ADR-0018); may be created automatically |
   | `financial_dispute` | Disputed invoice, payment, refund or expense |
   | `legal_dispute` | Claim or contractual dispute involving the school |
   | `regulatory_retention` | Statutory retention period applies |
   | `audit_requirement` | Internal or external audit in progress |
   | `litigation_hold` | Litigation or investigation, actual or reasonably anticipated |
   | `other_lawful_obligation` | Requires a written justification and a named authority |

3. **Effect while active.** An active hold:
   - blocks the tombstoning step of ADR-0017 §3 for the subject in scope;
   - blocks tenant purge under ADR-0017 §9 and `../architecture/03-TENANCY.md` §9;
   - blocks object deletion, lifecycle expiry and orphan reaping for files in scope
     (`../architecture/06-STORAGE.md` §8);
   - blocks audit archival or pruning across the range in scope, which is already disabled globally by
     C-01.1 but must remain blocked for held ranges even after a retention schedule is signed;
   - blocks backup expiry for recovery points needed to reconstruct the held subject
     (`../deployment/BACKUP-AND-DR.md` §4).

4. **Restriction is not blocked.** A hold blocks destruction, not operational exclusion. A subject under
   hold can still be restricted, so a school can honour the operational part of an erasure request —
   removing the subject from lists, search, exports, analytics and notifications — while retaining what
   it must retain. This distinction is the whole reason ADR-0017 separated the two steps, and it is what
   lets the platform answer a data-subject request honestly.

5. **Refusal is explicit, reasoned and recorded.** An attempt to tombstone a held subject fails with a
   response naming the hold, its basis and its authority, and the refusal is itself an audited event.
   Silent no-ops are forbidden: an operator who believes they erased a record and did not is a worse
   outcome than a clear refusal. The refusal event is also the detection signal for A-40 and A-41 below.

6. **Release requires different authority than creation, and always leaves a record.** A hold is
   released by an explicit, reason-bound, audited act by a principal who did not create it, with the
   same two-person separation ADR-0017 §8 applies to tombstoning. Release emits a security notification
   under ADR-0020 §8. A hold whose `holds_until` date passes does not auto-release into destruction; it
   becomes `expired` and destruction still requires the separate tombstoning act with its own controls.

7. **Automatic holds where the platform already knows.** Creating a safeguarding concern creates a
   `safeguarding_concern` hold on the subject automatically (ADR-0018 §11 becomes an automatic hold
   rather than a manual field). Disputing an invoice or payment creates a `financial_dispute` hold.
   Automatic holds are the answer to the "somebody has to remember" problem: the common cases do not
   depend on memory.

8. **Holds are visible, and their existence is not always disclosable.** A hold is visible to
   administrators with the relevant permission and appears on the subject's record. Where the basis is
   `safeguarding_concern`, the hold's existence is subject to the same restricted-category rules as the
   concern itself (ADR-0018 §6): the hold is enforced without revealing why to a reader who may not know
   a concern exists. The enforcement layer therefore must be able to refuse without leaking the basis,
   returning a non-specific refusal to unprivileged actors and the full reason to authorized ones.

9. **V1 scope is the hold and its enforcement.** In scope: the record, the closed basis vocabulary,
   automatic creation for the two known cases, enforcement at every destruction path, refusal audit,
   two-person release, and the abuse tests. Out of scope for V1: matter management, document collection,
   custodian workflows, legal-team collaboration, preservation notices. The model must not make those
   impossible to add — hence a hold referencing a subject and scope rather than a boolean on a person.

## Consequences

Positive:

- The obligation exists before the erasure attempt rather than being asserted during it, which is the
  only ordering that resists a motivated actor.
- Automatic holds cover the two cases most likely to be abused without depending on anyone remembering
  a field.
- Refusals are recorded, so an attempt to destroy held evidence is itself evidence.
- Restriction still works, so a school can give a genuine partial answer to an erasure request instead
  of choosing between two unacceptable extremes.
- A future legal-hold or case-management module attaches to an existing model rather than requiring the
  data model to be reopened after data exists.

Negative, and accepted:

- Another cross-cutting check on every destruction path. A missed check is a silent bypass, so
  enforcement belongs in the same shared layer as tenant scoping and restriction filtering rather than
  in each caller (ADR-0017 §2 consequences).
- Holds will be created and never released, because releasing feels riskier than leaving it. Storage
  grows and subjects stay unerasable. Accepted, consistent with ADR-0017's monotonic-growth tradeoff,
  and mitigated by surfacing long-lived holds for review rather than by expiring them automatically.
- A school may use holds to defeat legitimate erasure requests. The basis vocabulary, the named
  authority, the audit trail and the review surface make that visible; the platform cannot adjudicate
  whether a claimed obligation is genuine, and should not pretend to.
- Non-disclosure of safeguarding-based holds means an administrator sometimes sees a refusal they cannot
  explain. That is the correct tradeoff: leaking the existence of a concern to the wrong person is the
  worse failure.
- Backup-expiry interaction is genuinely awkward: a hold can require retaining recovery points beyond
  their normal window, which affects cost and complicates lifecycle policy. Better than discovering that
  the only copy of held data aged out of a backup bucket.

## Alternatives considered

| Alternative | Rejected because |
|---|---|
| Keep `retention_basis` on the restriction row (ADR-0017 as written) | Asserted during the erasure attempt by the requester. Wrong actor, wrong time, and no record if omitted |
| Block all erasure unconditionally | Removes the platform's ability to honour any data-subject request, and the operational exclusion in ADR-0017 §2 exists precisely to avoid that |
| Full legal case-management module in V1 | Scope inflation ahead of the modules a school cannot run a term without. Deferred, but not designed out |
| Boolean `on_hold` flag on person records | Cannot express scope, basis, authority, duration or overlapping holds, and cannot cover financial rows, audit ranges or a tenant |
| Hold created by the same person, same act as the erasure request | The failure mode being defended against is precisely a single motivated actor |
| Auto-release on expiry directly into destruction | Turns a date typed once into an irreversible destruction trigger |
| Rely on backups as the safety net | Backups expire, are not queryable as evidence, and restoring a whole cluster to recover one held record is not a control |

## Verification

- Tombstoning a subject under an active hold is refused, the refusal names the hold to an authorized
  actor, and the refusal is audited.
- The refusal is non-specific to an actor who may not know a safeguarding concern exists, and specific
  to one who may.
- Restriction of a held subject succeeds; the subject disappears from list, search, export, analytics
  and notifications while the record survives.
- Tenant purge is refused while any hold covers any subject in the tenant.
- Object lifecycle expiry, orphan reaping and audit archival skip held scopes.
- Creating a safeguarding concern creates a hold automatically; disputing an invoice or payment does the
  same.
- Release by the creating principal is refused; release by a different authorized principal succeeds,
  is audited, and emits a security notification.
- An expired hold does not itself destroy anything; destruction still requires the separate tombstoning
  act.
- A subject may carry overlapping holds from different bases, and releasing one leaves the others in
  force.
- Enforcement lives in the shared destruction path, proven by an architecture test asserting no
  destruction entry point bypasses the hold check.
