# 00 — System Architecture

Status: Proposed
Traces to: MASTER_PRODUCT_SPEC.md — TECHNOLOGY, CORE ENGINEERING REQUIREMENTS, ENGINEERING APPROACH, HOSTING, ARCHITECTURAL HIERARCHY, LOW BANDWIDTH

## 1. Purpose and scope

ZayClass OS is a multi-tenant School Operating System. A single deployment serves many
independent schools. The spec targets "thousands of schools and millions of users"
eventually, while requiring that V1 not be over-engineered
(ENGINEERING APPROACH: "Require evidence before increasing architectural complexity").

This document defines the shape of the system: what runs, how a request flows, where
authority lives, and what is deliberately excluded.

## 2. Architectural style

A modular Django monolith with asynchronous workers, backed by PostgreSQL, Redis and
S3-compatible private object storage.

This is mandated, not chosen: "Use a modular Django monolith initially. Do NOT
prematurely introduce microservices" (TECHNOLOGY) and "Do not recommend microservices
merely because the project is large" (ENGINEERING APPROACH). Recorded as ADR-0001.

The monolith is modular in a specific, enforceable sense: domain apps own their data,
expose service functions as their public API, and may not import each other's internals.
Boundaries are enforced by automated tests, not convention alone. See
`01-MODULE-BOUNDARIES.md`.

Consequence accepted: a single deployable unit means a bad deploy affects all tenants.
This is mitigated by staged rollout, health-gated deployment and fast rollback
(`docs/deployment/DEPLOYMENT-ARCHITECTURE.md`), not by premature service decomposition.

## 3. System context

```mermaid
graph TB
    subgraph Actors
        STU["Student"]
        PAR["Parent/Guardian"]
        TEA["Teacher"]
        ADM["School Admin/Principal"]
        OWN["School Owner"]
        CON["Consultant"]
        PLT["Platform Operator"]
    end

    subgraph "ZayClass OS"
        WEB["PWA / Responsive Web Client"]
        API["Versioned HTTP API"]
        CORE["Modular Django Monolith"]
        WORK["Background Workers"]
    end

    subgraph "Data Stores"
        PG[("PostgreSQL")]
        RD[("Redis")]
        OBJ[("Private Object Storage")]
    end

    subgraph "External Providers"
        PAY["Payment Providers"]
        MEET["Meeting Providers"]
        MAIL["Email Providers"]
        SMS["SMS Providers"]
        PUSH["Push Services"]
        CAL["Calendar Providers"]
    end

    STU --> WEB
    PAR --> WEB
    TEA --> WEB
    ADM --> WEB
    OWN --> WEB
    CON --> WEB
    PLT --> WEB

    WEB --> API
    API --> CORE
    CORE --> PG
    CORE --> RD
    CORE --> OBJ
    CORE --> WORK
    WORK --> PG
    WORK --> OBJ

    WORK --> PAY
    WORK --> MAIL
    WORK --> SMS
    WORK --> PUSH
    WORK --> CAL
    CORE --> MEET
    PAY -->|"signed webhook"| API
```

All external provider interaction crosses a port defined by the owning domain
(INTEGRATION ARCHITECTURE). No core model references a named vendor
(FUTURE 50-YEAR ARCHITECTURE: "Use ExternalMeetingProvider, not GoogleMeetField").

## 4. Runtime topology

```mermaid
graph TB
    NET["Internet"] --> WAF["CDN / WAF / TLS termination"]
    WAF --> LB["Reverse proxy / Load balancer"]
    LB --> APP1["Django app instance"]
    LB --> APP2["Django app instance"]
    LB --> WS["Realtime/WebSocket tier (V2)"]

    APP1 --> PGP[("PostgreSQL primary (private)")]
    APP2 --> PGP
    APP1 --> PGR[("PostgreSQL read replica (V2)")]
    APP1 --> RDS[("Redis: cache, locks, rate limit (private)")]
    APP1 --> BRK[("Redis/Broker: task queues (private)")]

    BRK --> WGEN["Worker: general"]
    BRK --> WNOTF["Worker: notifications"]
    BRK --> WSEC["Worker: security notifications (dedicated)"]
    BRK --> WDOC["Worker: document parsing (isolated)"]
    BRK --> WREP["Worker: reports/exports"]
    BRK --> BEAT["Scheduler"]

    WGEN --> PGP
    WNOTF --> PGP
    WSEC --> PGP
    WDOC --> PGP
    WREP --> PGP
    WGEN --> OBJ[("Private object storage")]
    WDOC --> OBJ
    WREP --> OBJ

    APP1 --> OBJ
    APP1 --> OTEL["Metrics / Logs / Traces / Errors"]
    WGEN --> OTEL
```

This satisfies the mandated chain: "Internet → CDN/WAF → reverse proxy/load balancer →
Django → private PostgreSQL → private Redis/background processing → private object
storage" (HOSTING). PostgreSQL, Redis and the broker are never publicly reachable
(SECURITY: "Database and Redis not publicly exposed").

The application tier is stateless. Sessions, locks, caches and queues live in Redis;
files live in object storage; durable truth lives in PostgreSQL. Any instance can serve
any request, and instances are disposable.

## 5. Internal layering

```mermaid
graph TD
    A["Interface layer: API resources, web views, serializers/schemas"]
    B["Application layer: service functions, use cases, transaction boundaries"]
    C["Domain layer: entities, invariants, policies, calculation engines"]
    D["Infrastructure layer: ORM models, storage, provider adapters, queues"]

    A --> B
    B --> C
    B --> D
    C -.->|"ports only, no concrete deps"| D
```

Rules, each traceable to CORE ENGINEERING REQUIREMENTS ("Avoid: Fat views... Business
rules implemented only in frontend JavaScript... Repeating permission logic throughout
views"):

1. Interface layer parses input, resolves the caller, delegates, and renders output. It
   contains no business rules and opens no transactions.
2. Application layer owns transaction boundaries, authorization invocation, audit
   emission and event publication. Every state-changing operation enters through a
   service function.
3. Domain layer is where invariants live. The result calculation engine, grading, ranking
   and workflow state machines belong here and are pure enough to unit test without HTTP
   or a live provider.
4. Infrastructure layer is replaceable. Domain code depends on ports, never on a vendor
   SDK.

No business rule may exist only in the client. The client is a rendering surface;
every rule it appears to enforce is re-enforced server-side.

## 6. Request lifecycle

Ordered pipeline for an authenticated state-changing API call:

```mermaid
sequenceDiagram
    participant C as Client
    participant E as Edge (WAF/proxy)
    participant M as Middleware chain
    participant V as API resource
    participant S as Service function
    participant P as Policy/authorization
    participant DB as PostgreSQL
    participant O as Outbox

    C->>E: HTTPS request
    E->>M: forwarded, TLS terminated
    M->>M: request id, structured log context
    M->>M: session/token authentication
    M->>M: tenant resolution and binding
    M->>M: rate limit and throttle check
    M->>V: dispatch
    V->>V: validate and deserialize input
    V->>S: call service with caller context
    S->>P: authorize (7 layers)
    P-->>S: allow or deny
    S->>DB: BEGIN
    S->>DB: tenant-scoped reads, row locks
    S->>DB: writes, constraint checks
    S->>DB: append audit event
    S->>O: append domain event to outbox
    S->>DB: COMMIT
    S-->>V: result
    V-->>C: response
```

Properties this ordering guarantees:

- Tenant is bound before any query executes, so no query runs untenanted
  (`03-TENANCY.md`).
- Authorization runs inside the service, so it cannot be bypassed by reaching the
  service from a different interface, a management command or a task.
- Audit and event emission share the business transaction, so an action cannot be
  committed without its audit trail (`10-AUDIT.md`, `09-EVENTS-AND-OUTBOX.md`).
- Side effects that touch external systems happen after commit, via the outbox, never
  inline. This prevents an email being sent for a transaction that later rolls back.

## 7. Where authority lives

The spec repeatedly requires server-side authority. Concretely:

| Concern | Sole authority | Rejected alternative |
|---|---|---|
| Exam timing | Server clock, evaluated per request | Client countdown timer |
| Question availability | Server decides per question per request | Client-side hiding via CSS/JS |
| Result position/rank | Result calculation engine | Any writable rank field or API |
| Payment success | Provider verification plus signed webhook | Browser redirect or success page |
| Permission outcome | Server policy evaluation | Absence of a button in the UI |
| Money owed | Ledger recomputation from immutable entries | Mutable running-balance column trusted blindly |
| Report card and broadsheet figures | One shared engine | Separate per-report calculations |

"Hidden HTML/CSS/JavaScript is not exam security" (EXAM/CBT SECURITY). "A frontend-hidden
button is NEVER an authorization control" (CRITICAL SECURITY PRINCIPLE). "Browser
'success' is never sufficient proof" (FINANCE).

## 8. Two planes: tenant and platform

```mermaid
graph LR
    subgraph "Tenant plane"
        T1["School A users"]
        T2["School B users"]
        TAPI["/api/v1/... tenant-scoped"]
    end
    subgraph "Platform control plane"
        P1["Platform operator/support"]
        PAPI["/platform-api/v1/... platform-scoped"]
    end
    subgraph Shared
        CORE["Same codebase, same database"]
    end

    T1 --> TAPI --> CORE
    T2 --> TAPI --> CORE
    P1 --> PAPI --> CORE
```

The planes share a codebase and database but not an authorization model, not a session
domain, and not a permission namespace.

Critical constraint, stated twice in the spec: "Do NOT make 'programmer' synonymous with
'can secretly read every school's data'" (PLATFORM/PROGRAMMER DASHBOARD) and "Platform
support/programmers must NOT automatically have unrestricted access to customer data"
(PLATFORM/PROGRAMMER DASHBOARD, Part 3).

Therefore a platform identity holds platform-scoped permissions (provision tenants,
manage subscriptions, read operational health, read aggregate metrics). It holds no
tenant data permissions by default. Reading a specific school's private data requires a
separate, explicit, reason-bearing, time-limited, MFA-protected and audited grant, which
is visibly indicated to the tenant while active (PLATFORM SUPPORT). Design in
`05-AUTHORIZATION.md` §9.

Corollary defended by test: "A compromised ordinary tenant user must not automatically
become a platform administrator" (PLATFORM SECURITY TEST). Platform identity is not a
flag on a tenant user; it is a distinct principal type.

## 9. Client architecture

The primary client is a responsive PWA (TECHNOLOGY: "Frontend must be responsive and
PWA-capable"). Native clients may follow and must consume the same API
("Architect APIs so future Flutter/React Native/native applications can use the same
server-side business logic").

Therefore the API is the product boundary, not an afterthought bolted onto server-rendered
pages. Server-rendered HTML is used where it is genuinely better — printable documents,
PDFs, signed artifacts — and those renderers call the same service layer.

PWA tenant branding: each school gets its own web app manifest, icon set and favicon
(BRANDING). This works because a PWA install is per-origin and per-tenant.

Native app branding is explicitly bounded by reality: "Do not falsely claim one shared
native application can arbitrarily use each tenant's uploaded logo as its permanently
installed OS icon" (BRANDING). The architecture therefore supports three distinct
delivery modes — shared app with in-app branding, per-school PWA install, and future
per-school white-label native build — and does not pretend they are one thing (PD-023).

Low-bandwidth obligations (LOW BANDWIDTH) are architectural, not cosmetic: mandatory
pagination on every collection endpoint, response compression, server-side image
derivative generation, deliberately small default payloads with opt-in expansion,
cache headers with tenant-aware keys, idempotency keys so a retry after a dropped
connection cannot double-charge or double-submit, and client-side draft queuing for
score entry and messages.

## 10. Configurability as an architectural constraint

"The platform defines capabilities; each school defines its structure"
(GENERAL ENGINEERING PRINCIPLE).

This forbids a large class of otherwise-normal Django code. The following must be tenant
data rows, never Python constants, enums, choices or migrations:

class names and ordering, arms/streams, departments, subjects, assessment components and
weightings, assessment value types and rubric keys, grade boundaries and labels and
remarks, promotion rules, tie-break rules, fee categories, expense categories, role
definitions and permission bundles, approval workflows and thresholds, attendance states,
consultant scopes, notification channel policy, and document templates.

Two consequences:

1. Core logic reads configuration; it never branches on a hard-coded institutional
   value. A test suite asserts that a school configured with entirely non-Nigerian
   structures ("Reception", "Form 1", "Grade 12", A-F rubric, two-component assessment)
   works end to end with no code change (PD-003, PD-004, PD-006).
2. Configuration is versioned, because published academic artifacts must remain
   reproducible after configuration changes ("Historical information must never be
   destroyed by changing present settings", ACADEMIC DATA MODEL; "Historical publication
   versions/configurations must remain reproducible", RESULT SECURITY). See
   `02-DOMAIN-MODEL.md` §7.

## 11. Branding architecture

Two independent brand layers (PRODUCT IDENTITY):

- `PlatformBrand` — one row, platform-owned: product name, short name, tagline, legal
  company name, logo, address, support contacts, primary domain, documentation URL,
  privacy and terms URLs. Editable only by platform administrators; explicitly not by
  school administrators ("Do not allow ordinary school administrators to modify
  platform/legal branding").
- `SchoolBrand` — one row per school, tenant-owned: name, logo, motto, colours, address,
  contacts, website, authorized signatures.

No template, service or model may contain the literal string "ZayClass" in business
logic (PRODUCT NAMING RULE). Brand values are resolved by a branding service and injected
into template context, document renderers, email layouts and API metadata. A lint test
asserts the literal does not appear outside configuration, fixtures, tests and
documentation. Renaming the product must not require touching business logic.

## 12. Technology decisions

| Concern | Choice | Rationale |
|---|---|---|
| Language/runtime | Python, Django | Mandated (TECHNOLOGY) |
| API framework | Django Ninja or DRF | Spec permits either; ADR-0002 selects and justifies |
| Database | PostgreSQL | Mandated; RLS, strong constraints, JSONB for versioned config snapshots |
| Cache/locks/rate limiting | Redis | Mandated |
| Async processing | Celery | Mandated |
| Object storage | S3-compatible, private-by-default | Mandated; buckets are not publicly listable. `SC-1` branding may be served through a controlled public path (ADR-0014, ADR-0022) |
| Realtime | Deferred to V2 | "where justified" — V1 uses polling; ADR-0012 |
| Search | PostgreSQL full-text in V1 | Avoids a second datastore before evidence; permission-aware filtering required either way |
| Money | Integer minor units plus currency code | Never floating point; currency-aware from day one (INTERNATIONALIZATION) |
| Identifiers | UUIDv7 primary keys on tenant data | Non-sequential external identifiers reduce enumeration; time-ordered preserves index locality |
| Time | UTC in storage, per-tenant timezone for display and business-day logic | Mandated timezone awareness |

Note on identifiers: non-guessable IDs are a hardening measure only. They are never an
authorization control. Every object access is still authorized (`05-AUTHORIZATION.md`).

## 13. Deliberate exclusions

The architecture excludes, with reasons:

| Excluded | Reason |
|---|---|
| Microservices | Explicitly forbidden initially (ENGINEERING APPROACH) |
| Schema-per-tenant or database-per-tenant | Operationally unworkable at thousands of tenants with a shared migration path; see ADR-0003 |
| Proprietary video conferencing | Explicitly forbidden without an approved business case (VIRTUAL CLASSROOM, PD-016) |
| Invasive proctoring | "Do not build invasive proctoring by default" (EXAM/CBT SECURITY) |
| Full double-entry general ledger in V1 | Spec permits "operating surplus/deficit" framing unless a complete accounting system is built (SCHOOL OWNER) |
| Payroll | "Payroll is a later specialized module" (HR) |
| Client-side business rules | Forbidden (CORE ENGINEERING REQUIREMENTS) |
| Hard deletion of academic or financial records | Forbidden; void/reversal instead (EXPENSES, CORE ENGINEERING REQUIREMENTS) |
| Third-party AI or OCR on exam content | Forbidden without an approved data-processing policy (PART 4 SECURITY) |

## 14. Scale posture

V1 targets a pilot cohort, not a million users. The architecture avoids paying for scale
it cannot yet justify, while refusing to make choices that would block it:

- Stateless app tier so horizontal scaling is a configuration change.
- Tenant-prefixed composite indexes from the start, because retrofitting them under load
  is painful.
- Queue separation by workload class from the start, so a slow document parse cannot
  starve notification delivery.
- Read replica support anticipated in the data access layer but not deployed in V1.
- Partitioning candidates identified now (audit events, notification deliveries, scores)
  and deferred until volume justifies them.

No availability promise is made. "No cloud provider guarantees zero outages. Use
resilience rather than making 'never down' promises" (HOSTING).

## 15. Cross-cutting mechanisms

Each has a dedicated document; listed here so the whole is visible:

| Mechanism | Document |
|---|---|
| Tenant scoping and RLS | `03-TENANCY.md` |
| Authentication, MFA, step-up | `04-AUTHENTICATION.md` |
| Seven-layer authorization | `05-AUTHORIZATION.md` |
| Private storage and signed delivery | `06-STORAGE.md` |
| Background jobs and isolation | `07-BACKGROUND-JOBS.md` |
| Notifications | `08-NOTIFICATIONS.md` |
| Events and outbox | `09-EVENTS-AND-OUTBOX.md` |
| Audit | `10-AUDIT.md` |
| Subscriptions and entitlements | `11-SUBSCRIPTIONS.md` |
| Provider ports and webhooks | `12-INTEGRATIONS-AND-PROVIDERS.md` |
| Threat model | `docs/security/THREAT-MODEL.md` |
| Deployment | `docs/deployment/DEPLOYMENT-ARCHITECTURE.md` |
| Backup and DR | `docs/deployment/BACKUP-AND-DR.md` |

## 16. What would prove this architecture holds

Documents 03 to 12 each end with obligations for their own mechanism. This document makes
system-level claims that no single mechanism document owns, so they are verified here or nowhere.
`14-ACCEPTANCE-CRITERIA.md` §4 requires it: a mechanism document that does not say what would prove
it works has not finished making its case.

| Claim made in this document | What would falsify it |
|---|---|
| The monolith is modular, not merely single-deployment (§2) | An import-boundary test passes while a domain reaches into another domain's internals. If the test cannot detect that, the boundary is decorative (ADR-0001, `01-MODULE-BOUNDARIES.md` §10) |
| Authority lives in services, never in the UI or serializer (§7) | Any state change reachable through an API path whose permission check exists only in the client, the form or the template |
| The two planes never merge (§8) | Any code path where a tenant principal acquires a `platform.*` permission, or a platform principal reads tenant business data without a live grant (ADR-0016) |
| Every request resolves exactly one tenant before authorization (§6) | A request that reaches a selector with no tenant bound, or with a tenant taken from client-supplied input rather than the resolved session |
| Configurability is structural, not conditional (§10) | A `if school.name ==` or country-specific branch anywhere in core logic. Grep-level test, since this is the failure mode that arrives one exception at a time |
| Stateless application tier (§14) | Any in-process state whose loss changes behaviour on a second replica: cached permissions, session data in memory, or a scheduler that assumes it is the only instance |
| No availability promise is made (§14) | Marketing or documentation language asserting uptime the design does not support (HOSTING) |

The first and fifth rows are the ones that decay silently. Both are enforced by tests that must exist
before the first domain module, not after, because both failure modes are cheap to introduce and
expensive to reverse.

