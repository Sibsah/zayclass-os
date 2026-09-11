# Module Catalog

Status: Proposed
Authority: subordinate to `../MASTER_PRODUCT_SPEC.md`; module boundaries are settled by
`../architecture/01-MODULE-BOUNDARIES.md` and the bounded contexts by
`../architecture/02-DOMAIN-MODEL.md`
Traces to: MASTER_PRODUCT_SPEC.md — ARCHITECTURAL HIERARCHY, CORE ENGINEERING REQUIREMENTS, QUALITY,
ROADMAP DISCIPLINE

## 0. How to use this catalog

This is the product-facing index of what the system is made of. It names each module, says what it owns
in product terms, and states which release tier it belongs to.

It is a decomposition, not a decision. Module names, directory placement and dependency rules are
authoritative in `../architecture/01-MODULE-BOUNDARIES.md`. Entity-level detail is authoritative in
`../database/ERD.md`. If this file disagrees with either, this file is wrong.

## 1. The four trees

`../architecture/01-MODULE-BOUNDARIES.md` §2. Placement is not cosmetic: it determines what a module may
import, which is enforced by rules R1 to R10 of §9.

```mermaid
graph TD
    API["api/ — HTTP interface, v1 tenant plane and platform plane"] --> DOM["domains/ — business domains"]
    API --> CP["control_plane/ — platform operator plane"]
    DOM --> PC["platform_core/ — cross-cutting kernel"]
    CP --> PC
    INT["integrations/ — provider adapters only"] --> PC
    WEB["web/ — PWA views, templates, static"] --> API
```

| Tree | Contains | Import rule that defines it |
|---|---|---|
| `platform_core/` | The kernel every domain depends on | R1: must not import `domains`, `control_plane`, `integrations`, `api` or `web` |
| `domains/` | Business domains | R2 and R3: no domain imports another domain's models, selectors or internal `domain/` package; cross-domain calls go through `domains.<x>.services` only. R4: no domain imports `integrations` |
| `control_plane/` | The platform operator plane | R6: must not import domain models |
| `integrations/` | Provider adapters | R9: vendor names appear only here and in configuration |

`api/` and `web/` must not import domain models or open transactions (R5), and no `.objects`, `atomic` or
model import may appear inside `api/` (`ARC-006`). Nothing may import `config` except startup wiring
(R7), and there are no import cycles anywhere (R8).

Why a product document carries this: these rules are what stop the system becoming one tangle where a
change to fees breaks result publication. `ARC-001` to `ARC-006` are specified to enforce them by static
analysis, because "rules that are not tested are decoration"
(`../architecture/01-MODULE-BOUNDARIES.md` §10).

## 2. Platform core: the eleven mechanisms

`../architecture/01-MODULE-BOUNDARIES.md` §4. All eleven are V1 with no exceptions
(`../roadmap/V1-V2-FUTURE.md` §3) because every one of them is a load-bearing wall that cannot be added
underneath working code.

| Mechanism | Owns | Key decision |
|---|---|---|
| `tenancy` | Tenant context, scoped managers, RLS binding, base models | ADR-0003 |
| `identity` | User, credentials, MFA, sessions, devices, principals | `../architecture/04-AUTHENTICATION.md` |
| `authorization` | Permission registry, role templates, scopes, policy engine, grants | ADR-0013 |
| `audit` | Append-only audit with hash chaining | ADR-0007 |
| `events` | Domain event contracts, transactional outbox, dispatcher | ADR-0006 |
| `storage` | Private object storage abstraction, upload pipeline, signed access | ADR-0014, ADR-0022 |
| `notifications` | Inbox, delivery orchestration, channel routing, preferences | ADR-0020 |
| `branding` | `PlatformBrand` and `SchoolBrand` resolution | PRODUCT NAMING RULE |
| `featureflags` | Per-school module enable/disable and entitlement checks | `../architecture/11-SUBSCRIPTIONS.md` |
| `configuration` | Versioned tenant configuration and custom fields substrate | CORE PRODUCT PRINCIPLE |
| `common` | Money, date and period helpers, pagination, errors, idempotency keys | ADR-0005 |

## 3. Business domains

Purpose is stated in product terms; "Owns" follows `../architecture/01-MODULE-BOUNDARIES.md` §5. Tier is
from `../roadmap/V1-V2-FUTURE.md` §3, §4 and §5.

| Module | What it does for a school | Owns | Tier |
|---|---|---|---|
| `organization` | Establishes the school itself, its optional group and campuses, and takes it through onboarding | Organization, School, Campus, SchoolBrand, onboarding state | V1 |
| `academics` | Lets the school describe itself: its sessions, terms, departments, classes, arms and subjects, in its own words | AcademicSession, Term, Department, SchoolClass, ClassArm, Subject, assignments | V1 |
| `enrollment` | Holds the people: students, guardians, the relationships between them, and enrollment per session | Student, Guardian, GuardianRelationship, Enrollment, promotion, alumni | V1 |
| `assessment` | Captures what was measured, under the school's own scheme and grading | AssessmentScheme, AssessmentComponent, GradeScale, RubricKey, Score | V1 |
| `results` | Turns scores into results, moves them through approval, publishes them and amends them without losing history | Computation engine, ranking, workflow, ResultPublication, amendments, broadsheet | V1 |
| `attendance` | Records who was present, in the states the school configured | Student and staff attendance, configurable states, statistics | V1 |
| `finance` | Bills fees, records and verifies payments, tracks expenses through approval, holds the budget | FeeType, FeeStructure, Invoice, InvoiceLine, Payment, Receipt, Discount, Expense, approval, budget | V1 |
| `communication` | Lets guardians and staff talk, with per-message sharing rather than whole-thread exposure | Conversation, Message, MessageShare, announcements, parent channels | V1 |
| `questionbank` | The Question Vault: authoring, DOCX import with mandatory review, canonical question content | Questions, options, pools, import pipeline, canonical content | V1 |
| `examination` | Runs CBT, releasing each question only when the server says so | Exam definition, candidate eligibility, attempt, delivery, timing, marking | V1 |
| `documents` | Produces the paper a school actually needs: report cards, invoices, receipts | Templated document generation, signatures, verification | V1 |
| `analytics` | Permission-aware dashboards over V1 domains only | Read-model aggregation, dashboards, drill-down, exports | V1 |
| `learning` | Course resources and, later, the full LMS | Topics, lessons, resources, assignments, submissions, feedback, virtual class scheduling | Basic resource sharing in V1; full in V2 |
| `calendar` | Term dates in V1; the school's authoritative calendar later | Internal calendar as source of truth, events, appointments | Term dates in V1; full in V2 (PD-017) |
| `staffquery` | The employee query lifecycle, which is sensitive employment information | Query, deadlines, escalation, CC, response lifecycle | V2 |
| `admissions` | Application through to enrollment with no data re-entry | Application pipeline and enrollment handoff | V2 |
| `consent` | Versioned consent requests and decisions | Consent requests, versioned policy, decisions | V2, blocked on C-12 |

## 4. Control plane

`../architecture/01-MODULE-BOUNDARIES.md` §6. Separate tree because platform authority is a separate
identity plane (ADR-0016).

| Module | Purpose | Tier |
|---|---|---|
| `tenants` | Tenant lifecycle from provisioning to purge | V1 |
| `subscriptions` | Plans, entitlement, metering, lifecycle, suspension | V1 |
| `support` | Support tickets and time-limited, reason-bound, tenant-visible access grants | V1 |
| `observability` | Platform monitoring | V1 |

Discrepancy worth recording rather than resolving here: `../roadmap/V1-V2-FUTURE.md` §3 lists
`subscriptions` under "Business modules in V1", while `../architecture/01-MODULE-BOUNDARIES.md` §6 places
it in `control_plane/`. Same module, different tree in two documents. The boundaries document is the
authority on placement; the roadmap is the authority on tier.

## 5. Integrations

`../architecture/01-MODULE-BOUNDARIES.md` §7. Each adapter implements a port owned by the domain that
needs it, and the domain never imports the adapter (R4, `ARC-004`).

| Adapter area | Port owner |
|---|---|
| `payments` | `domains.finance` PaymentProvider |
| `email`, `sms`, `push` | `platform_core.notifications` channel ports |
| `meetings` | `domains.learning` MeetingProvider |
| `calendar` | `domains.calendar` CalendarProvider |
| `storage` | `platform_core.storage` StorageProvider |

No vendor identifier appears in `domains/` or `platform_core/` (R9, `ARC-003`). Every adapter for a port
passes the identical behavioural contract suite (`SEC-056`), and switching adapters requires no domain
migration and preserves historical references (`SEC-057`). This is what PD-026 means in practice: future
providers must not require school-specific backend forks.

## 6. Future modules with reserved shape

`../architecture/02-DOMAIN-MODEL.md` §15 reserves the shape of these without creating empty apps for them
(`../architecture/01-MODULE-BOUNDARIES.md` §5).

| Module | Tier |
|---|---|
| `timetable` | V2 |
| `HR` | V2 |
| `health`, `safeguarding` | V2. Access model decided (PD-032, PD-034, ADR-0018, ADR-0019), table shape reserved (`../database/ERD.md` §14), implementation gated on C-02.1 |
| `library`, `inventory`, `transport`, `pickup` | Future |
| Form builder, workflow engine, verifiable credentials | Future |

Reserving the shape is deliberate. The alternative — discovering the shape when the module is built — is
what produces a data model that cannot express the requirement.

## 7. Foundation domains

`../architecture/01-MODULE-BOUNDARIES.md` §12 names three: `organization`, `academics`, `enrollment`.
Other domains may hold foreign keys to their models only. Everything else crosses a boundary through
`services`.

This is the dependency spine, and it is why the V1 sequence in `../roadmap/V1-V2-FUTURE.md` §6 starts
where it does: nothing academic can exist before the school describes its own structure, and nothing can
be assessed before someone is enrolled.

## 8. Bounded contexts

`../architecture/02-DOMAIN-MODEL.md` §1, with the module each maps to.

| Group | Context | Module |
|---|---|---|
| Foundation | Organization / School / Campus | `organization` |
| Foundation | Academic Structure | `academics` |
| Foundation | People and Enrollment | `enrollment` |
| Academic | Assessment | `assessment` |
| Academic | Results | `results` |
| Academic | Attendance | `attendance` |
| Academic | Learning / LMS | `learning` |
| Academic | Examination / CBT | `examination` |
| Academic | Question Vault | `questionbank` |
| Operations | Finance | `finance` |
| Operations | Communication | `communication` |
| Operations | Staff Query | `staffquery` |
| Operations | Calendar | `calendar` |
| Operations | Documents | `documents` |
| Kernel | Identity and Authorization | `platform_core.identity`, `platform_core.authorization` |
| Kernel | Audit | `platform_core.audit` |
| Kernel | Events | `platform_core.events` |
| Kernel | Notifications | `platform_core.notifications` |

Three modules exist in `../architecture/01-MODULE-BOUNDARIES.md` §5 with no node in the §1 context
diagram: `admissions`, `consent` and `analytics`. Worth noting when that diagram is next revised.

## 9. What "this module exists" means

A module is not done because it has models and an endpoint. QUALITY makes all of the following completion
conditions, and `../roadmap/V1-V2-FUTURE.md` §6 refuses to sequence past a module missing any:

models, migrations, services, permissions, API, UI where relevant, validation, audit requirements, unit
tests, integration tests, authorization tests, tenant-isolation tests, documentation.

Plus every `TEN`, `PRM`, `INT` and `SEC` register row the module is named in, satisfied and linked
(`../testing/TEST_STRATEGY.md` §5). `ARC-007` is specified to assert that every domain has models,
migrations, services, policies, permissions and tests.

"Ninety percent done with no authorization tests" is not ninety percent done.

## 10. Current state

No module exists. Every row above is a specification. The directory layout, the import rules and the
enforcement tests are all documentation, and `../architecture/14-ACCEPTANCE-CRITERIA.md` §6 is the
authority on that state.
