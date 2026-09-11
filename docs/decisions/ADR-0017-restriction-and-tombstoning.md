# ADR-0017 — Restriction and tombstoning instead of deletion

Status: Accepted, amended by ADR-0021
Date: 2026-09-02
Decides: C-01 (`../architecture/13-CONTRADICTIONS-AND-ASSUMPTIONS.md`)
Implements: PD-031
Traces to: MASTER_PRODUCT_SPEC.md — ACADEMIC DATA MODEL, AUDIT LOGGING, EXPENSES, RESULT SECURITY, AI-GENERATED CODE

## Amendment

**ADR-0021** replaces the retention override in §4. The override was two nullable columns on the
restriction row, asserted by whoever performed the restriction at the moment of restriction — which is
frequently the actor with a motive to destroy the record. Retention is now an independent
`RETENTION_HOLD`, created by a separate act, automatic for safeguarding concerns and financial disputes,
and enforced at every destruction path rather than only at tombstoning.

## Context

"Historical information must never be destroyed by changing present settings."
(ACADEMIC DATA MODEL)

That is absolute in the spec, and it collides with data protection regimes that grant erasure rights.
The collision is sharpest here because the subjects are children: a guardian may request deletion of a
child's data while the school holds a statutory duty to retain academic records, and a safeguarding
record may be the very thing a request seeks to remove.

C-01 asked which side wins. The answer received is retention, with an override, and erasure satisfied
by restriction rather than destruction.

The technical difficulty is that three V1 mechanisms are built on the premise that history is
immutable. Hard deletion would break all three:

- The audit log is hash-chained (ADR-0007). Deleting a row breaks verification for every row after it.
- Result publications are immutable and must remain re-derivable from their own snapshots (ADR-0009).
- Financial records are voided or reversed, never removed (EXPENSES).

So "delete the student" is not a small operation. It is an operation that invalidates the integrity
guarantees the platform sells.

## Decision

There is no hard delete of personal data in the platform. Erasure obligations are met by
**restriction** plus **tombstoning**, with retention overriding erasure wherever a statutory or
safeguarding obligation applies.

1. **No destructive delete exists.** No permission, no service function, no API route and no admin
   action deletes a person, an enrollment, a result, a financial record or an audit row. This is
   enforced by architecture tests, not convention.

2. **Restriction is the erasure response.** A restricted subject is removed from operational use:
   excluded from lists, search, dashboards, exports, analytics, notifications and all routine access.
   The record is not readable through normal paths. Restriction is a state on the subject, applied
   through a permissioned, reason-bound, audited workflow.

3. **Tombstoning replaces identifiers.** On restriction, direct identifiers — name, contact details,
   photograph, address, guardian contact details — are replaced with a tombstone reference. What
   remains is the structural skeleton needed for integrity: the subject key, the enrollment periods,
   and the references other records point at. A result row keeps pointing at a subject that still
   exists; it does not become an orphan.

4. **Retention overrides erasure where an obligation applies.** Where a statutory retention duty or a
   safeguarding interest covers the data, it is retained in restricted form and is not tombstoned. The
   obligation is recorded with its basis, so the reason a record survived a request is auditable.
   Safeguarding overrides route through the restricted-category controls in ADR-0018.

   *Amended by ADR-0021.* This ADR recorded the override as two nullable columns on the restriction row,
   which meant the control was a field the erasure requester filled in themselves. The override is now an
   independent `RETENTION_HOLD` created by a separate act, and for safeguarding concerns and financial
   disputes it is created automatically.

5. **Audit history is never pruned by restriction.** Actor, action, entity reference, timestamp and
   chain fields stay intact. Personal identifiers inside `old_values` and `new_values` payloads are
   redacted in place, which preserves both the chain and the evidentiary value of the record. Redaction
   is itself an audited event.

6. **Audit pruning stays off until the retention schedule is signed.** PD-031 requires a written
   retention schedule from legal/DPO authority. Until it exists, the maintenance job archives and does
   not delete (`../architecture/10-AUDIT.md` §8). This is tracked as condition C-01.1.

7. **Published results survive restriction.** A publication stays re-derivable and hash-verifiable
   (ADR-0009). Its display resolves the subject through the tombstone, so a historical broadsheet
   remains internally consistent without re-exposing the restricted identity.

8. **Restriction is reversible; tombstoning is not.** Restriction can be lifted with authority and
   reason, which matters because restriction applied in error must be recoverable. Identifier
   replacement is irreversible by design — a reversible tombstone is not an erasure response at all.
   The two-step separation exists so that the reversible action can be taken immediately while the
   irreversible one waits for confirmation.

9. **Tenant deletion follows the same rule.** A school leaving the platform gets export, then
   restriction, then tombstoning on a defined schedule. It does not get an immediate purge, and
   subscription state can never trigger any of this (`../architecture/11-SUBSCRIPTIONS.md` §7).

## Consequences

Positive:

- Satisfies the spec's absolute preservation requirement and gives a defensible answer to an erasure
  request, without choosing one at the expense of the other.
- The audit chain, result immutability and financial ledger all keep their guarantees. No integrity
  mechanism has an exception carved into it.
- Restriction applied in error is recoverable, which is the realistic failure mode. Someone will
  restrict the wrong student.
- The reason a record survived an erasure request is recorded, which is what a regulator asks for.
- No orphaned foreign keys, so no class of referential bug that only appears months later.

Negative, and accepted:

- This is not erasure in the strictest reading. If a regulator or court requires actual destruction of
  specific data, a targeted redaction path must be designed and approved then, and it will need a
  mechanism for re-anchoring the audit chain across redacted rows. That work is deliberately not
  pre-built, because building it speculatively creates a destruction capability before there is a rule
  governing its use.
- Storage grows monotonically. Restricted and tombstoned records are never reclaimed. Acceptable:
  text and numeric records are small, and the associated files are the real cost, so file lifecycle
  under restriction needs explicit handling rather than inheriting the default.
- Restriction must be enforced in every read path. A single selector that forgets it re-exposes a
  subject. Mitigated by enforcing restriction in shared selectors alongside tenant scoping, so
  bypassing it requires bypassing both.
- Genuinely irreversible tombstoning means a mistaken tombstone cannot be undone. The two-step design
  and a required confirmation window are the mitigation.
- Explaining "restricted, not deleted" to a guardian who asked for deletion is a real conversation.
  Better to have it honestly than to claim deletion that did not happen.

## Alternatives considered

| Alternative | Rejected because |
|---|---|
| Hard delete on request | Breaks the audit chain, orphans results and financial records, and contradicts the spec's absolute preservation rule |
| Soft delete flag only | Leaves identifiers fully readable in the database and in every backup; not a meaningful response to an erasure request |
| Crypto-shredding: encrypt per subject, discard the key | Elegant, and it makes published results non-re-derivable and audit payloads unreadable, defeating ADR-0007 and ADR-0009. Worth revisiting only for file assets, where re-derivation is not required |
| Anonymize in place, no restriction state | Loses the ability to reverse a mistake and provides no operational exclusion before identifiers are gone |
| Defer the whole question to post-launch | Rejected in the original escalation: the data model depends on the answer, and retrofitting restriction into every read path is far more expensive than building it in |

## Verification

- No code path deletes a person, enrollment, result, publication, financial record or audit row.
- A restricted subject is absent from lists, search, exports, analytics and notifications.
- A tombstoned subject's identifiers are unreadable through every API path.
- Foreign keys referencing a tombstoned subject still resolve; no orphans.
- The audit hash chain verifies across restriction and redaction.
- Redaction removes personal identifiers from audit payloads while preserving actor, action and chain
  fields.
- A published result remains re-derivable and hash-verifiable after its subject is restricted.
- Restriction can be lifted with authority and reason, and the lift is audited.
- A retention hold blocks tombstoning while active, and its basis is recorded (ADR-0021).
- Audit pruning is disabled; no job deletes audit rows.
- Restriction is enforced in shared selectors, so a new endpoint inherits it by default.
