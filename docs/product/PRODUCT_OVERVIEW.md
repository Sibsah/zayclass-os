# Product Overview

Status: Proposed
Authority: subordinate to `../MASTER_PRODUCT_SPEC.md` and `../PRODUCT_DECISIONS.md`
Traces to: MASTER_PRODUCT_SPEC.md — PRODUCT IDENTITY, PLATFORM ENGINEERING MANDATE, GENERAL ENGINEERING
PRINCIPLE, ARCHITECTURAL HIERARCHY, MULTI-TENANCY, PLATFORM DESIGN PRINCIPLE, LOW BANDWIDTH,
ACCESSIBILITY, INTERNATIONALIZATION, HOSTING

## 0. What this document is, and what it is not

This is the product-level entry point for reading order item 3 (`../MASTER_PRODUCT_SPEC.md`, SOURCE OF
TRUTH). It summarises and decomposes requirements that are stated authoritatively elsewhere. It decides
nothing.

If this document and `../MASTER_PRODUCT_SPEC.md` disagree, the spec is correct and this document is a
defect. If this document and a recorded decision in `../PRODUCT_DECISIONS.md` disagree, the decision is
correct. Report the conflict rather than reconciling it locally (`../../AGENTS.md` §10).

## 1. What ZayClass OS is

| Field | Value | Source |
|---|---|---|
| Product name | ZayClass OS | PRODUCT IDENTITY, PD-001 |
| Short name | ZayClass | PRODUCT IDENTITY, PD-001 |
| Category | Multi-Tenant School Operating System | PRODUCT IDENTITY |
| Working tagline | "The Operating System for Education" | PRODUCT IDENTITY |

"ZayClass OS is a production-grade, configurable, multi-tenant education operating platform initially
targeting Nigerian schools while being architected for international use" (PRODUCT IDENTITY).

PD-002 states the positioning in one line: ZayClass is a School Operating System, not merely a
school or result portal.

## 2. What it is not

Verbatim from PLATFORM ENGINEERING MANDATE:

- A tutorial
- A demo
- A result-checking website
- A prototype with fake security
- A single-school application

"It is a commercial SaaS product intended eventually to support potentially thousands of schools and
millions of users" (PLATFORM ENGINEERING MANDATE).

This list is not marketing. It is the reason the architecture carries costs a portal would not: database
level tenant isolation (ADR-0003), append-only hash-chained audit (ADR-0007), immutable result
publication (ADR-0009), and a separate control plane identity (ADR-0016). An engineer who treats the
system as a portal will find each of those an obstacle and remove it.

## 3. Who it is for

The system holds records belonging to children, and the person whose data is most at risk has no way to
complain. That framing governs the product, not only the security documents.

Primary institution: a school, operating independently or as part of an organization that owns several
schools, optionally across campuses (ARCHITECTURAL HIERARCHY). Its people are enumerated in
`ROLES_AND_PERSONAS.md`, which decomposes IDENTITY AND ROLES and `../security/PERMISSION-MATRIX.md`.

First market is Nigerian; the architecture is built for international operation over many years
(PRODUCT IDENTITY). That is recorded as an assumption rather than a fact: AS-01 in
`../architecture/13-CONTRADICTIONS-AND-ASSUMPTIONS.md` §5 states that if any Nigerian structure has been
hard-coded anywhere, international expansion becomes a rewrite.

## 4. The one principle that shapes everything

"The platform defines capabilities; each school defines its structure" (GENERAL ENGINEERING PRINCIPLE,
PD-003).

The following are tenant data, never business logic. CORE PRODUCT PRINCIPLE lists them and `ARC-008`
(`../testing/SECURITY_TEST_REGISTER.md` §8) is specified to fail the build on the literals:

| Configurable | Recorded as |
|---|---|
| Class names and ordering | PD-004 |
| Phase names such as Creche, Nursery, Primary, JSS, SS | CORE PRODUCT PRINCIPLE |
| Subjects, and their assignment to multiple classes | PD-005 |
| Departments | CORE PRODUCT PRINCIPLE |
| Assessment structures, components and weightings | PD-006 |
| Numeric and key/rubric assessment | PD-007 |
| Grading systems and grade boundaries | PD-006 |
| Expense categories | PD-012 |
| School role names and management titles | CORE PRODUCT PRINCIPLE, ADR-0013 |
| Consultant permissions | PD-013 |
| Approval workflows and thresholds | CORE PRODUCT PRINCIPLE |
| Academic terminology | CORE PRODUCT PRINCIPLE |
| External providers | CORE PRODUCT PRINCIPLE, `../architecture/12-INTEGRATIONS-AND-PROVIDERS.md` |

Consequence for product work: when two schools work differently, the first question is whether the
difference should be configuration (BUSINESS PRINCIPLE). Customer-specific forks are not an option, and
white-labelling must not produce one (WHITE-LABEL FUTURE).

Consequence for naming: the literal string "ZayClass" must not be scattered through business logic
(PRODUCT NAMING RULE). Branding resolves through `PlatformBrand` and `SchoolBrand`
(`../architecture/00-SYSTEM-ARCHITECTURE.md` §11), and `ARC-009` is specified to fail the build on the
literal. Renaming the product must not require touching core logic.

## 5. The institutional hierarchy

ARCHITECTURAL HIERARCHY, restated at TARGET DOMAIN HIERARCHY. Not every school needs every level, and
V1 need not expose every level, but the architecture accommodates them.

```mermaid
graph TD
    P["Platform"] --> O["Organization / school group"]
    O --> S["School"]
    S --> C["Campus"]
    S --> AS["Academic session"]
    AS --> T["Term"]
    S --> D["Department"]
    S --> CL["Class"]
    CL --> AR["Arm / stream"]
    CL --> SB["Subject"]
```

Two facts about this diagram that matter more than its shape:

- A school can operate entirely independently. Organization is optional structure, not a required
  parent (ARCHITECTURAL HIERARCHY).
- Group membership grants nothing. ADR-0004 decides that being in the same organization does not
  inherit access to a sibling school's data, and PD-033 adds that no owner receives cross-tenant access
  in V1, including owners of multi-school organizations.

## 6. Branding and delivery

The product ships two brand identities, and they are different concepts (PRODUCT IDENTITY, SCHOOL
BRANDING, PD-023):

| Concept | Owned by | Applies to |
|---|---|---|
| Platform brand | The platform | Legal identity, platform surfaces, "Powered by ZayClass OS" |
| School brand | Each school | Dashboard, login, reports, broadsheets, invoices, receipts, admission documents, certificates, testimonials, official letters, student and staff IDs, emails, PDFs, PWA |

Ordinary school administrators must not be able to modify platform or legal branding (PRODUCT IDENTITY);
`../architecture/05-AUTHORIZATION.md` §8 records that this is not grantable to the owner either.

Three delivery modes are supported, in order of what V1 provides (BRANDING, WHITE-LABEL FUTURE,
`../roadmap/V1-V2-FUTURE.md` §3 and §4):

1. Responsive PWA, school-branded after login. V1.
2. School-branded PWA install. V1 where the school configures it.
3. Premium white-label native builds. Future.

The honest limit is recorded in the spec rather than discovered later: a shared native application
cannot be assumed to swap its installed operating-system icon per tenant (BRANDING, PD-023).

Domain strategy supports both `school.zayclass.com` and, for schools with an existing site,
`portal.schooldomain.edu.ng` (DOMAIN STRATEGY). The spec explicitly refuses to assume domain ownership:
"Do not assume zayclass.com or any other domain belongs to the company until ownership is confirmed."

## 7. Non-functional commitments

These are product requirements, not polish. They come from LOW BANDWIDTH, ACCESSIBILITY,
INTERNATIONALIZATION, BACKUPS and HOSTING, and `../architecture/00-SYSTEM-ARCHITECTURE.md` §9 and §12
translate each into an architectural obligation.

| Commitment | Product requirement | Architectural expression |
|---|---|---|
| Low bandwidth | Optimize for Nigerian and emerging-market connectivity | Mandatory pagination on every collection endpoint, compression, server-side image derivatives, small default payloads with opt-in expansion, tenant-aware cache keys, idempotency keys, client-side draft queuing |
| Accessibility | Build toward WCAG-friendly UI: keyboard support, screen-reader semantics, contrast, text scaling, focus states, accessible forms | Semantic, keyboard-navigable, contrast-checked UI contracts |
| Internationalization | No hard-coded English UI text in business logic; language, timezone, date format and eventually currency adaptable | UTC storage with per-tenant timezone; translatable strings; money as integer minor units with explicit currency (ADR-0005) |
| Recoverability | A successful backup job is not evidence of recoverability | `../deployment/BACKUP-AND-DR.md`; restore drills gated by `G-04` |
| Hosting | "Do not assume basic shared hosting"; provider must remain replaceable | `../deployment/DEPLOYMENT-ARCHITECTURE.md` §10 disqualifies basic shared hosting; `G-05.4` disqualifies it by test |

No numeric availability or latency target exists anywhere in the repository.
`../architecture/00-SYSTEM-ARCHITECTURE.md` §14 states plainly that V1 targets a pilot cohort and that no
availability promise is made. RPO and RTO figures in `../deployment/BACKUP-AND-DR.md` §5 are targets that
must be validated by drills before being quoted to any customer.

## 8. What makes this product trustworthy

Ten adjectives from PLATFORM DESIGN PRINCIPLE, each with the product-visible behaviour it produces.
`../architecture/README.md` maps the same list to architectural mechanisms.

| Principle | What a school actually experiences |
|---|---|
| Secure | A permission that is not granted is refused by the server, whether or not the button is visible |
| Configurable | The school's own class names, subjects, assessment structure and grading appear, not a template's |
| Auditable | Every consequential action has a record of who did it, when, and why where a reason is required |
| Historically reproducible | A result published last term can be reproduced exactly, with the rules that produced it |
| Modular | A module the school does not use is not a liability it carries |
| International | Language, timezone, date format and currency adapt |
| Provider-independent | Changing payment or SMS provider does not change the school's data |
| Low-bandwidth conscious | The system is usable on the connection the school actually has |
| Accessible | Staff and students using assistive technology can do their work |
| Scalable | One school's exam window does not degrade another school's term |

## 9. The integrity properties that are not negotiable

These are the properties this product would rather fail loudly than quietly violate. Each is settled by
an ADR and named in `../architecture/14-ACCEPTANCE-CRITERIA.md` §3.

| Property | Decision |
|---|---|
| School A never reaches School B's data, enforced at application and database layer | ADR-0003 |
| Every sensitive server operation validates all seven authorization layers | ADR-0013, `../architecture/05-AUTHORIZATION.md` §2 |
| Rank and position are server-derived and have no writable path | ADR-0008 |
| A published result is immutable; correction is a new version | ADR-0009 |
| Exam questions are never delivered before their window, and never bulk-prefetched | ADR-0011 |
| Money is integer minor units with explicit currency | ADR-0005 |
| Payment status is never trusted from the client, and a webhook cannot double-credit | `../architecture/12-INTEGRATIONS-AND-PROVIDERS.md`, ADR-0006 |
| Audit is append-only and hash-chained | ADR-0007 |
| Nothing important is hard-deleted; restriction and tombstoning instead | ADR-0017 |
| A retention hold blocks every destruction path | ADR-0021 |
| Platform staff hold no automatic tenant access | ADR-0016 |
| Safeguarding and health are a restricted category with no standing access in any shipped role | ADR-0018, ADR-0019 |
| A tagged staff member sees the shared message context and nothing else | PD-014, VERY IMPORTANT SPECIAL REQUIREMENT |
| Delivery is never reported as `DELIVERED` without provider confirmation | ADR-0020 |

## 10. Current product state

The architecture baseline is approved for entry to the Security Phase, 2026-09-03
(`../architecture/14-ACCEPTANCE-CRITERIA.md` §7). No application code exists, which is deliberate and is
now held by two preconditions rather than one: "Do not implement business modules until architecture is
approved" (DEVELOPMENT RULE, item 10), and a running CI pipeline (`B-07`) before any application code
merges.

`../architecture/14-ACCEPTANCE-CRITERIA.md` §6 is the authority on project state. Two items in it are
worth restating here because they are the ones most easily misread as done:

- `../testing/` holds a specification, not coverage. Every register row is an obligation with no test
  behind it.
- `../testing/CI_GATES.md` specifies more gates than are implemented. The document, register and
  obligation controls run on every change; the test stages, the two traceability checks and the two
  schema checks do not, and the host-enforced controls cannot be enforced from inside a repository.
  Partially implemented is neither operational nor absent, and `B-07` stays open on the difference.

Production readiness is failed, because no infrastructure is provisioned
(`../deployment/PRODUCTION-READINESS.md` §9).

## 11. Where to go next

| Question | Document |
|---|---|
| Who uses the system and what may each do | `ROLES_AND_PERSONAS.md` |
| What modules exist and what each owns | `MODULE_CATALOG.md` |
| How work flows end to end, and what states things pass through | `WORKFLOWS.md` |
| What ships first, what is deferred, and in what order | `../roadmap/V1-V2-FUTURE.md` |
| The authoritative product decisions | `../PRODUCT_DECISIONS.md` |
| Requirements themselves | `../MASTER_PRODUCT_SPEC.md` |
