# 01 — Module Boundaries

Status: Proposed
Traces to: MASTER_PRODUCT_SPEC.md — CORE ENGINEERING REQUIREMENTS, QUALITY, ENGINEERING APPROACH, GENERAL ENGINEERING PRINCIPLE

## 1. The problem this solves

"Modular monolith" degrades into "monolith" unless boundaries are mechanically enforced.
The spec forbids the failure modes directly: "Avoid: Fat views, Massive models containing
unrelated business logic... Repeating permission logic throughout views"
(CORE ENGINEERING REQUIREMENTS).

This document defines the module map, the dependency rules between modules, and the
automated checks that make violations fail CI rather than accumulate.

## 2. Repository layout

```text
zayclass/
├── config/                     # settings, root urls, asgi/wsgi, celery app
│   └── settings/               # base, dev, staging, production, test
├── platform_core/              # cross-cutting kernel (see §4)
│   ├── tenancy/
│   ├── identity/
│   ├── authorization/
│   ├── audit/
│   ├── events/
│   ├── storage/
│   ├── notifications/
│   ├── branding/
│   ├── featureflags/
│   ├── configuration/
│   └── common/
├── domains/                    # business domains (see §5)
│   ├── organization/
│   ├── academics/
│   ├── enrollment/
│   ├── assessment/
│   ├── results/
│   ├── attendance/
│   ├── finance/
│   ├── communication/
│   ├── staffquery/
│   ├── learning/
│   ├── examination/
│   ├── questionbank/
│   ├── documents/
│   ├── calendar/
│   ├── admissions/
│   ├── consent/
│   └── analytics/
├── control_plane/              # platform operator plane (see §6)
│   ├── tenants/
│   ├── subscriptions/
│   ├── support/
│   └── observability/
├── integrations/               # provider adapters only (see §7)
│   ├── payments/
│   ├── email/
│   ├── sms/
│   ├── push/
│   ├── meetings/
│   ├── calendar/
│   └── storage/
├── api/                        # HTTP interface layer (see §8)
│   ├── v1/
│   └── platform/
├── web/                        # PWA-serving views, templates, static
└── tests/
    ├── unit/
    ├── integration/
    ├── authorization/
    ├── tenancy/
    └── architecture/           # boundary enforcement tests
```

## 3. Anatomy of a domain module

Every module in `domains/` has the same internal shape. The spec requires each module to
ship models, migrations, services, permissions, API, validation, audit requirements and
three classes of test (QUALITY).

```text
domains/<domain>/
├── models.py            # ORM models; tenant-scoped; constraints declared here
├── migrations/
├── services/            # PUBLIC API of this module; transaction boundaries
│   ├── __init__.py      # explicit re-export of the module's public surface
│   └── <use_case>.py
├── domain/              # pure logic: entities, value objects, engines, state machines
├── policies.py          # authorization policies for this domain's objects
├── permissions.py       # permission codename definitions this domain owns
├── selectors.py         # read queries; always tenant-scoped
├── events.py            # domain event types this module publishes
├── audit.py             # audit action definitions this module emits
├── schemas.py           # input/output contracts
├── apps.py
└── tests/
    ├── test_domain.py           # pure logic
    ├── test_services.py         # use cases, transactions
    ├── test_authorization.py    # who may and may not
    └── test_tenancy.py          # School A cannot reach School B
```

Rule: `services/__init__.py` is the module's contract. Anything not exported there is
internal. Other modules import only from `domains.<x>.services`, never from
`domains.<x>.models` or `domains.<x>.selectors`.

## 4. `platform_core` — the kernel

Cross-cutting mechanisms every domain depends on. Kernel modules may not import from
`domains/`, `control_plane/`, `integrations/` or `api/`. This keeps the kernel acyclic
and independently testable.

| Module | Responsibility | Key requirement |
|---|---|---|
| `tenancy` | Tenant context, scoped managers, RLS session binding, base models | MULTI-TENANCY |
| `identity` | User, credentials, MFA, sessions, devices, principals | SECURITY, IDENTITY AND ROLES |
| `authorization` | Permission registry, role templates, scopes, policy engine, grants | IDENTITY AND ROLES |
| `audit` | Append-only audit event recording, hash chaining | AUDIT LOGGING |
| `events` | Domain event contracts, transactional outbox, dispatcher | EVENT SYSTEM |
| `storage` | Private object storage abstraction, upload pipeline, signed access | SECURITY, EXAM/CBT SECURITY |
| `notifications` | Inbox, delivery orchestration, channel routing, preferences | NOTIFICATION CENTER |
| `branding` | PlatformBrand and SchoolBrand resolution, template context | PRODUCT IDENTITY, SCHOOL BRANDING |
| `featureflags` | Per-school module enable/disable, entitlement checks | FEATURE FLAGS |
| `configuration` | Versioned tenant configuration, custom fields substrate | GENERAL ENGINEERING PRINCIPLE |
| `common` | Money, date/period helpers, pagination, errors, idempotency keys | CORE ENGINEERING REQUIREMENTS |

`common.money` deserves explicit mention: money is an integer minor-unit amount plus an
ISO currency code, never a float, and never a bare `Decimal` without currency. Mixing
currencies raises rather than silently coercing (INTERNATIONALIZATION requires future
multi-currency).

## 5. Business domains

| Module | Owns | Notable invariants |
|---|---|---|
| `organization` | Organization, School, Campus, SchoolBrand, onboarding state | School may exist without Organization; Campus optional |
| `academics` | AcademicSession, Term, Department, SchoolClass, ClassArm, Subject, assignments | Class names are data; ordering and progression are configuration |
| `enrollment` | Student, Guardian, GuardianRelationship, Enrollment, promotion, alumni | Enrollment is per session; never overwritten (PROMOTION) |
| `assessment` | AssessmentScheme, AssessmentComponent, GradeScale, RubricKey, Score | Component weights validated; value types include non-numeric |
| `results` | Result computation engine, ranking, workflow, ResultPublication, amendments, broadsheet | One engine for report card and broadsheet (PD-010); rank never writable (PD-008) |
| `attendance` | Student and staff attendance, configurable states, statistics | States are configuration |
| `finance` | FeeType, FeeStructure, Invoice, InvoiceLine, Payment, Receipt, Discount, Expense, approval, budget | Immutable ledger entries; void/reversal not delete |
| `communication` | Conversation, Message, MessageShare, announcements, parent channels | Tagging shares one context, never whole history |
| `staffquery` | Query, deadlines, escalation, CC, response lifecycle | Sensitive employee data; distinct from messaging |
| `learning` | Course resources, topics, lessons, assignments, submissions, feedback, virtual class scheduling | Meeting link opened is not attendance |
| `examination` | Exam definition, candidate eligibility, attempt, delivery, timing, marking | Never pre-send unavailable questions (PD-020) |
| `questionbank` | Question Vault, questions, options, pools, import pipeline, canonical content | Parsing success is not approval (PD-018) |
| `documents` | Templated official document generation, signatures, verification | Branded; future verifiable credentials |
| `calendar` | Internal calendar as source of truth, events, appointments | External calendars are integrations (PD-017) |
| `admissions` | Application through enrollment handoff | No re-entry of applicant data |
| `consent` | Consent requests, versioned policy, decisions | Records document version at decision time |
| `analytics` | Read-model aggregation, dashboards, drill-down, exports | Permission-aware; never leaks across tenant or scope |

Modules named in the spec as future work (library, inventory, transport, pickup, health,
safeguarding, HR, timetable, form builder, workflow engine) are not created as empty apps
now. Their data ownership and integration points are reserved in `02-DOMAIN-MODEL.md` §12
and scheduled in `docs/roadmap/V1-V2-FUTURE.md`. Creating dozens of empty apps would be
noise, not architecture.

Two of them are called out because their sensitivity affects design now:
`health` and `safeguarding` must be separate, individually permissioned modules with
their own access grants and audit stream. "Do not store safeguarding information in
ordinary notes/chat" (SAFEGUARDING). The communication and enrollment models must not
become a dumping ground for that data, so no free-text "notes" field on Student is
provided as a general-purpose store.

## 6. `control_plane`

The platform operator plane. Separate module tree, separate URL prefix, separate
permission namespace, separate session domain.

| Module | Responsibility |
|---|---|
| `tenants` | Provisioning, lifecycle, domain configuration, quota, onboarding oversight |
| `subscriptions` | Plans, entitlements, SaaS invoicing, reminders, suspension, metering |
| `support` | Ticketing, reason-bound time-limited access grants, impersonation with visible indication |
| `observability` | Operational health surfaces, queue and job health, integration failure surfaces |

Hard rule: `control_plane` may call `domains.*.services` only through explicitly declared,
individually permissioned, audited operations. It may not import domain models directly
and may not construct raw querysets over tenant data. This is what makes "programmer is
not synonymous with can read every school's data" enforceable rather than aspirational.

## 7. `integrations`

Adapters only. Each provider integration implements a port owned by a domain or kernel
module.

| Adapter package | Implements port defined in |
|---|---|
| `payments` | `domains.finance` PaymentProvider port |
| `email`, `sms`, `push` | `platform_core.notifications` channel ports |
| `meetings` | `domains.learning` MeetingProvider port |
| `calendar` | `domains.calendar` CalendarProvider port |
| `storage` | `platform_core.storage` StorageProvider port |

Rules:

1. An adapter may import the port it implements. It may not import any other domain.
2. No domain may import an adapter. Selection happens through configuration and a
   registry (`12-INTEGRATIONS-AND-PROVIDERS.md`).
3. Vendor names appear only inside `integrations/` and configuration. A grep test asserts
   no vendor identifier appears in `domains/` or `platform_core/`
   (FUTURE 50-YEAR ARCHITECTURE, PD-026).

## 8. `api` — interface layer

Versioned. `api/v1/` for the tenant plane, `api/platform/` for the control plane.

Per resource: routing, request schema, response schema, pagination, error mapping. Each
handler resolves the caller, calls exactly one service function, and renders the result.

Forbidden in `api/`: ORM queries, `.objects` access, transaction management, business
branching, permission logic written inline. Permission enforcement lives in policies
invoked by services; the API layer may additionally declare a coarse required permission
for early rejection, but the service remains the authoritative gate. This deliberate
redundancy is defense in depth, not duplication of logic.

Uniform error envelope with stable machine-readable codes (CORE ENGINEERING REQUIREMENTS:
"Consistent error responses"). Every collection endpoint is paginated by default with a
maximum page size (LOW BANDWIDTH).

## 9. Dependency rules

```mermaid
graph TD
    API["api"] --> DOM["domains"]
    API --> CP["control_plane"]
    WEB["web"] --> DOM
    CP --> DOMS["domains services only"]
    DOM --> PC["platform_core"]
    CP --> PC
    INT["integrations"] --> PORTS["ports in domains/platform_core"]
    PC --> COMMON["platform_core.common"]

    DOM -.->|"forbidden"| API
    PC -.->|"forbidden"| DOM
    PC -.->|"forbidden"| INT
    DOM -.->|"forbidden"| INT
```

| Rule | Statement |
|---|---|
| R1 | `platform_core` must not import `domains`, `control_plane`, `integrations`, `api`, `web` |
| R2 | A domain must not import another domain's `models`, `selectors`, or internal `domain/` package |
| R3 | Cross-domain calls go through `domains.<x>.services` public exports only |
| R4 | No domain may import `integrations` |
| R5 | `api` and `web` must not import domain `models` or open transactions |
| R6 | `control_plane` must not import domain `models` |
| R7 | No module may import `config` except at startup wiring points |
| R8 | No import cycles anywhere |
| R9 | Vendor names appear only in `integrations` and configuration |
| R10 | Only `platform_core.tenancy` base managers are used for tenant-scoped models |

## 10. Enforcement

Rules that are not tested are decoration. `tests/architecture/` contains:

| Test | Asserts |
|---|---|
| `test_import_boundaries.py` | R1–R7 by static import graph analysis over the AST |
| `test_no_cycles.py` | R8 |
| `test_no_vendor_names_in_core.py` | R9 |
| `test_tenant_scoped_models.py` | Every model inheriting the tenant base uses the scoped manager; every tenant model has a tenant FK and a tenant-prefixed index |
| `test_services_are_public_api.py` | R3: no import reaches past `services` into another domain |
| `test_no_business_logic_in_api.py` | No `.objects`, `atomic`, or model imports inside `api/` |
| `test_every_domain_has_required_parts.py` | QUALITY checklist: models, migrations, services, policies, permissions, tests present |
| `test_no_hardcoded_academic_structures.py` | Forbidden literals (JSS, SS1, Nursery, Creche, and grade-boundary constants) absent from `domains/` |
| `test_no_platform_brand_literal.py` | Literal product name absent from business logic |
| `test_money_types.py` | No float arithmetic on monetary fields |

These run in CI and block merge. Cross-domain access via a service call is allowed;
reaching into another domain's tables is not.

## 11. Cross-domain interaction patterns

Three permitted patterns, in order of preference:

1. **Domain event, asynchronous** (default). Producer commits an event to the outbox;
   consumers react after commit. Used for notifications, analytics projection, integration
   side effects. Keeps modules decoupled (`09-EVENTS-AND-OUTBOX.md`).
2. **Service call, synchronous** (when the caller needs the outcome atomically). Example:
   publishing results must confirm the term exists and is open, so `results` calls
   `academics.services.get_open_term`.
3. **Read model** (when a module needs another's data for display or aggregate reporting).
   `analytics` reads projections built from events rather than joining across domain
   tables.

Anti-pattern, explicitly forbidden: a domain reaching directly into another domain's
tables because a join is convenient. That is how a modular monolith dies.

## 12. Shared reference data problem

Some entities are referenced almost everywhere: School, AcademicSession, Term, Student,
SchoolClass. Strict "no cross-domain model import" would force absurd indirection.

Resolution: `organization`, `academics` and `enrollment` are designated **foundation
domains**. Other domains may hold foreign keys to their models, and only their models,
because a database-level relationship is required for integrity constraints. All
behaviour still goes through services; foreign keys grant referential integrity, not
permission to embed another domain's business rules.

The boundary test encodes this allowance explicitly, so the exception is visible and
bounded rather than ambient.

## 13. Migration discipline

- One logical change per migration; no squashing history that other environments have applied.
- Destructive operations require an ADR. Dropping a column holding academic or financial
  data conflicts with "Historical information must never be destroyed"
  (ACADEMIC DATA MODEL).
- Every tenant-scoped table carries a tenant foreign key with a composite index leading on
  tenant, and a `CHECK` or RLS policy preventing untenanted rows (`03-TENANCY.md`).
- Data migrations that touch results or money must be idempotent, reversible where
  possible, and audited.
- Constraints live in the database, not only in `clean()`. The spec demands "Database
  constraints" (CORE ENGINEERING REQUIREMENTS): unique-together for natural keys,
  exclusion constraints for overlapping periods, check constraints for weight totals and
  non-negative money, and foreign keys with deliberate `on_delete` semantics
  (`PROTECT` for academic and financial records, never silent cascade).

## 14. Testing obligations

§10 lists the tests that enforce the import graph. The remaining claims in this document need their
own assertions, because §11 to §13 describe discipline rather than structure, and discipline without a
test is an intention.

| Test | Asserts |
|---|---|
| `test_no_cross_domain_orm_writes.py` | A domain writes only its own tables. The §12 foreign-key allowance permits references, not writes |
| `test_reference_data_ownership.py` | Each shared reference table has exactly one owning domain, and no second domain declares a model against it (§12) |
| `test_migration_is_not_destructive.py` | No migration drops or alters the type of a column on an academic or financial model without a referenced ADR (§13) |
| `test_on_delete_semantics.py` | Every foreign key into results, scores, invoices, payments and audit uses `PROTECT`, never `CASCADE` (§13) |
| `test_tenant_column_and_index.py` | Every tenant-scoped table has a non-null tenant foreign key and a composite index leading on it (§13) |
| `test_no_untenanted_rows_possible.py` | An insert without a tenant is refused by constraint or RLS, not merely by the ORM (§13) |
| `test_data_migration_idempotence.py` | Data migrations touching results or money produce the same end state when applied twice (§13) |

The `on_delete` test is the one that matters most in combination with ADR-0017: since no hard delete
exists, a stray `CASCADE` is not a bug that surfaces in normal operation. It surfaces the first time
someone tries to remove a row, which is exactly the moment when losing a child's academic history
would be least recoverable.

