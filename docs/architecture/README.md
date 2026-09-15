# ZayClass OS — Architecture Documentation Index

Status: Architecture Phase — approved for Security Phase, 2026-09-03 (`14-ACCEPTANCE-CRITERIA.md` §7)
Authority: subordinate to `docs/MASTER_PRODUCT_SPEC.md`
Phase rule: no business module implementation begins until this phase is approved
(MASTER_PRODUCT_SPEC.md, DEVELOPMENT RULE, item 10)

## What this phase produces

This directory contains the architecture of ZayClass OS. It defines structure,
boundaries and mechanisms. It deliberately contains no application implementation.

Every document here is traceable to requirements in `docs/MASTER_PRODUCT_SPEC.md`.
Where a document makes a choice the spec left open, that choice is recorded as an ADR
in `docs/decisions/`. Where a document identifies a conflict inside the spec, it is
recorded in `13-CONTRADICTIONS-AND-ASSUMPTIONS.md` and escalated rather than guessed
(MASTER_PRODUCT_SPEC.md, SOURCE OF TRUTH).

## Reading order

| # | Document | Covers |
|---|---|---|
| 00 | `00-SYSTEM-ARCHITECTURE.md` | System context, runtime topology, layering, request lifecycle |
| 01 | `01-MODULE-BOUNDARIES.md` | Django project layout, app boundaries, dependency rules, enforcement |
| 02 | `02-DOMAIN-MODEL.md` | Bounded contexts, aggregates, invariants, result engine, CBT delivery |
| 03 | `03-TENANCY.md` | Tenant boundary, scoping, PostgreSQL RLS, cross-school access |
| 04 | `04-AUTHENTICATION.md` | Identity, credentials, MFA, sessions, tokens, step-up auth |
| 05 | `05-AUTHORIZATION.md` | Seven-layer authorization, permission registry, policies, consultants |
| 06 | `06-STORAGE.md` | Object storage, upload pipeline, exam-grade asset delivery, encryption |
| 07 | `07-BACKGROUND-JOBS.md` | Celery topology, queues, idempotency, isolated document parsing |
| 08 | `08-NOTIFICATIONS.md` | Notification inbox, channel adapters, recipient resolution, preferences |
| 09 | `09-EVENTS-AND-OUTBOX.md` | Domain events, transactional outbox, consumers, schema versioning |
| 10 | `10-AUDIT.md` | Append-only audit log, hash chaining, retention, tamper evidence |
| 11 | `11-SUBSCRIPTIONS.md` | Plans, entitlements, metering, lifecycle, suspension, feature flags |
| 12 | `12-INTEGRATIONS-AND-PROVIDERS.md` | Provider ports, adapters, webhook ingress, SSRF control |
| 13 | `13-CONTRADICTIONS-AND-ASSUMPTIONS.md` | Spec conflicts, dangerous assumptions, required decisions |
| 14 | `14-ACCEPTANCE-CRITERIA.md` | Architecture Phase exit criteria and sign-off |

`RECOVERY-BASELINE.md` is the repository reconstruction record of 2026-09-11, referenced by
`14-ACCEPTANCE-CRITERIA.md` §7. It records provenance and is not part of the numbered architecture set.

## Companion documents outside this directory

| Document | Covers |
|---|---|
| `docs/database/ERD.md` | Entity relationship diagrams per bounded context |
| `docs/security/THREAT-MODEL.md` | Assets, trust boundaries, STRIDE analysis, abuse cases |
| `docs/security/PERMISSION-MATRIX.md` | Permission codenames by role template and scope |
| `docs/security/SECURITY-PHASE-EXIT.md` | Bounded exit criteria for transition to Prompt 3 |
| `docs/security/ASSUME-BREACH.md` | Compromise containment matrix and high-risk action catalog |
| `docs/testing/TEST_STRATEGY.md` | Test taxonomy, identifier scheme, per-module obligation, coverage floors, determinism |
| `docs/testing/` registers | `TEN`, `PRM`, `INT`, `SEC` and `ARC` obligations, and the abuse-case coverage map |
| `docs/testing/CI_GATES.md` | Pipeline, required checks, and the protections against a security test being disabled |
| `docs/deployment/DEPLOYMENT-ARCHITECTURE.md` | Environments, topology, CI/CD, observability |
| `docs/deployment/BACKUP-AND-DR.md` | Backup design, RPO/RTO, restore testing, DR runbooks |
| `docs/deployment/PRODUCTION-READINESS.md` | Launch gates that fail closed on absent infrastructure capability |
| `docs/roadmap/V1-V2-FUTURE.md` | Scope separation across V1, V2 and Future |
| `docs/decisions/` | Architecture Decision Records, ADR-0001 onward |
| `docs/PRODUCT_DECISIONS.md` | Product-level decisions PD-001 to PD-037 |

## Design principles this architecture is held to

Restating `../MASTER_PRODUCT_SPEC.md`, PLATFORM DESIGN PRINCIPLE, as testable properties:

| Principle | Architectural expression |
|---|---|
| Secure | Deny by default; authorization independent of UI; defense in depth at app and database layer |
| Configurable | No Nigerian or institution-specific structure in core logic; structure is tenant data |
| Auditable | Every consequential action produces an append-only audit event |
| Historically reproducible | Published artifacts are materialized with a snapshot of the rules that produced them |
| Modular | Enforced import boundaries between domains; no cyclic dependencies |
| International | UTC storage, per-tenant timezone, translatable strings, currency-aware money |
| Provider-independent | External systems reached only through domain-owned ports |
| Low-bandwidth conscious | Paginated, compressed, small payloads; no bulk prefetch of sensitive data |
| Accessible | Semantic, keyboard-navigable, contrast-checked UI contracts |
| Scalable | Stateless application tier; tenant-aware indexing; queue isolation |

## Status of this phase

The architecture baseline is **approved for entry to the Security Phase**, 2026-09-03
(`14-ACCEPTANCE-CRITERIA.md` §7). All twenty-five ADRs in `docs/decisions/` are now Accepted and binding:
ADR-0001 to ADR-0015 at sign-off, ADR-0016 to ADR-0022 earlier, because they implement recorded product
decisions PD-031 to PD-037, and ADR-0023, ADR-0024 and ADR-0025 by later founder sign-off, for the
initial-owner bootstrap, the role-delegation ceiling and owner-governance decisions, and the
owner-invitation bootstrap context that clarifies ADR-0023 respectively.

Approval is narrow. It says the architecture is sufficiently defined to proceed, and it says nothing about
readiness. The CI pipeline is partially implemented and `B-07` stays open: `B-07A` is satisfied and does
not block Prompt 3 technical foundation; `B-07B` remains open and lands in the same pull request as the
artifact it inspects. The document, register and obligation controls run, including the two schema checks
over the migration-built schema; the test stages run too now that the `organization` domain supplies the
first business suite, so `ARC-012` reports a verdict rather than `INERT`. No host-enforced control can be
enforced from inside a repository. The first protected test tree exists, so `B-08` is
narrowed rather than closed, and no host is provisioned
(`B-09`, `B-10`). Business-module implementation is still blocked on `B-07B`. Prompt 3 technical
foundation is not a business module. `B-11` no longer holds the identity module: the platform-principal
representation was settled during the Security Phase.

Of the sixteen escalated items in `13-CONTRADICTIONS-AND-ASSUMPTIONS.md`, four are decided
(C-01, C-02, C-04, C-16) and twelve remain open, all of them requiring a product, business or legal
decision that an engineer must not make unilaterally. C-16 — the platform-principal representation — was
the only architectural contradiction and was resolved during the Security Phase in favour of ADR-0016, by
correcting the ERD rather than amending the ADR (`13-CONTRADICTIONS-AND-ASSUMPTIONS.md` §4). Two conditions
attached to the accepted decisions remain open: C-01.1 and C-02.1.

Four of the accepted ADRs amend earlier accepted ones, because review found that three of the original
decisions claimed more than their design delivered: one mechanism was doing the work of three
(ADR-0019), a control depended on the wrong actor filling in a field (ADR-0021), a guarantee depended on
an SMS provider (ADR-0020), and a uniform storage rule would have broken on the first branded login page
(ADR-0022). The amendment chain is in `../decisions/README.md`; the superseded reasoning stays visible
in the amended documents rather than being edited away.

Two of the four repository prerequisites in `14-ACCEPTANCE-CRITERIA.md` §5 are now met: `/AGENTS.md`
exists, and `docs/testing/` holds the strategy, the four registers and the CI gate specification. Two
are not. CI protection is partially implemented — `tools/ci/` runs the document, register and obligation
checks and demonstrates each against a hostile change, while the test stages, the traceability checks, the
schema checks and every host-enforced control remain outstanding (`14-ACCEPTANCE-CRITERIA.md` §6, `B-07`)
— and hosting capability is unverified, which leaves ADR-0003, ADR-0014 and ADR-0022 resting on
untested assumptions about infrastructure. Neither may be treated as satisfied because a document
describes it.
