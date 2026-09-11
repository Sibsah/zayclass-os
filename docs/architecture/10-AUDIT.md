# 10 — Audit Architecture

Status: Proposed
Traces to: MASTER_PRODUCT_SPEC.md — AUDIT LOGGING, RESULT INTEGRITY, PLATFORM SUPPORT, AI-GENERATED CODE

## 1. Requirement

"Record sensitive events including: Login/security events, Permission changes, Score changes,
Result submission, Result approval, Result publication, Result amendment, Payments, Expenses,
Financial approvals, Query issuance/response, Critical configuration changes, Bulk exports,
Platform support access."

"Capture appropriate: Actor, Tenant, Action, Entity, Entity ID, Timestamp, Old/new values where
appropriate, Request/device metadata where appropriate, Reason/reference."

"Ordinary users cannot modify audit history. Design for future tamper-evident/append-only
external audit storage." (AUDIT LOGGING)

Also forbidden: allowing any agent to "Circumvent audit logs" (AI-GENERATED CODE).

## 2. Position in the request

Audit is written inside the business transaction, not after it.

```mermaid
sequenceDiagram
    participant S as Service
    participant P as Policy
    participant DB as PostgreSQL

    S->>P: authorize
    P-->>S: allow
    S->>DB: BEGIN
    S->>DB: business writes
    S->>DB: INSERT audit_event
    S->>DB: INSERT outbox_event
    S->>DB: COMMIT
```

Consequence: an operation cannot succeed without its audit record, and a failed operation leaves
no misleading trail. Denied attempts on sensitive operations are also audited, separately,
because repeated denials are a signal.

## 3. Record shape

| Field | Notes |
|---|---|
| `id` | Monotonic sequence, used for chain ordering |
| `school_id` | Tenant, nullable for platform events |
| `actor_user_id` | Nullable for system actions |
| `actor_kind` | `tenant_user`, `platform_principal`, `system`, `integration`. `tenant_user` covers every principal acting inside a school through a `SchoolMembership`, staff and non-staff alike; `platform_principal` is the control-plane type of ADR-0016 §1. The two are never interchangeable, and an event must not be recorded as `tenant_user` because a platform principal was acting under a support grant — that case is `platform_principal` plus `impersonated_by` |
| `impersonated_by` | Set when a platform principal acts under a support grant |
| `action` | Registered codename, `<domain>.<action>` |
| `entity_type`, `entity_id` | Target object |
| `old_values`, `new_values` | Changed fields only, redacted per policy |
| `request_context` | Request id, IP, user agent, session id, correlation id |
| `reason` | Required for a defined set of actions |
| `occurred_at` | UTC |
| `prev_hash`, `entry_hash` | Chain fields |

Value capture rules:

- Only changed fields, not whole objects, so the log stays readable and small.
- Never store credentials, tokens, MFA secrets, full payment instrument data, or exam answer
  keys. A field-level redaction policy is declared per action and enforced by test.
- Message bodies and health or safeguarding content are referenced, not copied. The audit log
  records that a restricted record was read, not its contents.

## 4. Tamper evidence

Each row stores `prev_hash`, the previous row's `entry_hash`, and `entry_hash`, a hash over the
row's canonical content plus `prev_hash`. Any silent edit or deletion breaks the chain and is
detectable by a verification job.

Chain scope: per shard key of tenant plus a periodic boundary, so verification is parallelizable
and one tenant's volume does not serialize behind another's.

Database-level protections:

- The application role has `INSERT` and `SELECT` on the audit table, and no `UPDATE` or `DELETE`.
  This is a grant, not a convention, so ORM misuse cannot bypass it.
- A trigger rejects modification attempts and records the attempt.
- Periodic verification recomputes the chain and alerts on mismatch.

"Design for future tamper-evident/append-only external audit storage" (AUDIT LOGGING) is
satisfied by an export path that ships signed batches to write-once external storage. Not
enabled in V1; the interface exists so enabling it later is configuration, not redesign.

Honest limitation: hash chaining detects tampering, it does not prevent an attacker with
sufficient database privilege from rewriting the entire chain consistently. Prevention requires
the external append-only sink. This limitation is stated because the spec forbids overstating
security posture ("Do not claim the platform is 'unhackable'", SECURITY).

## 5. Action registry

Audit actions are declared alongside the permissions that authorize them, in each domain's
`audit.py`. Each declares: codename, severity, whether a reason is mandatory, and the redaction
policy for captured values.

Reason-mandatory actions include: result amendment, published-result republication, score
override, expense void or reversal, payment reversal, permission grant or revocation, MFA
disable for another user, support access grant, tenant suspension, and bulk export.

Requiring a typed reason is deliberate friction on exactly the operations where "who did this and
why" is asked months later.

## 6. Coverage by domain

| Domain | Audited actions |
|---|---|
| Identity | Login success and failure, lockout, MFA enroll and disable, password change, reset, session revoke, device add, step-up, impersonation start and end |
| Authorization | Role create, edit, assign, revoke; permission grant and revoke; scope change |
| Academics | Session and term creation, class and subject configuration, assignment changes |
| Assessment | Score entry, edit, delete attempt, scheme version change, grade scale change |
| Results | Submit, return, approve, revoke approval, publish, amend, republish, recalculation trigger |
| Finance | Invoice issue and void, payment record and verify and reverse, discount apply, expense create and approve and void, threshold change |
| Communication | Message share creation, announcement send, emergency announcement send |
| Staff query | Issue, respond, escalate, close, CC change |
| Examination | Exam configure, candidate eligibility change, attempt start and submit, question delivery, manual mark override |
| Question bank | Question create, edit, approve, retire; import upload, parse, approve; asset access |
| Documents | Generation and reissue of official documents |
| Storage | Sensitive-class download, bulk export |
| Configuration | Any critical school configuration change, feature flag change |
| Control plane | Tenant provision, suspend, cancel, purge; plan change; support grant lifecycle |

Note that question delivery during an exam is audited (EXAM/CBT SECURITY: "Submission audit
events"), which gives an investigable trail if extraction is suspected.

## 7. Access to audit data

| Reader | Access |
|---|---|
| Tenant administrator with audit permission | Their school's audit events, excluding platform-internal events |
| Tenant owner | Same, subject to permission |
| Consultant | Only if the school explicitly grants it |
| Ordinary staff | Their own security events only |
| Platform operator | Platform events, plus aggregate operational data; tenant audit content requires a support grant |

Audit reads are themselves audited for sensitive queries, because "who has been reading the
disciplinary trail" is a legitimate question.

Exports of audit data are permissioned, rate-limited, step-up protected and audited.

## 8. Retention

| Class | Retention |
|---|---|
| Security and authentication | Long, aligned to incident investigation needs |
| Academic integrity: scores, results, publications, amendments | Longest; academic records are challenged years later |
| Financial | Long, aligned to statutory expectations |
| Configuration | Long |
| Support access | Long |
| Routine reads | Shorter, volume-driven |

Exact periods are a legal and business decision, not an engineering one; recorded as an open
item in `13-CONTRADICTIONS-AND-ASSUMPTIONS.md` (item C-08).

**Pruning is disabled until that schedule is signed off in writing** (PD-031). The maintenance
job archives; it does not delete. Archival preserves the hash chain so old batches remain
verifiable, and the archive is itself append-only. Turning pruning on is a configuration change
gated on the signed schedule, not a default.

This is deliberately asymmetric. Retaining audit data longer than necessary is a storage cost and
a privacy question to answer later; deleting it early is unrecoverable and destroys exactly the
evidence an investigation needs. Until legal authority states a period, the safe direction is to
keep.

Restriction of personal data under PD-031 does not prune audit history. A restricted subject's
audit rows remain, with personal identifiers in payloads redacted per ADR-0017 while actor,
action, entity reference and chain fields stay intact.

An active retention hold whose scope covers an audit range blocks archival and pruning for that range
independently of the global setting (ADR-0021 §3). This matters after the schedule is signed and pruning
is enabled: the hold must still block, or the signed schedule becomes a way to age out held evidence on
a timer.

## 9. Operational surfaces

- Per-entity timeline: every consequential object shows its own history to authorized readers.
  This is the feature schools actually use, and it turns the audit log from a compliance artifact
  into a support tool.
- Security dashboard: failed logins, lockouts, MFA changes, permission escalations.
- Integrity dashboard: result amendments, score overrides, publication republications, exceptional
  access volume reported separately per access class (ADR-0019 §1), security notifications whose every
  external channel failed (ADR-0020 §6), and retention holds old enough to warrant review
  (ADR-0021 consequences).
- Restricted access register: Class A grants outstanding review, and the reads recorded under every
  class. Visible to the designated leads, not to general administrators.
- Support access register: every grant and every access under it, visible to the tenant.
- Chain verification status: last verified position and any mismatch.

## 10. Testing obligations

| Test | Asserts |
|---|---|
| Coverage | Every action in the registry produces exactly one audit row |
| Atomicity | Rolled-back operation leaves no audit row; committed operation always has one |
| Immutability | Application role cannot update or delete audit rows; trigger rejects attempts |
| Chain integrity | Verification detects an injected, altered or removed row |
| Redaction | No credentials, tokens, secrets or answer keys appear in any audit payload |
| Reason enforcement | Reason-mandatory actions fail without a reason |
| Tenant scoping | A tenant cannot read another tenant's or the platform's audit events |
| Impersonation attribution | Actions under a support grant record both the platform actor and the grant |
| Denied-attempt logging | Denied sensitive operations are recorded |
| Export controls | Audit export requires permission and step-up, and is itself audited |
| Retention | Archival preserves chain verifiability; no code path prunes audit rows while pruning is disabled (PD-031) |
| Held range | A held audit range is skipped by archival and pruning even when pruning is enabled (ADR-0021 §3) |
| Restriction | A restricted subject's audit rows survive; redaction removes personal identifiers without breaking the chain |
| No bypass | No service performs a registered auditable action without emitting the event |
