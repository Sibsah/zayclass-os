# V1, V2 and Future Scope

Status: Proposed
Traces to: MASTER_PRODUCT_SPEC.md — ROADMAP DISCIPLINE, BUSINESS PRINCIPLE, DEVELOPMENT RULE, QUALITY, FUTURE 50-YEAR ARCHITECTURE

## 1. Principle

"Do not attempt every future module before launch. Prioritize production-quality core capabilities,
pilot schools and evidence from actual users." (ROADMAP DISCIPLINE)

This document separates what ships from what is merely designed for. It is a scope document, not a
schedule: it carries no dates, because dates invented before the first module is built are fiction and
would be quoted back as commitments.

Two rules govern how things move between tiers.

**Nothing is deferred that would require restructuring later.** Deferring a feature is acceptable.
Deferring a structural property — tenancy, audit, authorization, money representation — is not, because
retrofitting it means rewriting everything built on top. Anything in `docs/architecture/` marked as a
mechanism is V1 even where the feature that uses it is V2.

**Nothing is promoted because it is easy.** The ordering below is driven by what a school cannot
operate without, and by what has to be right before real data exists.

## 2. What V1 must be

Not "a school portal with the important bits". V1 is the smallest scope that a real school can run a
full term on, with every non-negotiable integrity property in place.

A school running V1 can: enroll students, configure its own academic structure, record assessments,
compute and publish results through an approval workflow, invoice and collect fees, communicate with
guardians, and run CBT examinations. Everything is audited, tenant-isolated and authorized.

If any of those cannot be done end to end, V1 is not done. Adding a tenth module while results
publication is half-built would be the wrong trade.

## 3. V1 scope

### Platform mechanisms — all of V1, no exceptions

These are the load-bearing walls. Every one is required before the business modules that sit on them,
and none can be added later without significant rework.

| Mechanism | Reference |
|---|---|
| Tenancy: middleware scoping plus PostgreSQL RLS | `../architecture/03-TENANCY.md`, ADR-0003 |
| Authentication: sessions, MFA, step-up | `../architecture/04-AUTHENTICATION.md` |
| Authorization: permission registry, policies, scoping | `../architecture/05-AUTHORIZATION.md`, ADR-0013 |
| Audit: append-only, hash-chained | `../architecture/10-AUDIT.md`, ADR-0007 |
| Events: transactional outbox | `../architecture/09-EVENTS-AND-OUTBOX.md`, ADR-0006 |
| Storage: classified private storage, signed URLs, scan pipeline | `../architecture/06-STORAGE.md`, ADR-0014, ADR-0022 |
| Background jobs: queue isolation, idempotency | `../architecture/07-BACKGROUND-JOBS.md` |
| Notifications: inbox plus channel adapters | `../architecture/08-NOTIFICATIONS.md` |
| Security notification: written in the event's transaction, honest delivery state | ADR-0020 |
| Money: integer minor units with currency | ADR-0005 |
| Provider ports: payment, meeting, messaging | `../architecture/12-INTEGRATIONS-AND-PROVIDERS.md` |
| Restriction and tombstoning: `restriction_state` plus selector-level exclusion | ADR-0017, `../database/ERD.md` §12 |
| Retention holds: the record, automatic creation, enforcement at every destruction path | ADR-0021, `../database/ERD.md` §13 |
| Control plane: separate identity, support grants | ADR-0016 |
| Branding, feature flags, configuration substrate | `../architecture/01-MODULE-BOUNDARIES.md` §4 |

### Business modules in V1

| Module | Rationale |
|---|---|
| `organization` | Tenant root; onboarding cannot happen without it |
| `academics` | Sessions, terms, classes, subjects, assignments — everything academic depends on it |
| `enrollment` | Students, guardians, relationships, enrollment per session |
| `assessment` | Configurable schemes, components, grade scales, score capture |
| `results` | Computation engine, ranking, workflow, publication, amendment, broadsheet |
| `attendance` | Configurable states; needed for a term to be recorded honestly |
| `finance` | Fees, invoices, payments, receipts, expenses with approval |
| `communication` | Guardian and staff messaging with per-message share semantics |
| `examination` | CBT delivery with per-question authorization |
| `questionbank` | Question Vault, manual authoring, DOCX import with review |
| `documents` | Report cards, invoices, receipts — schools need paper |
| `subscriptions` | Plans, entitlement, metering, lifecycle |
| `analytics` | Permission-aware dashboards over V1 domains only |

### Deliberately in V1 despite the cost

- **DOCX question import.** It could be deferred; the isolation and canonical-content design (ADR-0010,
  ADR-0015) is the hard part and building it later would mean building the question model twice.
- **CBT delivery.** The exam confidentiality property shapes the API surface. Adding it after a
  bulk-fetch API exists means auditing every endpoint again.
- **Amendment workflow.** Publication without amendment leads to schools asking support to edit the
  database, which is the failure mode ADR-0009 exists to prevent.
- **Control plane with support grants.** Needed on day one, because the first production incident will
  otherwise be handled with a superuser account and no reason recorded.
- **Restriction and tombstoning.** The restricted modules ship after V1, but `restriction_state` and the
  selector-level exclusion do not. Adding them later means auditing every list, search, export and
  analytics path a second time, and the first erasure request will arrive before V2 (ADR-0017).
- **Retention holds.** The hold record, its automatic creation for safeguarding concerns and financial
  disputes, and its enforcement at all five destruction paths are V1 even though legal case management is
  not. The hold is what makes the first erasure request answerable honestly rather than either refused
  outright or granted against an obligation (ADR-0021 §9).
- **Storage classification.** Six classes rather than one private bucket, because the class of every
  object is derived by the storage port and a class chosen wrongly fails silently in the direction of
  less protection. Deriving it later means reclassifying live objects (ADR-0022 §7).

### Explicitly not V1

`admissions`, `consent`, `learning` beyond basic resource sharing, `calendar` beyond term dates,
`staffquery`. Each is genuinely useful and none is required for a school to complete a term.

## 4. V2 scope

Driven by pilot evidence, not by this list. Sequenced by what pilot schools actually ask for.

| Item | Note |
|---|---|
| `admissions` | Application through enrollment handoff with no data re-entry |
| `staffquery` | Query lifecycle, deadlines, escalation, CC |
| `learning` (full) | Assignments, submissions, feedback, virtual class scheduling |
| `calendar` (full) | Internal source of truth, appointments, external sync |
| `consent` | Blocked on C-12 evidentiary requirements |
| `timetable` | Periods, rooms, conflict detection |
| `HR` | Contracts, qualifications, leave, reviews |
| `health`, `safeguarding` | Separate restricted modules. Access model decided (PD-032, PD-034, ADR-0018, ADR-0019) and table shape reserved (`../database/ERD.md` §14); implementation gated on C-02.1, the safeguarding-lead confirmation of designated role definitions |
| Realtime transport | ADR-0012; SSE first, and only on measured need |
| Organization and campus operation at depth | Modelled in V1, exercised in V2 |
| Native applications | PWA in V1; shared native app with per-school icons later |
| XLSX/CSV question import | Simpler than DOCX; deferred because DOCX is the required format |
| PDF and image question import | Lower confidence; needs the review UI to be proven first |
| Additional payment and messaging providers | Ports exist in V1; adapters added on demand |
| Multi-currency fee operation | Blocked on C-11 |

## 5. Future

Designed for, not scheduled. Listed because "Core abstractions should survive provider changes"
(FUTURE 50-YEAR ARCHITECTURE) only holds if the future cases are known while the abstractions are being
chosen.

`library`, `inventory`, `transport`, `pickup`, `form builder`, `workflow engine` as a generalization of
the existing workflows, verifiable credentials, QTI interoperability, mathematical and handwriting OCR,
AI-assisted authoring and analytics, international curriculum mapping, lifelong learner records,
white-label native builds.

Two constraints apply to all of it:

- **AI must never autonomously decide** discipline, student ability, admission, staff termination,
  safeguarding or high-stakes grading (AI FUTURE). Any AI feature is a suggestion with human approval
  and an audit record.
- **No customer-specific forks** (BUSINESS PRINCIPLE). When schools differ, the first question is
  whether the difference should be configuration.

## 6. Sequencing within V1

Dependency order, not a timeline. Each step assumes the previous one is complete to the QUALITY
standard — models, migrations, services, permissions, API, validation, audit, unit, integration,
authorization and tenant-isolation tests, and documentation. A module that is 90 percent done with no
authorization tests is not done, and moving on from it is how integrity properties get lost.

```mermaid
graph TD
    A["Platform mechanisms: tenancy, auth, authz, audit, events, storage, jobs"] --> B["organization + control plane"]
    B --> C["academics"]
    C --> D["enrollment"]
    D --> E["assessment"]
    E --> F["results: engine, workflow, publication, amendment"]
    D --> G["attendance"]
    D --> H["finance"]
    D --> I["communication"]
    E --> J["questionbank + import"]
    J --> K["examination / CBT delivery"]
    F --> L["documents"]
    B --> M["subscriptions"]
    F --> N["analytics"]
    H --> N
```

Two properties of this ordering are deliberate:

- **Mechanisms before modules.** Building `enrollment` before authorization exists means retrofitting
  permission checks into working code, which is where gaps hide.
- **`results` before `analytics` and `documents`.** Both consume published results. Building them
  against a provisional result model guarantees rework.

Core audit activation is a hard dependency for production or pilot use of any security-sensitive
business operation, even though the historical prompt pack sequences full audit later. Prompt 6 records
its authentication audit-event obligations as SPECIFIED rather than activating the audit subsystem to
complete UI or authentication work (PD-038).

## 7. What would change this document

- Pilot school evidence. Promotion from V2 to V1 requires evidence a school cannot operate without it,
  not a request.
- Answers to the decisions in `../architecture/13-CONTRADICTIONS-AND-ASSUMPTIONS.md`. C-02.1 gates health
  and safeguarding implementation; C-11 gates multi-currency; C-12 gates consent.
- Measured need for realtime (ADR-0012).

Scope reduction is legitimate and should be recorded here when it happens. Scope reduction that drops
an integrity property is not scope reduction — it is a defect, and it requires an ADR superseding the
one it contradicts.
