# ADR-0006 — Transactional outbox for domain events

Status: Accepted 2026-09-03 (`../architecture/14-ACCEPTANCE-CRITERIA.md` §7)
Date: 2026-09-02
Traces to: MASTER_PRODUCT_SPEC.md — EVENT SYSTEM, ACID, INTEGRATION ARCHITECTURE

## Context

"Notifications/integrations/analytics may subscribe. Avoid an uncontrolled event architecture;
maintain transactional consistency, using an outbox pattern where needed." (EVENT SYSTEM)

The naive implementation publishes events inline: a service commits a payment and immediately calls
the notification code or a message broker. Two failure modes follow, both of which occur in
practice:

- Publish before commit, transaction rolls back: a parent receives a receipt for a payment that
  does not exist.
- Commit succeeds, publish fails: the payment exists and nobody is notified, and no record shows
  that a notification was owed.

Both are unacceptable in a system where events drive guardian notifications, result publication
alerts and financial records.

## Decision

Domain events are inserted into an `outbox_event` table inside the same database transaction as the
business change and the audit record. A separate dispatcher process claims committed rows and
invokes registered handlers.

Properties:

1. No event without its business change, and no business change without its event. They share one
   transaction.
2. No side effect before commit. The dispatcher only ever sees committed rows.
3. At-least-once delivery. Every handler must therefore be idempotent, keyed on
   `(event_id, handler_name)` with a unique constraint recording completion. This is a requirement
   on handlers, not an aspiration.
4. Concurrent dispatchers use `SELECT ... FOR UPDATE SKIP LOCKED`, so throughput scales without
   double-claiming.
5. Events are versioned (`schema_version`) and carry identifiers and minimal facts, never full
   object graphs and never sensitive content.
6. Handler registration is declarative and the graph is asserted acyclic by an architecture test.
7. Handler failure does not roll back the publisher. It retries with backoff, then dead-letters
   with context, and the failure is visible in the control plane.

Details in `../architecture/09-EVENTS-AND-OUTBOX.md`.

## Consequences

Positive:

- Exactly the transactional consistency the spec asks for, using PostgreSQL rather than a
  distributed protocol.
- No external broker in V1. Redis carries task queues; durable event state lives in PostgreSQL,
  which is already backed up and already transactional.
- Events are inspectable. Debugging "why was no notification sent" is a query.
- Replay is possible for rebuilding analytics projections.
- Handlers are decoupled from publishers, so analytics and notifications can be added without
  touching domain services.

Negative, and accepted:

- Dispatch latency of up to the polling interval. Acceptable: no requirement in this domain needs
  sub-second event propagation, and the interval is configurable.
- The outbox table is write-heavy and needs pruning. Dispatched rows are retained for a bounded
  debugging window then removed; the audit log, not the outbox, is the permanent record.
- A stalled dispatcher silently stops all reactions. Mitigated by a backlog-age metric with a paging
  alert.
- At-least-once semantics push idempotency onto every handler. This is real work and is enforced by
  test.
- Replay is dangerous if unguarded. A replay that re-sends last term's result notifications to every
  parent would be a serious incident. Replay therefore runs in a mode that hard-disables
  user-visible side effects and may only rebuild projections.

## Alternatives considered

| Alternative | Rejected because |
|---|---|
| Inline synchronous publication | Sends notifications for rolled-back transactions, or loses events on failure. The exact problem the spec warns about |
| Django signals | Fire in-process on save, inside or outside transactions unpredictably, with no durability, retry, ordering or visibility. Actively encourages the "uncontrolled event architecture" the spec forbids |
| `transaction.on_commit` callbacks | Better than signals, but the callback is lost if the process dies after commit. No durability, no retry, no record |
| External broker (Kafka, RabbitMQ) with dual write | Reintroduces the atomicity problem between the database and the broker, plus a new operational component. Not justified at this scale |
| Change data capture from the WAL | Powerful, and couples event semantics to physical table structure while adding significant operational complexity |

## Revisit when

Event volume or fan-out exceeds what a polling dispatcher over PostgreSQL handles comfortably, or an
external consumer outside the deployment needs a durable stream. The outbox remains the source of
truth in that case; a broker becomes one more consumer, which is a clean migration path rather than
a rewrite.
