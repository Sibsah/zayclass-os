# 07 — Background Job Architecture

Status: Proposed
Traces to: MASTER_PRODUCT_SPEC.md — TECHNOLOGY, PLATFORM MONITORING, PART 4 SECURITY, EVENT SYSTEM, ACID

## 1. Requirement

Celery is mandated (TECHNOLOGY). Platform monitoring must track "Celery queues, Failed jobs"
(PLATFORM MONITORING). Document parsing must run in the background with isolation and without
executing uploaded content (PART 4 SECURITY).

## 2. Queue topology

Workload isolation by queue, so a slow or hostile workload cannot starve a critical one.

```mermaid
graph LR
    B[("Broker")]
    B --> Q0["security — security notification dispatch, exceptional-access alerts"]
    B --> Q1["critical — auth email, payment verification, exam integrity"]
    B --> Q2["notifications — push, email, SMS fan-out"]
    B --> Q3["general — recalculation, projections, derivatives"]
    B --> Q4["documents — parsing, OCR, PDF generation, isolated"]
    B --> Q5["reports — exports, broadsheets, analytics rebuilds"]
    B --> Q6["maintenance — reapers, retention, health probes"]
    S["Scheduler"] --> B

    Q0 --> W0["workers: dedicated, never shared with bulk work"]
    Q1 --> W1["workers: high concurrency, short timeout"]
    Q2 --> W2["workers: high concurrency, retrying"]
    Q3 --> W3["workers: moderate"]
    Q4 --> W4["workers: isolated, no egress, low concurrency, memory capped"]
    Q5 --> W5["workers: long timeout, low concurrency"]
    Q6 --> W6["workers: single, serialized"]
```

Rationale for the split: a 200-page scanned PDF must not delay a payment verification; an
export of ten thousand rows must not delay an absence alert; a malicious document must not run
next to anything that holds credentials.

The `security` queue is separate from `notifications` for the same reason, taken further. A backlog of
report exports or a fee-reminder fan-out must not delay a safeguarding alert, so security notifications
ride their own queue with their own workers (ADR-0020 §9). Backlog age on that queue is itself an
alerting condition rather than a capacity statistic: if security dispatch is behind, the deterrent value
of the alert is decaying while nobody has been told.

## 3. Task discipline

Every task obeys:

| Rule | Reason |
|---|---|
| Idempotent | Retries and at-least-once delivery are guaranteed to happen |
| Small payload of identifiers, not objects | Serialized model state goes stale and leaks data into the broker |
| Explicit tenant binding from payload | Prevents unscoped ORM access (`03-TENANCY.md` §4) |
| Bounded timeout, soft then hard | A task that never ends is a queue outage |
| Bounded retries with backoff and jitter | Prevents synchronized retry storms |
| Dead-letter on exhaustion | Failures must be visible, never silently dropped |
| No unbounded fan-out inside a task | Batch and chunk instead |
| No secrets in payloads | Broker contents are not a secret store |
| Structured logging with task id, tenant, correlation id | Debuggability across the async boundary |
| Authorization re-evaluated for user-initiated work | A permission may have been revoked between enqueue and execution |

The last point matters more than it looks: an export enqueued by a user who is demoted or
suspended before the worker picks it up must not complete with the old authority.

## 4. Tenant context in tasks

Tasks receive `school_id` explicitly and bind tenant context before any ORM use. A task that
touches tenant-scoped models without binding raises, matching the behaviour of the scoped
manager in a request. RLS also applies because the session variable is set on the worker's
connection inside the task transaction.

Platform-wide maintenance tasks that legitimately span tenants iterate school by school,
binding each in turn, rather than running one unscoped query. This keeps the isolation
mechanism intact even in batch work.

## 5. Transactional coupling

Never enqueue inside an open transaction and rely on the task seeing committed data. Two
patterns are used instead:

1. **Outbox**, the default for domain events. The event row is written in the business
   transaction; the dispatcher reads it after commit
   (`09-EVENTS-AND-OUTBOX.md`).
2. **`on_commit` enqueue**, for direct task scheduling that is not a domain event. If the
   transaction rolls back, nothing is enqueued.

Both prevent the classic failure where a receipt email is sent for a payment that was rolled
back.

## 6. Scheduled work

| Schedule | Task |
|---|---|
| Frequent | Outbox dispatch, notification delivery retries, webhook retry |
| Minutes | Exam attempt timeout enforcement, session expiry sweep |
| Hourly | Query deadline and escalation checks, reminder dispatch, integration health probes |
| Daily | Subscription renewal reminders, usage metering snapshots, storage reconciliation, quarantine sweep, orphan reporting, backup verification, retention-hold expiry evaluation, outstanding Class A review reporting |
| Weekly | Restore rehearsal on non-production, dependency vulnerability scan, audit chain verification, long-lived retention-hold review surfacing |
| Termly or session-scoped | Promotion assistance, archival projections |

Scheduling is centralized so that time-based behaviour is discoverable in one place rather
than hidden in ad hoc timers. Exam attempt timeout is enforced server-side by both the
scheduled sweep and per-request evaluation, because a candidate who simply stops making
requests must still be closed out correctly.

Two scheduled tasks deliberately do not destroy anything. Retention-hold expiry moves a hold to
`expired` and stops there; destruction still requires the separate tombstoning act with its own
two-person control (ADR-0021 §6). The orphan reaper and every lifecycle expiry consult the hold check
before deleting an object, in every storage class (ADR-0021 §3, `06-STORAGE.md` §8). A scheduled job is
exactly the wrong place to put an irreversible action behind a date somebody typed once.

## 7. Isolated document parsing

Question import handles untrusted files that may contain an entire unpublished examination and
may be actively hostile.

Isolation controls for the `documents` queue:

- Dedicated worker pool, separate deployment unit.
- **No outbound network access.** Blocks exfiltration and remote-content fetch by a crafted
  document.
- No access to payment, notification or provider credentials.
- Read access limited to the specific quarantined or vault object being processed.
- Hard memory and CPU caps, plus a wall-clock timeout, so a decompression bomb fails the task
  instead of the host.
- Parsers run with active content and macro execution disabled
  ("Parsing jobs must not execute uploaded code/macros", PART 4).
- Temporary files in a private ephemeral location, removed on success and on failure.
- Parser version recorded on the import batch, so behaviour changes are traceable
  (IMPORT VERSIONING).
- No third-party AI or OCR call without an approved data-processing policy
  (PART 4 SECURITY). Where OCR is offered, confidence is recorded and uncertain output never
  becomes an approved question automatically.

## 8. Long-running user-initiated work

Exports, broadsheet generation and bulk imports are asynchronous with a visible job record:

```mermaid
stateDiagram-v2
    [*] --> Queued
    Queued --> Running
    Running --> Succeeded
    Running --> Failed
    Failed --> Queued: retry
    Succeeded --> Expired: artifact TTL reached
```

The job record carries requester, tenant, parameters, progress, outcome and artifact
reference. Artifacts land in private storage and are fetched by signed URL
(`06-STORAGE.md` §5). Bulk exports are audited (AUDIT LOGGING).

Bulk CSV/Excel imports follow the spec's required shape: downloadable template, validation,
preview, error report, safe transactional import, duplicate handling
(SCHOOL ONBOARDING). Validation and preview happen before any write, and the write is one
transaction so a partial import cannot leave the school half-configured.

## 9. Result recalculation

The most correctness-sensitive background work. A score change can alter many students'
positions (RESULT SECURITY).

Approach:

- Recalculation is queued per cohort — class or arm, subject, term — and coalesced, so twenty
  score edits in a minute produce one recalculation rather than twenty.
- The task takes row locks on the affected result rows, recomputes through the single
  authoritative engine, and commits atomically (ACID).
- Concurrent recalculations for the same cohort are serialized by a Redis lock keyed on the
  cohort, with the database lock as the real guarantee.
- Published results are never recalculated in place. A change after publication goes through
  the amendment workflow and produces a new version
  (`02-DOMAIN-MODEL.md` §7).

## 10. Failure handling and observability

| Concern | Approach |
|---|---|
| Transient provider failure | Retry with exponential backoff and jitter, bounded attempts |
| Permanent failure | Dead-letter with full context; surfaced in the control plane |
| Poison message | Detected by attempt count; quarantined rather than retried forever |
| Queue backlog | Depth and age metrics with alert thresholds per queue |
| Worker loss | Late acknowledgement so an interrupted task is redelivered; combined with idempotency this is safe |
| Duplicate execution | Idempotency keys and unique constraints at the database |
| Silent failure | Forbidden; every terminal failure produces a record and, where user-visible, a notification |

Surfaced in the platform dashboard as required: Celery queue health, failed jobs, failed
emails, failed SMS, failed push, payment webhook failures, integration failures
(PLATFORM MONITORING).

## 11. Testing obligations

| Test | Asserts |
|---|---|
| Idempotency | Running each critical task twice produces one effect |
| Tenant binding | A task without tenant context fails rather than running unscoped |
| Rollback safety | A rolled-back transaction enqueues nothing and sends nothing |
| Authorization recheck | Revoked permission between enqueue and execution aborts the job |
| Parser isolation | The document worker cannot reach the network |
| Macro safety | Active content is never executed |
| Temp cleanup | Temporary files removed on success and failure |
| Recalculation correctness | Cohort ranks recomputed consistently after a score change |
| Recalculation concurrency | Simultaneous recalculations do not interleave or corrupt ranks |
| Publication protection | Recalculation cannot silently alter a published version |
| Dead-letter | Exhausted retries land in dead-letter with context |
| Coalescing | Rapid repeated triggers collapse into one recalculation |
| Import transactionality | A failing bulk import leaves no partial data |
| Hold-aware reaping | The orphan reaper and every lifecycle expiry skip objects under an active retention hold (ADR-0021 §3) |
| Expiry is not destruction | Retention-hold expiry moves state to `expired` and destroys nothing (ADR-0021 §6) |
| Security queue isolation | A saturated `reports` or `notifications` queue does not delay `security` dispatch (ADR-0020 §9) |
