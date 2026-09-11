# 09 — Event and Outbox Architecture

Status: Proposed
Traces to: MASTER_PRODUCT_SPEC.md — EVENT SYSTEM, ACID, INTEGRATION ARCHITECTURE

## 1. Requirement

"Important domain events should be representable such as: student.enrolled, payment.received,
payment.failed, result.submitted, result.approved, result.published, attendance.absent,
assignment.submitted, query.overdue. Notifications/integrations/analytics may subscribe. Avoid
an uncontrolled event architecture; maintain transactional consistency, using an outbox pattern
where needed." (EVENT SYSTEM)

The warning against an "uncontrolled event architecture" is the important part. Events that
fire outside the transaction, or that carry unversioned payloads, or that let any module react
to anything, produce a system nobody can reason about.

## 2. Transactional outbox

```mermaid
sequenceDiagram
    participant S as Service
    participant DB as PostgreSQL
    participant D as Dispatcher
    participant H as Handlers

    S->>DB: BEGIN
    S->>DB: business writes
    S->>DB: audit event
    S->>DB: INSERT outbox_event
    S->>DB: COMMIT
    Note over DB: business change and event are atomic
    D->>DB: claim undispatched batch (SKIP LOCKED)
    D->>H: dispatch to registered handlers
    H-->>D: ack or raise
    D->>DB: mark dispatched or increment attempts
```

Guarantees:

- **No event without its business change.** They share one transaction.
- **No business change without its event.** Same reason.
- **No side effect before commit.** The dispatcher only sees committed rows, so no email is
  sent for a rolled-back payment.
- **At-least-once delivery.** Therefore every handler must be idempotent. This is stated as a
  requirement, not a hope.

Dispatcher uses `SELECT ... FOR UPDATE SKIP LOCKED` so multiple dispatcher workers can run
concurrently without double-claiming.

## 3. Event contract

```text
event_id        uuid          unique, used for handler idempotency
event_type      string        <domain>.<entity>_<past_tense_verb>
schema_version  int           incremented on breaking payload change
school_id       uuid|null     null for platform events
occurred_at     timestamp     business time, UTC
actor           reference     principal or system
payload         jsonb         identifiers and minimal facts
correlation_id  uuid          request or job that caused it
```

Payload rules:

- Identifiers and minimal facts only. No full object graphs, because handlers must read current
  state rather than trust a stale snapshot.
- **No sensitive content.** No score values, no message bodies, no financial account details,
  no question content. Payloads reach logs, analytics and integrations; they are not a safe
  place for confidential data.
- Additive changes bump nothing; breaking changes bump `schema_version` and both versions are
  supported until all handlers migrate.

## 4. Event catalogue

The spec's named events, plus those the architecture requires:

| Event | Publisher | Typical consumers |
|---|---|---|
| `enrollment.student_enrolled` | enrollment | notifications, analytics, finance |
| `enrollment.student_promoted` | enrollment | analytics, documents |
| `finance.payment_received` | finance | notifications, analytics, receipt generation |
| `finance.payment_failed` | finance | notifications, control plane health |
| `finance.invoice_issued` | finance | notifications, analytics |
| `finance.expense_approved` | finance | analytics, audit surfacing |
| `assessment.scores_submitted` | assessment | results recalculation, notifications |
| `results.result_submitted` | results | notifications, workflow |
| `results.result_approved` | results | notifications, workflow |
| `results.result_published` | results | notifications, documents, analytics |
| `results.result_amended` | results | notifications, audit surfacing |
| `attendance.student_absent` | attendance | notifications to guardians, analytics |
| `learning.assignment_submitted` | learning | notifications, analytics |
| `examination.attempt_submitted` | examination | marking, analytics |
| `staffquery.query_issued` | staffquery | notifications |
| `staffquery.query_overdue` | staffquery | notifications, escalation |
| `communication.message_shared` | communication | notifications |
| `questionbank.import_completed` | questionbank | notifications to uploader |
| `identity.mfa_disabled` | identity | security notification, audit surfacing |
| `subscription.status_changed` | control plane | tenant gating, notifications |

Naming is `<domain>.<entity>_<past tense>`. Events describe what happened, never what should
happen next; an event named `send_email` would be a command wearing an event's clothes.

## 5. Handler registration and boundaries

Handlers register declaratively for specific event types. Rules:

1. A handler may not publish an event that re-triggers its own chain. Cycles are detected by an
   architecture test over the declared registration graph.
2. A handler must be idempotent, keyed on `(event_id, handler_name)` with a unique constraint
   recording completion.
3. A handler must not assume ordering across event types. Where order matters, the consumer
   reads current state rather than replaying a sequence.
4. A handler failure does not roll back the publisher. It retries, then dead-letters, and the
   failure is visible.
5. Handlers run in the queue appropriate to their workload, so a slow analytics projection does
   not delay a guardian absence alert (`07-BACKGROUND-JOBS.md` §2).

## 6. Consumers

| Consumer | Purpose |
|---|---|
| Notification orchestrator | Turns events into notifications (`08-NOTIFICATIONS.md`) |
| Analytics projector | Builds read models for dashboards, avoiding cross-domain joins |
| Integration dispatcher | Outbound calls to external providers |
| Audit surfacer | Promotes selected events into operator-visible timelines |
| Control plane metering | Usage snapshots for subscription billing |
| Future webhook egress | Per-school outbound webhooks, signed, retried, rate-limited |

Analytics deserves emphasis: dashboards read projections, not domain tables. This is what keeps
`analytics` from becoming a module that joins every other module's tables and freezes the
boundaries in place (`01-MODULE-BOUNDARIES.md` §11).

## 7. Ordering, replay and retention

- Ordering is guaranteed only per aggregate, by outbox id. Global ordering is not offered
  because it is not needed and would be a bottleneck.
- Replay is supported for projection rebuilds. Replay is explicitly gated: it may rebuild read
  models, and it may not re-trigger user-visible side effects such as sending messages. A replay
  that emails every parent about last term's results would be a serious incident.
- Retention: dispatched events are retained for a bounded window for debugging and replay, then
  pruned. The audit log, not the outbox, is the permanent record (`10-AUDIT.md`).

## 8. Relationship to audit

They are different mechanisms with different purposes, and conflating them is a common mistake:

| | Outbox event | Audit event |
|---|---|---|
| Purpose | Trigger reactions | Prove what happened |
| Lifetime | Bounded, prunable | Long, retention-governed |
| Mutability | Consumed and pruned | Append-only, hash-chained |
| Payload | Minimal facts, no sensitive data | Old and new values where appropriate |
| Consumers | Handlers | Auditors, investigators, operators |

A single consequential operation writes both, in the same transaction.

## 9. Failure modes and mitigations

| Failure | Mitigation |
|---|---|
| Dispatcher stalls | Backlog age metric with alerting; multiple dispatcher workers |
| Handler always fails | Bounded retries then dead-letter with context; visible in control plane |
| Duplicate delivery | Handler idempotency keys with unique constraint |
| Payload schema drift | Versioned payloads; consumers pin supported versions; contract tests |
| Event storm | Coalescing at the consumer; rate limits on fan-out |
| Sensitive data in payload | Schema review plus an automated test asserting forbidden field names are absent |
| Accidental side-effect replay | Replay mode flag that hard-disables user-visible effects |

## 10. Testing obligations

| Test | Asserts |
|---|---|
| Atomicity | Rolled-back transaction leaves no outbox row |
| Post-commit only | No handler observes uncommitted state |
| Idempotency | Duplicate dispatch produces one effect per handler |
| No cycles | Declared handler graph is acyclic |
| Payload hygiene | No sensitive field names present in any event payload |
| Tenant scoping | Handlers bind tenant context from the event and cannot cross tenants |
| Versioning | A consumer rejects an unsupported schema version rather than misreading it |
| Dead-letter | Exhausted retries recorded with full context |
| Replay safety | Replay rebuilds projections and sends nothing |
| Backlog alerting | Dispatcher stall raises an alert |
