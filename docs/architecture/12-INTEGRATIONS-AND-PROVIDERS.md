# 12 — Integration and Provider Architecture

Status: Proposed
Traces to: MASTER_PRODUCT_SPEC.md — INTEGRATION ARCHITECTURE, FINANCE, VIRTUAL CLASSROOM, FUTURE 50-YEAR ARCHITECTURE, CRITICAL SECURITY PRINCIPLE (SSRF), PLATFORM MONITORING

## 1. Requirement

"Use replaceable providers: PaymentProvider, NotificationProvider, StorageProvider,
MeetingProvider, CalendarProvider, SMSProvider, EmailProvider, AIProvider in future. Do not
permanently bind core data models to Google, Zoom, Paystack, etc." (INTEGRATION ARCHITECTURE)

"Use ExternalMeetingProvider, not 'GoogleMeetField'. Use PaymentProvider, not 'Paystack-only
architecture'." (FUTURE 50-YEAR ARCHITECTURE)

The requirement is not "wrap the vendor SDK". It is that no vendor concept may become a
business-domain concept. A column named `paystack_reference` is a permanent architectural
liability; a column named `provider_reference` with a `provider_key` beside it is not.

## 2. Ports and adapters

```mermaid
graph LR
    subgraph domain["domains / platform_core — owns the port"]
        S["Service"] --> PORT["Port: abstract interface<br/>domain vocabulary only"]
    end
    subgraph reg["Resolution"]
        PORT --> RES["Provider registry:<br/>per deployment, per school"]
    end
    subgraph adapters["integrations — adapters only"]
        RES --> A1["Adapter A"]
        RES --> A2["Adapter B"]
    end
    A1 --> EXT1["External API"]
    A2 --> EXT2["External API"]
```

The port is defined by the consumer, in the consumer's language. The adapter translates. The
direction of the dependency is the whole point: `integrations` depends on `domains`, never the
reverse (`01-MODULE-BOUNDARIES.md` §7).

## 3. Port inventory

| Port | Owner | Operations (domain vocabulary) |
|---|---|---|
| `PaymentProvider` | `domains.finance` | initialize charge, verify transaction, parse webhook, refund where supported |
| `EmailProvider` | `platform_core.notifications` | send message, parse delivery callback, report bounce |
| `SMSProvider` | `platform_core.notifications` | send message, report delivery status, report cost |
| `PushProvider` | `platform_core.notifications` | send to device token, report invalid token |
| `StorageProvider` | `platform_core.storage` | authorize upload, sign download, delete, copy, stat |
| `MeetingProvider` | `domains.learning` | create session link, revoke, describe |
| `CalendarProvider` | `domains.calendar` | publish event, update, withdraw |
| `DocumentRenderProvider` | `platform_core.documents` | render document from template and data |
| `AIProvider` | Future | draft, summarize, translate — advisory only |

`NotificationProvider` from the spec is decomposed into email, SMS and push, because they have
genuinely different semantics, costs and delivery guarantees. A single port would force the
lowest common denominator on all three.

## 4. Neutral data model

Rules that keep the vendor out of the schema:

1. No vendor name in any model, field, index, enum value, permission codename, event type or API
   contract. Enforced by a grep-based architecture test over `domains/` and `platform_core/`.
2. External references are stored as `(provider_key, provider_reference)` pairs, never as
   vendor-named columns.
3. Vendor-specific response data lives in a `provider_metadata` JSON field on the integration
   record, never spread across typed business columns.
4. Provider credentials live in secret storage keyed by provider and scope, never in the tenant
   schema next to business data, and never in source.
5. A meeting link is a `MeetingSession` with a URL and a provider key. "Other approved external
   HTTPS link" (VIRTUAL CLASSROOM) is a first-class provider — the manual one — so a school with
   no integration is still fully functional.

## 5. Provider resolution

Resolution order for a given port and school:

1. Per-school override, where the school holds its own provider account
2. Deployment default for the port
3. A `NullProvider` that fails loudly and is visible in monitoring, never a silent no-op

Per-school provider accounts matter for payments: fees flow to the school's own merchant
account, and platform subscription money flows to the platform's account
(`11-SUBSCRIPTIONS.md` §2). The same port serves both; the credential resolution differs. Mixing
those credentials would mix the money, which the spec forbids.

Configuration is validated at startup. A misconfigured provider is a startup failure or an
explicit degraded state, not a runtime surprise during a fee payment.

## 6. Webhook ingress

The most security-sensitive surface in this document. "Weak webhook validation" is named as a
vulnerability class to hunt for (CRITICAL SECURITY PRINCIPLE), and "Payment webhook cannot
double-credit" is a mandatory test (TESTING).

```mermaid
sequenceDiagram
    participant P as Provider
    participant W as Webhook endpoint
    participant DB as PostgreSQL
    participant Q as Queue
    participant H as Handler

    P->>W: POST signed payload
    W->>W: verify signature over raw body
    W->>W: check timestamp freshness
    W->>DB: INSERT WebhookDelivery (unique on provider + event id)
    Note over W,DB: duplicate insert -> already processed, ack
    W-->>P: 200 accepted
    W->>Q: enqueue processing
    Q->>H: process
    H->>P: server-side verification call
    H->>DB: apply effect in transaction, idempotency key enforced
```

Controls, each present for a reason:

| Control | Reason |
|---|---|
| Signature verified over the exact raw body before parsing | Parsing first allows canonicalization attacks |
| Timestamp freshness window | Blocks replay of an old valid message |
| Persist first, process asynchronously | The endpoint stays fast and the payload survives a crash |
| Unique constraint on `(provider_key, provider_event_id)` | Structural defense against double-credit |
| Independent server-side verification of amount, currency, reference and expected invoice | "Browser 'success' is never sufficient proof" (FINANCE); a forged or replayed notification must not create money |
| Currency match required | A cross-currency amount confusion is a real fraud vector |
| Handler transaction with its own idempotency key | Retry safety inside the effect, not only at the door |
| No authentication inferred from the webhook | The caller is anonymous and untrusted by definition |
| Rate limiting and payload size cap | Endpoint is public |
| Full audit of accept, reject and apply | Investigability |
| Unmatched or mismatched payloads quarantined for operator review, never auto-applied | Silent failure is worse than a queue of exceptions |

A webhook never grants a session, never selects a tenant from user-controlled body content
without verification against the stored transaction, and never trusts an amount it was told.

## 7. Outbound call safety

SSRF is explicitly listed as a class to look for. Outbound HTTP is centralized in one client
with mandatory controls:

| Control | Rule |
|---|---|
| Allowlist | Only configured provider hostnames; no arbitrary URLs from user input |
| Scheme | HTTPS only, certificate verification always on |
| Address filtering | Resolved IPs rejected if private, loopback, link-local or metadata ranges; re-checked at connect time to defeat DNS rebinding |
| Redirects | Not followed by default; if followed, each hop revalidated |
| Timeouts | Connect and read timeouts always set |
| Retries | Bounded, jittered, only on idempotent operations |
| Circuit breaker | Per provider, with state visible in monitoring |
| Response limits | Maximum body size; content type validated |
| Secret handling | Credentials never logged; request bodies redacted per provider policy |

User-supplied URLs — a school's meeting link, a webhook target for a future egress feature — are
validated against the same rules and are never fetched server-side merely because a user typed
them. A "verify this link" feature is exactly how SSRF enters a product like this.

## 8. Failure handling and observability

- Every provider interaction produces an `IntegrationCall` record: provider, operation, outcome,
  latency, error class, correlation id. Sensitive request and response content is redacted.
- Failures are classified: configuration error, authentication error, provider outage, invalid
  request, rate limited, timeout. The classification drives whether retrying is sensible.
- Failure rates, circuit state and webhook backlog are surfaced in the control plane, satisfying
  "Failed emails, Failed SMS, Failed push, Payment webhook failures, Integration failures"
  (PLATFORM MONITORING).
- Degradation is explicit. If SMS is down, notifications remain in the inbox and the failure is
  visible; nothing pretends to have been delivered (`08-NOTIFICATIONS.md` §7).
- A provider outage never blocks a core academic workflow. Results can be approved while email
  is down.

## 9. Replacing a provider

The test of this architecture is what a swap costs. Steps:

1. Implement the port in a new adapter.
2. Add credentials to secret storage.
3. Register the adapter and point the deployment or school at it.
4. Run the port's shared contract test suite against the new adapter.
5. Historical records keep their original `provider_key`, so old transactions remain
   interpretable and reconcilable.

No domain migration, no business logic change, no data rewrite. If a proposed swap requires any
of those, the boundary has been violated and the change should be rejected in review.

## 10. AI provider constraints

Recorded here because AI arrives as an integration and the spec's limits are strict: AI "must NOT
autonomously make unreviewed high-stakes decisions about: Discipline, Student ability, Admission,
Staff termination, Safeguarding, High-stakes grading" (AI FUTURE).

Architectural consequences, to be enforced when the port is implemented:

- The `AIProvider` port returns drafts and suggestions. It has no operation that commits a
  decision to a domain aggregate.
- Any AI-derived artifact is stored with provenance and a required human approval step before it
  has effect.
- No student personal data, safeguarding content, health record, message body or exam answer key
  is sent to an AI provider without an explicit, separately audited data-processing decision.
- AI use is audited: prompt reference, model, provider, actor, and the human who approved the
  output.

## 11. Testing obligations

| Test | Asserts |
|---|---|
| Vendor-name absence | No vendor identifier appears in `domains/` or `platform_core/` |
| Dependency direction | No domain imports an adapter |
| Port contract suite | Every adapter for a port passes the same behavioural tests |
| Signature verification | Invalid or absent signature is rejected |
| Replay rejection | Stale timestamp rejected |
| Double-credit prevention | Replayed payment webhook credits exactly once |
| Amount and currency verification | Mismatched amount or currency never applies |
| Tenant resolution | Webhook cannot select a tenant from unverified body content |
| SSRF | Private, loopback, link-local and metadata addresses refused, including after redirect and on DNS rebinding |
| Timeout and breaker | Slow provider trips the breaker rather than exhausting workers |
| Credential isolation | School fee credentials and platform subscription credentials never interchange |
| Null provider | Missing configuration fails loudly and is visible, never silently succeeds |
| Redaction | No secret or sensitive payload content in integration logs |
| Swap | Switching adapters requires no domain migration and preserves historical references |
