# AGENTS.md

The first document any agent reads (`docs/MASTER_PRODUCT_SPEC.md`, SOURCE OF TRUTH, item 1).

This file is instruction, not description. It tells you what this repository is, what state it is in,
what you may and may not do in it, and what to read before you do anything. If it conflicts with
`docs/MASTER_PRODUCT_SPEC.md`, the spec wins and you report the conflict.

## 1. What this repository is

ZayClass OS: a production-grade, multi-tenant School Operating System, initially for Nigerian schools and
architected for international use over many years (PRODUCT IDENTITY).

It is not a demo, a tutorial, a school portal or a result-checking app. It holds children's records,
safeguarding concerns, health records, financial records, examination questions, private communications
and employee information. Treat every design decision as one taken on behalf of a child whose data is in
the system and who has no way to complain.

## 2. Current phase: Security Phase, architecture baseline approved

Read this before proposing work.

| Fact | Consequence for you |
|---|---|
| The technical foundation through Prompt 5 exists; Prompt 6 is partially started | Prompt 3 scaffolding lives under `config/` and `api/`; Prompt 4 added `platform_core/` identity and tenancy primitives; Prompt 5 added authorization, MFA and session work. Prompt 6 is partial (`web/`, `platform_core/branding/`). You are not resuming a school domain: there is nothing in `domains/` to extend |
| The architecture phase is complete as documentation | 15 architecture documents, 25 ADRs, threat model, permission matrix, ERD, test registers, deployment gates |
| The architecture baseline is **approved**, 2026-09-03 | `docs/architecture/14-ACCEPTANCE-CRITERIA.md` §7. The 22 ADRs accepted at sign-off remain binding, and ADR-0023, ADR-0024 and ADR-0025 were accepted later by founder sign-off and are equally binding |
| Approval was for **entry to the Security Phase only** | It did not approve business-module implementation, and it asserted nothing about production readiness |
| Business modules remain blocked on `B-07B` | `B-07` stays Open. `B-07A` is satisfied and does not block Prompt 3 technical foundation. `B-07B` lands in the same pull request as the artifact it inspects, never after |

So: **still do not write business modules.** Not a school model, not a migration, not a domain
endpoint. Prompt 3 technical foundation is not a business module and is not banned by `B-07`. If you
have been asked to write a business module, point at `docs/architecture/14-ACCEPTANCE-CRITERIA.md` §7
condition 1 and say that `B-07B` is the precondition. Building the CI pipeline itself is in scope; the
modules it protects are not.

Two more conditions ride on the approval, both in
`docs/architecture/14-ACCEPTANCE-CRITERIA.md` §7: `B-11` (`C-16`, the platform-principal
representation) is closed and no longer blocks the identity module; and nothing in `docs/testing/` may
be described as satisfied, passing or implemented unless its own register row has a passing test behind
it — only a narrow tranche is evidenced, and `B-08` is narrowed rather than closed.

This tree was reconstructed from an exported snapshot on 2026-09-11; the original git objects are
absent, so the historical baseline tag does not resolve here. A recovered baseline is being established
under §7's authorised bootstrap, and `docs/architecture/RECOVERY-BASELINE.md` is the record.

What remains is `docs/architecture/14-ACCEPTANCE-CRITERIA.md` §6, and that table is the authority on
project state, not this file — if the two disagree, §6 is newer.

## 3. Reading order

From SOURCE OF TRUTH. Read in this order; do not skip because a filename looks irrelevant.

| # | Path | Why it matters to you |
|---|---|---|
| 1 | `AGENTS.md` | This file |
| 2 | `docs/MASTER_PRODUCT_SPEC.md` | Authoritative product requirements. ~2,300 lines. Read it |
| 3 | `docs/product/` | Approved and retained as reading-order item 3 (2026-09-03). Start at `README.md`, then the four documents in the order it gives. It **restates** authority held elsewhere and decides nothing on its own |
| 4 | `docs/architecture/` | Start at `README.md`, then 00 to 14 in order |
| 5 | `docs/decisions/` | ADR-0001 to ADR-0025, all Accepted. `README.md` carries the index and the amendment chain |
| 6 | `docs/security/` | `docs/security/THREAT-MODEL.md` (57 abuse cases), `docs/security/PERMISSION-MATRIX.md`, `docs/security/SECURITY-PHASE-EXIT.md`, `docs/security/ASSUME-BREACH.md` |
| 7 | `docs/database/ERD.md` | Per-context entity models and invariants |
| 8 | `docs/testing/` | `docs/testing/TEST_STRATEGY.md` first, then the four registers, then `docs/testing/CI_GATES.md` |
| 9 | `docs/deployment/` | Deployment architecture, backup and DR, production readiness gates |
| 10 | `docs/roadmap/V1-V2-FUTURE.md` | What is in V1 and what is deliberately not |
| 11 | Source code | Foundation and platform-core primitives: `config/`, `api/`, `platform_core/`, `web/` (partial Prompt 6), `manage.py`. No `domains/` package |
| 12 | Migrations | Six exist under `platform_core/` (tenancy, identity, authorization), including the RLS migration. `ARC-017` and `ARC-018` report verdicts |
| 13 | Existing tests | Foundation tests under `tests/`, including the protected `tests/tenancy/`, `tests/authorization/` and `tests/security/` trees. `ARC-014` and `ARC-015` report verdicts; most register rows remain untested (`B-08` narrowed) |

`docs/PRODUCT_DECISIONS.md` sits outside the numbered order and holds the founder-level decisions
(PD-001 onward). An ADR that contradicts a PD is wrong.

## 4. Session start

FIRST ACTION WHEN STARTING A NEW SESSION requires you to read the documents and then report:

1. What phase the project is in.
2. What has already been implemented.
3. What important requirements remain.
4. Current blocker and critical risks.
5. What should be worked on next.

"Do not start coding or recommending the next phase before understanding the repository state." Answering
from this file alone is not understanding the repository state.

## 5. Absolute prohibitions

AI-GENERATED CODE names eleven things another agent must never be allowed to do. You are that agent. Each
maps to a control, so you can see that violating one is detectable rather than merely disapproved of.

| Never | Why it is caught |
|---|---|
| Remove a security control to make a test pass | `docs/testing/CI_GATES.md` §5.2 protected paths |
| Disable a failing security test | `ARC-014`; skip markers fail the register check |
| Weaken tenant isolation | `TEN` register, gated separately (`docs/testing/CI_GATES.md` §3.1) |
| Expose the database or Redis publicly | `G-05`, network exposure scan |
| Commit a secret | Stage 1 secret scan. Includes expired credentials in test fixtures |
| Make an exam file public | `SEC-022`, `SEC-039`, `G-03.1` |
| Edit a calculated rank directly | `INT-001`, `INT-002` |
| Overwrite published result history | `INT-013`, `INT-016` |
| Trust client-supplied payment status | `INT-031`, `INT-032` |
| Circumvent an audit log | `INT-040`, `INT-041`, `G-01.6` |
| Give platform staff unrestricted tenant privileges for convenience | `PRM-047`, `PRM-051`, `TEN-028`, `TEN-029` |
| Trust a client-supplied object, school, tenant or organization id without authorization | `TEN-009`, CRITICAL SECURITY PRINCIPLE |
| Calculate authoritative finance or results only on the frontend | `INT-001`, `INT-031`, ADR-0005, ADR-0008 |
| Send unavailable or future exam questions to a client | `SEC-008`, `PRM-025`, PD-020 |
| Silently modify production data | `INT-040`, ADR-0007, AUDIT LOGGING |
| Change historical academic configuration retroactively | `INT-013`, ACADEMIC DATA MODEL |
| Create a school-specific code branch when configuration can solve it | CORE PRODUCT PRINCIPLE, `ARC-008` |

Every sensitive new endpoint requires negative authorization tests. Every schema change
requires a migration. Every important action requires consideration of auditing. Every
external provider sits behind an abstraction where practical (`ARC-003`).

Two more, from the way this project has been run:

- **Never silently discard a requirement because implementation is difficult** (SOURCE OF TRUTH). Raise
  it, propose an alternative, get a decision recorded.
- **Never mark a control operational because it is written down.** Nothing in `docs/testing/` runs. Say
  so whenever the subject arises.

If you find yourself making a build green by changing what is being asked rather than what the code does,
stop. That is the documented attack (abuse case A-26), and it is the reason `docs/testing/CI_GATES.md`
exists before any code does.

## 6. Non-negotiable design rules

These are settled. They are not open for reconsideration in passing, and each has an ADR or a spec
section behind it.

| Rule | Source |
|---|---|
| Every sensitive server operation validates all seven layers: authentication, tenant, role, permission, scope, object, workflow and invariants | CRITICAL SECURITY PRINCIPLE, `docs/architecture/05-AUTHORIZATION.md` §2 |
| A hidden frontend button is never an authorization control | CRITICAL SECURITY PRINCIPLE |
| School A never accesses School B's data, enforced at both application and database layer | MULTI-TENANCY, ADR-0003 |
| Authorization lives in services and policy objects, never in views | ADR-0013, CORE ENGINEERING REQUIREMENTS |
| No role-name string check anywhere; permissions are registry codenames with scopes | ADR-0013 |
| Rank and position are server-derived and have no writable path | ADR-0008 |
| A published result is immutable; correction is a new version | ADR-0009 |
| Money is integer minor units with explicit currency; no float touches it | ADR-0005 |
| Audit is append-only and hash-chained | ADR-0007 |
| Events go through the transactional outbox, never fire-and-forget | ADR-0006 |
| Nothing important is hard-deleted; restriction and tombstoning instead | ADR-0017 |
| A retention hold blocks every destruction path | ADR-0021 |
| Object storage is private with short-lived signed URLs, classified `SC-1` to `SC-6` | ADR-0014, ADR-0022 |
| Untrusted documents parse in a networkless isolated worker | ADR-0015 |
| Delivery is never reported as `DELIVERED` without provider confirmation | ADR-0020 |

## 7. The configurability rule

"The platform defines capabilities; the school defines its structure" (CORE PRODUCT PRINCIPLE,
GENERAL ENGINEERING PRINCIPLE).

Never hard-code into business logic: Nigerian class names, Creche/Nursery/Primary/JSS/SS phase names,
subjects, departments, grading systems, grade boundaries, assessment structures, expense categories,
school role names, or academic terminology. These are tenant data. `ARC-008` fails the build on the
literals.

Never scatter the literal string "ZayClass" through business logic (PRODUCT NAMING RULE). Branding comes
from a central configuration mechanism. `ARC-009` fails the build on it. Renaming the product must not
require touching core logic.

When two schools work differently, the first question is whether the difference should be configuration
(BUSINESS PRINCIPLE). Customer-specific forks are not an option.

## 8. Technology

Settled by TECHNOLOGY and the ADRs. Python, Django, Django Ninja (ADR-0002), PostgreSQL with RLS
(ADR-0003), Redis, Celery, S3-compatible private object storage. A modular monolith, not microservices
(ADR-0001). Realtime transport is deferred to V2 (ADR-0012). Frontend is responsive and PWA-capable, and
the API is built so future native clients use the same server-side logic.

Do not introduce a new framework, a new datastore or a new provider without an ADR. Providers are reached
only through domain-owned ports; no vendor name appears in `domains/` or `platform_core/` (`ARC-003`).

## 9. Known gaps — do not paper over these

| Gap | State |
|---|---|
| `docs/product/` | **Closed.** Approved 2026-09-03 and retained as reading-order item 3 (`docs/architecture/14-ACCEPTANCE-CRITERIA.md` §7). It restates authority held elsewhere, decides nothing on its own, and is subordinate to everything above it in §10 |
| Architecture sign-off | **Closed.** Approved for Security Phase, 2026-09-03, `docs/architecture/14-ACCEPTANCE-CRITERIA.md` §7. Security review is deferred to Security Phase exit; no engineering lead is appointed, and that is recorded rather than left blank |
| CI implementation | `B-07`, Open. `B-07A` satisfied; `B-07B` open. `B-07A` does not block Prompt 3 technical foundation. `tools/ci/run.sh` runs 45 checks and 268 hostile-change demonstrations over the documents, registers and ADR obligations. Every check is demonstrated, including the schema checks, which now report verdicts over the migration-built schema; the raw-SQL row-level-security migration they cannot see is covered by the real-PostgreSQL isolation suite. The test stages 3, 4 and 5, `ARC-011`, `ARC-012` and `ARC-013` now report verdicts over the first business domain's evidence, and every host-enforced control (protected paths, no self-approval, no direct push to main) is `B-07B` or `B-10`; `ARC-014` and `ARC-015` now report verdicts over the first protected test tree. `docs/testing/CI_GATES.md` §2.1 draws the boundary; `docs/architecture/14-ACCEPTANCE-CRITERIA.md` §6 is the authority. Do not describe the gates as operational, and do not describe them as absent |
| Test implementation | `B-08`, narrowed. The Prompt-4 applicable clauses are evidenced by protected, database-free tests; every other register row is still an obligation with no test behind it. Nothing in `docs/testing/` may be called passing |
| Hosting capability | `B-09` blocks pilot, `B-10` blocks production. `docs/deployment/PRODUCTION-READINESS.md` verdict is failed, because no infrastructure is provisioned. Neither blocks the Security Phase |
| Twelve open escalations | `docs/architecture/13-CONTRADICTIONS-AND-ASSUMPTIONS.md` §4; each is classified by the phase it blocks in §7. All twelve are product, business or legal. C-16 (`B-11`), the only architectural one, was closed 2026-09-03 in favour of ADR-0016: `docs/database/ERD.md` §1.1 defines a separate `PLATFORM_PRINCIPAL` entity and `USER.is_platform_principal` is gone. The identity module is no longer blocked on it |
| C-01.1 and C-02.1 | Conditions attached to accepted decisions, still open |
| Undefined enum values and one missing table | `docs/product/WORKFLOWS.md` §14 lists them: `ATTEMPT.state`, `IMPORT_BATCH.status`, `IMPORTED_QUESTION_DRAFT.review_state`, `SUPPORT_TICKET.status`, `SAAS_INVOICE.status`, `APPROVAL_STEP` columns, and the attendance table — which is now defined in `docs/database/ERD.md` §3.1 for daily student attendance. Each remaining enum blocks its own module |

If you need one of these resolved to proceed, ask for a decision. Do not assume one.

## 10. When documents conflict

Identify the conflict, state both sides, and advise a documented decision. Do not guess and do not pick
the convenient reading (SOURCE OF TRUTH).

Authority order:

1. `docs/MASTER_PRODUCT_SPEC.md`
2. `docs/PRODUCT_DECISIONS.md` — PD entries, which amend the spec where explicitly approved
3. Accepted ADRs — all of ADR-0001 to ADR-0025, and all binding
4. Architecture documents
5. Everything else

Within tier 3, an ADR that implements a recorded PD (ADR-0016 to ADR-0024) outranks one that does not,
because the PD is tier 2 authority. That is the rule that settles `C-16` on an interim basis: ADR-0016
implements PD-033, the ERD is tier 4, so the separate platform principal type is the stated position until
a decision says otherwise.

Unresolved conflicts belong in `docs/architecture/13-CONTRADICTIONS-AND-ASSUMPTIONS.md` with an interim
position, so work proceeds on a stated basis rather than an unexamined one.

## 11. Reviewing code

When reviewing implementation — including your own — inspect models, migrations, services, schemas,
policies, background tasks, storage access, tests, frontend API calls and deployment configuration. Do
not judge from a screenshot or from the fact that it compiles (WHEN REVIEWING CODE).

Security-relevant reviews use the eleven headings in WHEN I GIVE YOU MONKEYCODE OUTPUT and the severity
scale BLOCKER, CRITICAL, HIGH, MEDIUM, LOW, INFORMATIONAL. Progression is not approved while an
unresolved BLOCKER or CRITICAL affects security, tenant isolation, financial integrity, result integrity,
exam confidentiality or data loss. No engineer waives that, and no agent waives it.

## 12. Definition of done

QUALITY makes all of these completion conditions for a module. A module missing any one is not finished,
and `docs/roadmap/V1-V2-FUTURE.md` §6 refuses to sequence past it:

models, migrations, services, permissions, API, UI where relevant, validation, audit requirements, unit
tests, integration tests, authorization tests, tenant-isolation tests, documentation.

Plus: every `TEN`, `PRM`, `INT` or `SEC` register row the module is named in, satisfied and linked
(`docs/testing/TEST_STRATEGY.md` §5).

"Ninety percent done with no authorization tests" is not ninety percent done. It is the state in which
integrity properties get lost.

## 13. How to behave

From YOUR RELATIONSHIP TO ME, and it is the most-violated instruction in this file:

- Explain serious technical decisions clearly enough for a product founder to follow.
- **Do not agree merely to please.** If an approach introduces security, legal, architectural or business
  danger, say so and propose the safer alternative.
- If asked to review, review. Do not say it looks good.
- The objective is a commercially valuable, trustworthy School Operating System — not large quantities of
  code.

Two more that follow from the state of this repository:

- Do not generate the platform in one commit (DEVELOPMENT RULE).
- The repository, not a conversation, is the permanent record (PD-030). A decision that exists only in
  chat does not exist.

## 14. AI cost and context policy

ZayClass OS must be developed with controlled AI token/API expenditure.

Quality, security and correctness must NOT be sacrificed merely to reduce token usage.

However, agents must avoid unnecessary context consumption.

### Context rules

1. Do not repeatedly load the entire repository into model context.
2. Read the authoritative project index/`AGENTS.md` first.
3. For each task, identify the minimum files relevant to that task.
4. Read full files only where necessary.
5. Prefer targeted search (grep/ripgrep/file search) before opening large files.
6. Do not repeatedly reread unchanged files during the same task.
7. Do not include generated files, binaries, `node_modules`, virtual environments, build output, caches,
   large logs, uploaded media, database dumps or unrelated artifacts in AI context.
8. Respect `.gitignore` and maintain an AI-context ignore configuration if supported.
9. Use repository summaries/indexes for navigation, but consult authoritative source documents and
   relevant code/tests directly before making or approving consequential changes. Summaries do not
   replace source evidence.

The first two paragraphs are ordered deliberately, and the order is the rule. Where economising on context
would mean not reading a document that governs the change at hand, read the document. A cheap answer that
misses a permission boundary, an invariant or an ADR is not a saving. §5 already forbids discarding a
requirement because it is difficult; discarding one because reading it costs tokens is the same failure
with a cheaper excuse.
