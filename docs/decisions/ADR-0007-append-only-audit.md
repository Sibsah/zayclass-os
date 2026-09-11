# ADR-0007 — Append-only hash-chained audit log

Status: Accepted 2026-09-03 (`../architecture/14-ACCEPTANCE-CRITERIA.md` §7)
Date: 2026-09-02
Traces to: MASTER_PRODUCT_SPEC.md — AUDIT LOGGING, RESULT INTEGRITY, PLATFORM SUPPORT, AI-GENERATED CODE, SECURITY STANDARD

## Context

"Ordinary users cannot modify audit history. Design for future tamper-evident/append-only external
audit storage." (AUDIT LOGGING)

"Circumvent audit logs" is on the list of things no coding agent may ever be allowed to do
(AI-GENERATED CODE).

The audit log is the only record of who changed a score, who approved a result, who accessed a
child's record, and what a platform engineer did under a support grant. If it can be edited by
whoever wants to hide something, it provides no assurance at all — and worse, it provides false
assurance.

An ordinary audit table achieves nothing against the actor most likely to want history changed:
someone with application or database write access.

## Decision

A single append-only audit table with cryptographic chaining, written inside the business
transaction.

1. **Written in-transaction.** The audit row is inserted in the same transaction as the business
   change. An operation cannot commit without its audit record, and a rolled-back operation leaves
   no misleading trail.
2. **Append-only by database grant.** The application role has `INSERT` and `SELECT` only. No
   `UPDATE`, no `DELETE`. This is a grant, not a convention, so ORM misuse or a careless migration
   cannot bypass it. A trigger rejects modification attempts and records the attempt.
3. **Hash chained.** Each row stores `prev_hash` (the previous row's hash) and `entry_hash` (a hash
   over the row's canonical content plus `prev_hash`). Any silent edit or deletion breaks the chain.
4. **Periodically verified.** A scheduled job recomputes the chain and alerts on mismatch. A
   mismatch is a paging alert.
5. **Chain scoped** per tenant plus a periodic boundary, so verification parallelizes and one
   tenant's volume does not serialize behind another's.
6. **Export interface for external append-only storage** exists but is not enabled in V1. Enabling
   it later is configuration, not redesign — which is precisely what "design for future
   tamper-evident/append-only external audit storage" asks for.
7. **Redaction policy per action.** Credentials, tokens, MFA secrets, payment instrument data and
   exam answer keys are never captured. Message bodies and safeguarding or health content are
   referenced, not copied.

Details in `../architecture/10-AUDIT.md`.

## Consequences

Positive:

- Tampering is detectable rather than merely discouraged.
- Coverage is structural: an action that skips the audit write is caught by a registry test, so
  "circumventing the audit log" requires visibly removing a control rather than quietly omitting a
  call.
- Per-entity timelines become a genuine support and dispute-resolution tool, not just a compliance
  artifact. This is the part schools will actually use.
- Reason-mandatory actions — result amendment, score override, payment reversal, permission change,
  MFA disable, support access — make "who did this and why" answerable months later.

Negative, and accepted, stated plainly:

- **Hash chaining detects tampering. It does not prevent it.** An attacker with sufficient database
  privilege can rewrite the entire chain consistently. Genuine prevention requires the external
  append-only sink, which is deferred. Stating this is required by the spec's prohibition on
  overstating security posture (SECURITY STANDARD).
- Chain computation serializes writes within a chain scope. Scoping per tenant keeps contention
  bounded; a very high-volume single tenant may need finer scoping.
- Volume is significant. Retention tiering by class is required, and archival must preserve chain
  verifiability.
- Append-only means mistakes are permanent. A wrong audit entry is corrected by a subsequent
  entry, never by editing. This is correct and occasionally inconvenient.
- Value capture needs care. Storing whole objects would make the log unreadable and would leak
  sensitive content, so only changed fields are captured, under a declared redaction policy.

## Alternatives considered

| Alternative | Rejected because |
|---|---|
| Plain audit table | Editable by anyone with database write access, including the actor covering their tracks. Provides false assurance |
| Application-enforced immutability only | One ORM mistake or one migration bypasses it. The database grant is the durable control |
| Django-model history packages | Row-versioning oriented; no tamper evidence, no reason capture, no cross-domain action registry, no chain verification |
| Write-only-to-external-service immediately | External sink unavailability would either block business operations or lose records. The in-database log with an export path avoids both |
| Full external append-only store in V1 | Additional cost and operational complexity before there is a customer. The interface is designed now so the decision stays open |
| Signed entries with per-tenant keys | Stronger, and adds key management and rotation complexity. Reasonable V2 upgrade on top of the chain |

## Verification

- Rolled-back operation leaves no audit row; committed operation always has one.
- The application role cannot update or delete audit rows; the trigger rejects attempts.
- Verification detects an injected, altered or removed row.
- No credentials, tokens, secrets or answer keys appear in any audit payload.
- Reason-mandatory actions fail without a reason.
- A tenant cannot read another tenant's or the platform's audit events.
- Actions under a support grant record both the platform actor and the grant.
- Archival preserves chain verifiability.
- Every action in the registry produces exactly one audit row.
