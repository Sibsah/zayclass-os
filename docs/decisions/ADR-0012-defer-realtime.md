# ADR-0012 — Defer realtime transport to V2

Status: Accepted 2026-09-03 (`../architecture/14-ACCEPTANCE-CRITERIA.md` §7)
Date: 2026-09-02
Traces to: MASTER_PRODUCT_SPEC.md — TECHNOLOGY, ENGINEERING APPROACH, LOW BANDWIDTH, NOTIFICATION CENTER

## Context

"Appropriate realtime/WebSocket technology where justified" (ENGINEERING APPROACH) and
"WebSocket/realtime capability where justified" (TECHNOLOGY). Both phrasings condition realtime on
justification, and "Require evidence before increasing architectural complexity"
(ENGINEERING APPROACH) sets the bar.

Candidate realtime use cases in V1: notification badge updates, staff messaging, exam timer sync,
attendance dashboards, and live payment status.

Examined individually, each has a workable non-realtime answer:

| Use case | Non-realtime approach | Adequate? |
|---|---|---|
| Notification badge | Cheap counter endpoint, polled on navigation and at a modest interval | Yes |
| Staff messaging | Polling while a thread is open; notifications for new messages when it is not | Acceptable for V1; realtime is a UX improvement, not a correctness requirement |
| Exam timer | Server-authoritative time returned with each question response; client renders a countdown | Yes, and a persistent socket would not make the timer more trustworthy (ADR-0011) |
| Dashboards | On-demand refresh of precomputed aggregates | Yes |
| Payment status | Webhook updates state; client polls briefly after initiating payment | Yes, and status must come from server verification regardless (FINANCE) |

Target-market connectivity is also relevant. On intermittent mobile connections, persistent
WebSockets reconnect constantly, and reconnection storms cost both battery and data
(LOW BANDWIDTH). Polling degrades more gracefully than a socket that flaps.

## Decision

V1 ships without a realtime transport. Interactive freshness is achieved with:

- A cheap unread-count endpoint backed by a counter, not a table scan.
- Short-interval polling only while a view that needs it is open and focused, with backoff when
  the tab is idle.
- Durable notifications as the reliable path for anything a user must not miss
  (`../architecture/08-NOTIFICATIONS.md`).
- Server-authoritative exam timing carried in normal responses.

The architecture stays realtime-ready rather than realtime-dependent:

- ASGI-capable deployment, so adding a channel layer does not require re-platforming.
- The notification inbox is already the source of truth, so a future socket becomes a delivery
  channel rather than a new data path.
- Domain events already exist in the outbox, so a future push consumer subscribes to them without
  changes in the domains (ADR-0006).
- No client feature is designed to depend on push arrival.

## Consequences

Positive:

- No stateful connection tier to operate, scale, secure or authorize in V1. A WebSocket tier needs
  its own authentication, tenant binding and per-message authorization — a whole second attack
  surface with the same seven-layer requirements as HTTP.
- Better behaviour on unreliable networks.
- Simpler horizontal scaling: the app tier stays fully stateless.
- Effort goes into result integrity, exam security and financial correctness, which are the
  requirements that actually determine whether this product is trustworthy.

Negative, and accepted:

- Messaging feels less immediate than a chat application. Users will notice. This is a UX cost, not
  a correctness cost, and it is reversible.
- Polling produces baseline request volume. Bounded by focus-aware intervals, backoff, and cheap
  endpoints; measured rather than assumed.
- Dashboards are not live. Aggregates carry a visible "as of" timestamp, which is more honest than
  a number that looks live and is not.
- Adding realtime later means UI work that could have been done once. Accepted, because doing it
  now means operating a tier before there is evidence any customer needs it.

## Alternatives considered

| Alternative | Rejected because |
|---|---|
| Django Channels with WebSockets in V1 | Adds a stateful tier, a channel layer, and a second authorization surface before any evidence of need |
| Server-Sent Events | Lighter than WebSockets and still a long-lived connection per user; same reconnection cost on poor networks; a middle option to reconsider in V2 |
| Long polling | Holds a worker per waiting client, which is the worst scaling profile of the options |
| Third-party realtime service | Sends notification metadata to an external provider and adds cost and a data-processing question, for a V1 nicety |

## Revisit when

Any of the following is measured rather than anticipated:

- Polling load becomes a material share of request volume.
- Users report messaging latency as a blocking complaint in pilot schools.
- A future feature genuinely requires sub-second propagation — live collaborative marking, or live
  invigilation dashboards during CBT.

At that point the decision is a new ADR, and the likely first step is SSE for one-way push rather
than full bidirectional WebSockets, since almost every case here is server-to-client.
