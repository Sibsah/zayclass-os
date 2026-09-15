# ZayClass OS — Product Documentation Index

Status: Approved and retained as reading-order item 3, 2026-09-03
(`../architecture/14-ACCEPTANCE-CRITERIA.md` §7)
Authority: subordinate to `../MASTER_PRODUCT_SPEC.md` and `../PRODUCT_DECISIONS.md`
Phase rule: business-module implementation remains blocked. The architecture baseline is approved for the
Security Phase only; `B-07` (a running CI pipeline) is the precondition for any application code
(MASTER_PRODUCT_SPEC.md, DEVELOPMENT RULE, item 10)

## What this directory is

The product-level view of ZayClass OS: what it is, who uses it, what it is made of, and how work moves
through it. It exists because the spec's own reading order puts it between the master specification and
the architecture, and reading the architecture without it means meeting mechanisms before requirements.

**It decides nothing.** Approval confirmed the directory's place in the reading order; it did not promote
its contents to product authority. Every document here summarises and decomposes decisions recorded
elsewhere. The authority order from `../../AGENTS.md` §10 applies without exception:
`../MASTER_PRODUCT_SPEC.md`, then `../PRODUCT_DECISIONS.md`, then the Accepted ADRs, then architecture
documents, then everything else — and this directory is "everything else". If a document here disagrees
with any of them, the document here is a defect. Report the conflict rather than reconciling it locally.

## Reading order

| # | Document | Covers |
|---|---|---|
| 1 | `PRODUCT_OVERVIEW.md` | What the product is and is not, who it is for, the configurability principle, hierarchy, branding, non-functional commitments, the non-negotiable integrity properties |
| 2 | `ROLES_AND_PERSONAS.md` | The two identity planes, sixteen tenant role templates, three platform templates, scope, guardians and students, consultants, restricted-category designated roles, MFA by principal class |
| 3 | `MODULE_CATALOG.md` | The four trees, eleven platform-core mechanisms, business domains with release tier, control plane, integrations, reserved future shapes, what "this module exists" means |
| 4 | `WORKFLOWS.md` | Onboarding, the result lifecycle, fees and payments, CBT delivery, question import, message sharing, restriction and retention, exceptional access, support access, subscriptions, notification delivery |

## Where authority actually lives

Each product document defers to a specific source. Knowing which one saves an argument.

| Subject | Authority |
|---|---|
| Product requirements | `../MASTER_PRODUCT_SPEC.md` |
| Founder-level product decisions, PD-001 to PD-037 | `../PRODUCT_DECISIONS.md` |
| Permission codenames and role-template defaults | `../security/PERMISSION-MATRIX.md` |
| Module names, placement and import rules | `../architecture/01-MODULE-BOUNDARIES.md` |
| Bounded contexts, aggregates, state machines | `../architecture/02-DOMAIN-MODEL.md` |
| Entities, columns and enum values | `../database/ERD.md` |
| Release tier and sequencing | `../roadmap/V1-V2-FUTURE.md` |
| Project state and phase gate | `../architecture/14-ACCEPTANCE-CRITERIA.md` §6 |

## Open items this directory records rather than resolves

Naming these here so that a reader does not mistake an acknowledged gap for an oversight, and so that
nobody closes one by invention. Each is stated where it bites, in the document that would otherwise
appear to answer it.

| Item | Where |
|---|---|
| Disposition of this directory itself — populate or retire — is an open decision in `../architecture/14-ACCEPTANCE-CRITERIA.md` §6 | This file exists as the populate option, not as its approval |
| `PlatformUser` vs `PlatformPrincipal`: two names for one concept. **Closed as a decision.** ADR-0016 now records that `PlatformPrincipal` is the canonical architecture name for the type it originally labelled `PlatformUser`. The substantive half was `C-16` / `B-11` and is resolved: `../database/ERD.md` §1.1 defines a separate `PLATFORM_PRINCIPAL` entity. `PRM-066` to `PRM-069` assert the plane boundary | `ROLES_AND_PERSONAS.md` §1 |
| `arm` appears as a scope kind in `../architecture/05-AUTHORIZATION.md` §3 and not in its §5 table | `ROLES_AND_PERSONAS.md` §4 |
| Consultant end date has no home: no consultant entity in `../database/ERD.md` | `ROLES_AND_PERSONAS.md` §6 |
| `subscriptions` is a business module in the roadmap and a control-plane module in the boundaries document | `MODULE_CATALOG.md` §4 |
| `admissions`, `consent` and `analytics` exist as modules with no bounded-context node | `MODULE_CATALOG.md` §8 |
| Undefined enum values: `ATTEMPT.state`, `IMPORT_BATCH.status`, `IMPORTED_QUESTION_DRAFT.review_state`, `SUPPORT_TICKET.status`, `SAAS_INVOICE.status` | `WORKFLOWS.md` §14 |
| `APPROVAL_STEP` has no columns and the generic approval model is unspecified | `WORKFLOWS.md` §3 |
| No attendance table appears in the ERD | `WORKFLOWS.md` §13 |
| Result amendment approver authority, C-15; promotion confirmation authority, C-14 | `WORKFLOWS.md` §2, §12 |

## Current state

No application code exists. No module in `MODULE_CATALOG.md` exists. No workflow in `WORKFLOWS.md` runs.
The permission registry, policy layers and identity-plane guards now exist and run without a database, but
they are partial, and no permission in `ROLES_AND_PERSONAS.md` is enforced end to end until the modules
that use it exist.

`../architecture/14-ACCEPTANCE-CRITERIA.md` §6 is the authority on that state, and two of its rows are the
ones most easily misread as done: `../testing/` is a specification with partial, application-layer coverage
behind it, and `../testing/CI_GATES.md` specifies more gates than are implemented — the document, register
and obligation controls, including `ARC-014` and `ARC-015`, run on every change, and the test stages,
including the tenant-parameterization check `ARC-012`, now run as the first business domain lands, while
the host-enforced controls cannot run from inside a repository at all.
