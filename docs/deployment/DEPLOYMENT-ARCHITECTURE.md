# Deployment Architecture — ZayClass OS

Status: Proposed
Traces to: MASTER_PRODUCT_SPEC.md — HOSTING, DOMAIN, SECURITY, SECURITY STANDARD, PLATFORM MONITORING, CORE ENGINEERING REQUIREMENTS, LOW BANDWIDTH, ENGINEERING APPROACH

## 1. Requirement

"Do not assume basic shared hosting. Deployment should support: Internet → CDN/WAF → reverse
proxy/load balancer → Django → private PostgreSQL → private Redis/background processing → private
object storage. QServers can be used only if chosen service provides required
infrastructure/control. Provider must remain replaceable. No cloud provider guarantees zero
outages. Use resilience rather than making 'never down' promises." (HOSTING)

The last two sentences set the tone for this whole document. The goal is graceful behaviour under
failure, not an availability claim.

## 2. Topology

```mermaid
graph TB
    NET["Internet"] --> CDN["CDN + WAF + TLS termination<br/>DDoS absorption, static/media caching"]
    CDN --> LB["Reverse proxy / load balancer<br/>health-checked, TLS to origin"]
    LB --> A1["App instance 1<br/>gunicorn/uvicorn"]
    LB --> A2["App instance 2"]
    LB --> AN["App instance N"]

    subgraph private["Private network — no public ingress"]
        PGP[("PostgreSQL primary")]
        PGS[("Standby / replica")]
        RC[("Redis: cache, locks, rate limits")]
        RB[("Broker: task queues")]
        OBJ[("S3-compatible private object storage")]
    end

    A1 --> PGP
    A2 --> PGP
    AN --> PGP
    PGP -.->|"streaming replication"| PGS
    A1 --> RC
    A1 --> RB
    A1 --> OBJ

    RB --> WD["Worker: default"]
    RB --> WN["Worker: notifications"]
    RB --> WS["Worker: security notification dispatch"]
    RB --> WR["Worker: reports and exports"]
    RB --> WP["Worker: document parsing — hardened, no network"]
    RB --> WC["Worker: critical (results, finance)"]
    RB --> BEAT["Scheduler (single leader)"]

    WD --> PGP
    WN --> PGP
    WS --> PGP
    WR --> PGP
    WP --> PGP
    WC --> PGP
    WP --> OBJ

    A1 --> OBS["Observability: metrics, logs, traces, errors"]
    WD --> OBS
```

Non-negotiables:

- PostgreSQL, Redis, the broker and object storage have no public ingress. "Database and Redis
  not publicly exposed" (SECURITY) and "Expose database/Redis publicly" is on the forbidden list
  for coding agents (AI-GENERATED CODE).
- TLS everywhere, including CDN to origin and application to database.
- The application tier is stateless and horizontally scalable. Sessions, locks and caches live in
  Redis; files in object storage; truth in PostgreSQL.
- The document parsing worker is a distinct hardened pool with no network egress and no
  credentials beyond a scoped storage grant (`../architecture/07-BACKGROUND-JOBS.md`, TB5 in
  `../security/THREAT-MODEL.md`).
- Queue isolation by workload class, so a slow export cannot delay a result publication or an
  absence alert.

## 3. Environments

| Environment | Purpose | Data | Access |
|---|---|---|---|
| Local | Development | Synthetic seed only | Developer |
| CI | Automated verification | Ephemeral, synthetic | Pipeline only |
| Staging | Pre-production verification, migration rehearsal, restore drills | Anonymized or synthetic; never raw production data | Team, MFA required |
| Production | Live tenants | Real | Break-glass, MFA, audited |

Rules:

- Configuration comes from the environment, never from source
  (CORE ENGINEERING REQUIREMENTS: "Environment-based configuration", "Secure secrets management").
- Secrets live in a managed secret store, are rotated, and are never committed. "Put secrets into
  source control" is explicitly forbidden (AI-GENERATED CODE). CI scans for committed secrets.
- Production data is not copied into lower environments. Restore drills use a separate isolated
  restore target (`BACKUP-AND-DR.md` §6).
- Staging mirrors production topology closely enough that a migration passing there means
  something. A staging environment that differs structurally is a false signal.

## 4. Domains, TLS and tenant addressing

"Support: portal.schooldomain.com and school.platformdomain.com. Automated TLS. PWA/tenant
branding." (DOMAIN)

| Pattern | Mechanism |
|---|---|
| `school.platformdomain.com` | Wildcard certificate on the platform domain; tenant resolved from subdomain |
| `portal.schooldomain.com` | School delegates via CNAME; certificate issued per custom domain through automated ACME |
| Platform control plane | Its own hostname, separate cookie scope, not a path on a tenant domain |

Details that matter:

- Tenant resolution from hostname is verified against a stored, active domain mapping. An
  unrecognized host is refused, never defaulted to some tenant.
- Cookies are host-scoped, never set on a shared parent domain, so one tenant's domain cannot
  receive another's session cookie.
- Certificate issuance and renewal are automated with expiry alerting well before renewal
  deadlines. An expired certificate on a school's own domain is a visible outage.
- Per-tenant PWA manifests and icons are served from the tenant's host, satisfying tenant
  branding without the impossible promise of per-school native app icons (BRANDING).

## 5. Application runtime

| Concern | Approach |
|---|---|
| Process model | WSGI or ASGI server behind the proxy; worker count tuned to CPU and I/O profile |
| Static assets | Built, fingerprinted, served via CDN with long cache lifetimes |
| Media | Never served from the application; private storage with short-lived signed URLs |
| Compression | Brotli or gzip at the edge (LOW BANDWIDTH) |
| Health endpoints | Liveness (process up) and readiness (dependencies reachable) as distinct checks |
| Graceful shutdown | Drain connections, finish in-flight requests, requeue unacknowledged tasks |
| Timeouts | Request, database statement, and outbound HTTP timeouts all bounded |
| Migrations | Run as a separate step with a separate database role, never lazily on request |
| Scheduler | Exactly one leader; a duplicate scheduler double-fires jobs, so leadership is enforced by a lock |

Security headers and transport hardening, from the mandatory list (SECURITY): HSTS in production,
CSP, `X-Content-Type-Options`, `Referrer-Policy`, frame denial, secure and `HttpOnly` cookies with
`SameSite`, and CSRF protection on state-changing requests.

## 6. Database operations

| Concern | Approach |
|---|---|
| Roles | Separate least-privilege roles: application (no DDL, no audit UPDATE/DELETE), migration (DDL), read-only analytics, backup |
| RLS | Enabled on tenant tables; the application role cannot bypass it (`../architecture/03-TENANCY.md`) |
| Pooling | Bounded pool sized to the instance count; connection limits enforced |
| Statement timeout | Set globally, with narrow, explicit exceptions for maintenance jobs |
| Replication | Streaming standby; read replica introduced when evidence requires it, not by default |
| Extensions | Explicitly enumerated and reviewed |

Migration discipline, because a monolith serving all tenants makes a bad migration a
platform-wide incident:

1. Backward-compatible in both directions during a deploy: add before use, stop using before
   removal. Two deploys to remove a column, never one.
2. No long-held exclusive locks on large tables during business hours; index creation is
   concurrent.
3. Data backfills run as batched idempotent background jobs, not inside a migration.
4. Every migration is rehearsed on a production-scale staging dataset with timings recorded.
5. Irreversible migrations require explicit sign-off and a tested rollback plan that does not
   depend on the migration being reversible.

## 7. CI/CD

```mermaid
graph LR
    PR["Pull request"] --> LINT["Lint, format, type check"]
    LINT --> UT["Unit tests"]
    UT --> IT["Integration tests"]
    IT --> AUTH["Authorization tests"]
    AUTH --> TEN["Tenant isolation tests"]
    TEN --> ARCH["Architecture boundary tests"]
    ARCH --> SAST["SAST + dependency scan + secret scan"]
    SAST --> MIG["Migration safety check"]
    MIG --> REV["Human review"]
    REV --> STG["Deploy to staging"]
    STG --> DAST["DAST + smoke tests"]
    DAST --> APPROVE["Release approval"]
    APPROVE --> PROD["Staged production rollout"]
    PROD --> VERIFY["Health-gated verification"]
    VERIFY --> DONE["Complete"]
    VERIFY -->|"failure"| RB["Rollback"]
```

Gates, mapped to the spec's required controls (SECURITY STANDARD: "Dependency scanning, SAST/DAST,
CI/CD protection"):

| Gate | Rule |
|---|---|
| Security test suite | The mandatory tests in `../security/THREAT-MODEL.md` §9 must pass; failures block |
| Test deletion protection | Removing or skipping a security test requires explicit review and cannot be self-approved. Directly targets "Disable failing security tests" (AI-GENERATED CODE) |
| Coverage floor | Enforced on services, policies and domain logic, not on generated code |
| Dependency scan | Known-vulnerable dependencies block release; pinned versions required |
| Secret scan | Any credential-shaped string in a diff blocks |
| Architecture tests | Import boundary and vendor-name violations block (`../architecture/01-MODULE-BOUNDARIES.md`) |
| Human review | Required; AI-generated code is untrusted until reviewed (AI-GENERATED CODE) |
| Pipeline integrity | Protected branches, no force push to main, signed builds, immutable artifacts, least-privilege deploy credentials |

Rollout: build once, promote the same artifact through environments. Staged rollout with health
gating and automatic rollback on error-rate or latency regression. Feature flags decouple
release from exposure, so a risky capability ships dark and is enabled per school
(`../architecture/11-SUBSCRIPTIONS.md` §8).

## 8. Observability

The spec's monitoring list is the requirement (PLATFORM MONITORING).

| Signal | Instrumentation |
|---|---|
| Application health | Liveness and readiness, error rate, p50/p95/p99 latency by endpoint |
| Database health | Connections, slow queries, lock waits, replication lag, disk headroom |
| Redis | Memory, evictions, latency, connection count |
| Celery queues | Depth, oldest task age, worker saturation per queue |
| Security dispatch backlog | Oldest task age on the `security` queue, alerting rather than merely graphed (ADR-0020 §9) |
| Failed jobs | Count and rate by task, dead-letter depth |
| Storage | Usage per tenant against quota, error rate |
| Failed email, SMS, push | Per-provider failure rate and bounce rate |
| Payment webhook failures | Rejected signatures, unmatched references, quarantine depth |
| Integration failures | Per-provider error class, circuit-breaker state |
| Deployment status | Version deployed, rollout state, recent rollbacks |
| Outbox health | Undispatched backlog age (`../architecture/09-EVENTS-AND-OUTBOX.md`) |
| Audit chain | Last verified position, mismatch alerts (`../architecture/10-AUDIT.md`) |

Structured logging with request id, correlation id, tenant id and actor id on every line
(CORE ENGINEERING REQUIREMENTS). Logging rules that are security requirements, not style:

- No credentials, tokens, MFA secrets, session identifiers, exam content or answer keys in logs.
- No score values, message bodies, health or safeguarding content in logs.
- Personal data minimized; identifiers preferred over names.
- Log access is itself restricted and audited.

Alerting is tiered. Paging alerts are reserved for: production unavailable, database unavailable,
authentication broken, audit chain mismatch, payment webhook processing stopped, exam delivery
failing during an active exam window, backup failure, restore drill failure. Everything else is a
ticket, because an alert that always fires is an alert nobody reads.

Operational health is surfaced in the control plane per tenant as required
(PLATFORM/PROGRAMMER DASHBOARD).

## 9. Scaling and capacity

| Dimension | Approach | Trigger for change |
|---|---|---|
| Web tier | Horizontal scale behind the load balancer | Sustained CPU or latency regression |
| Workers | Scale per queue independently | Queue depth or oldest-task age |
| Database | Vertical first; then read replicas for analytics; then partitioning of the largest time-series tables | Measured contention, not anticipation |
| Cache | Increase Redis capacity; per-tenant cache keys | Eviction rate |
| Storage | Object storage scales natively; per-tenant quotas enforced | Quota breach |

Known load spikes in this domain are predictable and should be planned rather than discovered:
term-end result computation and publication, CBT exam windows, fee-deadline payment surges, and
report card download bursts. Each is a documented capacity scenario with a load test.

Deliberately deferred, per "Require evidence before increasing architectural complexity"
(ENGINEERING APPROACH): read replicas, table partitioning, a separate realtime tier, multi-region
deployment, and any service extraction. Each becomes a proposal with measurements attached.

## 10. Provider replaceability and hosting choice

"QServers can be used only if chosen service provides required infrastructure/control. Provider
must remain replaceable." (HOSTING)

Minimum requirements a host must satisfy to be viable:

| Requirement | Why |
|---|---|
| Private networking between tiers | Non-public data stores are mandatory |
| Managed or self-managed PostgreSQL with RLS, replication, PITR | Tenancy and recovery depend on it |
| S3-compatible object storage with private ACLs and signed URLs | Exam and document security |
| TLS automation, custom domain support | DOMAIN requirement |
| Secret management | No secrets in source |
| Off-site, separately credentialed backups with optional immutability | BACKUPS requirement |
| Observability integration | PLATFORM MONITORING requirement |
| Horizontal scaling of stateless instances | Scalability principle |

Portability is maintained by containerized builds, infrastructure as code, S3-compatible rather
than vendor-specific storage APIs, standard PostgreSQL without proprietary extensions, and
provider adapters behind ports (`../architecture/12-INTEGRATIONS-AND-PROVIDERS.md`). A host
migration should be an operations project, not a rewrite.

Basic shared hosting is disqualified outright: it cannot provide private networking, worker
processes, or credential separation.

## 11. Incident response

| Phase | Actions |
|---|---|
| Detect | Alert or report; severity assigned |
| Contain | Feature kill switch, rate limit, revoke sessions or credentials, isolate a tenant if needed |
| Eradicate | Fix and deploy, or roll back |
| Recover | Verify data integrity, verify audit chain, resume normal operation |
| Communicate | Affected schools informed; regulatory notification assessed where personal data is involved |
| Learn | Blameless post-incident review; corrective actions tracked to completion |

Break-glass production access is time-limited, reason-bound, MFA-protected and audited, following
the same discipline as tenant support grants
(`../architecture/05-AUTHORIZATION.md` §9, PLATFORM SUPPORT).

Availability posture, stated as the spec requires: this architecture aims for resilience and fast
recovery. It makes no zero-downtime guarantee, and no component of the system or its
documentation should describe the platform as never down or unhackable
(HOSTING, SECURITY STANDARD).

## 12. Verification obligations

| Check | Asserts |
|---|---|
| Network exposure scan | PostgreSQL, Redis, broker and storage are unreachable from the internet |
| Header and TLS scan | HSTS, CSP and cookie flags present in production configuration |
| Custom domain resolution | Unknown host is refused, never defaulted to a tenant |
| Cookie scoping | No cookie is set on a shared parent domain |
| Migration rehearsal | Every migration timed on production-scale staging data |
| Rollback drill | A deploy can be rolled back within the target window |
| Scheduler singleton | Two scheduler instances do not double-fire jobs |
| Queue isolation | Saturating the reports queue does not delay critical, notification or security queues |
| Security notification durability | A committed security-significant event has its notification rows even if every external provider is unreachable (ADR-0020 §1) |
| Write-once retention | A production credential cannot delete, overwrite or shorten retention on an `SC-5` or `SC-6` object (ADR-0022 §3) |
| Parsing worker egress | The parsing pool cannot reach the network or read secrets |
| Secret absence | No secret in source, images, or logs |
| Alert routing | Each paging alert has been exercised and reaches someone |
| Log redaction | Sensitive fields absent from logs under test load |
