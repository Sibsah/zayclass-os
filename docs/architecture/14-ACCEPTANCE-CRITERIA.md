# 14 — Architecture Phase Acceptance Criteria

Status: **Approved for Security Phase**, 2026-09-03 (§7)
Traces to: MASTER_PRODUCT_SPEC.md — DEVELOPMENT RULE, QUALITY, TESTING, REVIEW SEVERITY, AI-GENERATED CODE, PLATFORM DESIGN PRINCIPLE

## 1. Why this document exists

"Do not implement business modules until architecture is approved." (DEVELOPMENT RULE, item 10)

That instruction only has force if "approved" means something specific. This document defines the exit
criteria for the Architecture Phase, so approval is a checkable state rather than an opinion, and so
nobody can claim the phase is complete because a lot of documents exist.

The phase is **approved for entry to the Security Phase** (§7). That is a narrow claim: §5.1 defines the
phase vocabulary and §6 lists every blocker that remains open, with the phase each one blocks. Approval
here is not a statement that the product is production-ready, that CI runs, or that any test exists.
Business-module implementation remains blocked on `B-07B`. Prompt 3 technical foundation is not a
business module and is not blocked by satisfied `B-07A`. `B-07` remains Open.

## 2. Required deliverables

The spec lists nine deliverables before implementation (DEVELOPMENT RULE, items 1-9).

| # | Required | Delivered as | Status |
|---|---|---|---|
| 1 | Inspect requirements | `../MASTER_PRODUCT_SPEC.md` read in full; traceability recorded in every document header | Done |
| 2 | Propose architecture | `00-SYSTEM-ARCHITECTURE.md` through `12-INTEGRATIONS-AND-PROVIDERS.md` | Done |
| 3 | Produce ADRs | `../decisions/ADR-0001` to `ADR-0022` | Done |
| 4 | Create domain boundaries | `01-MODULE-BOUNDARIES.md`, `02-DOMAIN-MODEL.md` | Done |
| 5 | Create implementation roadmap | `../roadmap/V1-V2-FUTURE.md` | Done |
| 6 | Create threat model | `../security/THREAT-MODEL.md` | Done |
| 7 | Create permission matrix | `../security/PERMISSION-MATRIX.md` | Done |
| 8 | Create data model / ERD | `../database/ERD.md` | Done |
| 9 | Identify unanswered assumptions | `13-CONTRADICTIONS-AND-ASSUMPTIONS.md` | Done; decided items in §3 and the C-16 resolution in §4; remaining open items and assumptions as that document records them |

Deliverables being present is necessary and not sufficient. Sections 3 to 5 are the substance.

## 3. Coverage criteria

Every one of these must be traceable to a specific section of a specific document. "It is implied
somewhere" does not count.

### Non-negotiable properties

| Property | Where it is established |
|---|---|
| Tenant isolation at application and database layer | `03-TENANCY.md`, ADR-0003 |
| Seven-layer authorization on every state change | `05-AUTHORIZATION.md`, ADR-0013 |
| Exam questions never delivered before their window | `02-DOMAIN-MODEL.md`, ADR-0011 |
| No public URLs for exam or tenant content | `06-STORAGE.md`, ADR-0014, ADR-0022 |
| Rank derived server-side, never writable | ADR-0008 |
| Published results immutable, amendments versioned and reproducible | ADR-0009 |
| Money never in floating point | ADR-0005 |
| Payment status never trusted from the client | `12-INTEGRATIONS-AND-PROVIDERS.md` |
| Webhooks cannot double-credit | `12-INTEGRATIONS-AND-PROVIDERS.md`, ADR-0006 |
| Audit append-only and tamper-evident | `10-AUDIT.md`, ADR-0007 |
| Platform staff have no automatic tenant access | ADR-0016 |
| Tenant user cannot become a platform administrator | ADR-0016, `03-TENANCY.md` |
| Tagged staff see only the shared message context | `02-DOMAIN-MODEL.md` |
| Group membership does not inherit school access | ADR-0004 |
| Untrusted documents parsed in isolation, no egress | `07-BACKGROUND-JOBS.md`, ADR-0015 |
| Historical data never destroyed by present configuration | `02-DOMAIN-MODEL.md`, `01-MODULE-BOUNDARIES.md` §13 |
| Erasure satisfied without hard deletion of retained records | ADR-0017, `10-AUDIT.md` §8 |
| Retention obligations enforced at every destruction path, not only at tombstoning | ADR-0021, `03-TENANCY.md` §9, `06-STORAGE.md` §8, `../deployment/BACKUP-AND-DR.md` §4 |
| A security-significant event cannot commit without its notification | ADR-0020, `08-NOTIFICATIONS.md` §5 |
| Delivery is never claimed without provider confirmation | ADR-0020, `08-NOTIFICATIONS.md` §7 |
| Storage protection applied by class, and the class derived not supplied | ADR-0022, `06-STORAGE.md` §2 |
| Safeguarding and health records unreachable without a designated role or exceptional access | ADR-0018, ADR-0019, `../security/PERMISSION-MATRIX.md` §13 |
| Owner read breadth stops short of result alteration, private message content and audit control | `05-AUTHORIZATION.md` §8, ADR-0016 |
| No school-specific or Nigeria-specific structure in core logic | `02-DOMAIN-MODEL.md`, `11-SUBSCRIPTIONS.md` |
| Providers reachable only through domain-owned ports | `12-INTEGRATIONS-AND-PROVIDERS.md` |

### Design principles as testable properties

Each principle in PLATFORM DESIGN PRINCIPLE must have a stated architectural expression and at least
one verification. The mapping is in `README.md` §"Design principles this architecture is held to"; the
verifications are in the individual documents.

### Every mandatory test has a design that supports it

The twelve tests in TESTING, plus the PLATFORM SECURITY TEST, must each be achievable against the
designed architecture. Where a test is listed in a document's verification section, it must name the
mechanism that makes it pass, not merely restate the requirement. The rows below the platform-security
row are not in the spec's list; they are the tests the accepted decisions PD-031 to PD-037 make
necessary. The full set, with sources, is in `../security/THREAT-MODEL.md` §9.

| Mandatory test | Mechanism |
|---|---|
| School A cannot access School B | Tenant middleware, RLS, scoped selectors |
| Parent A cannot access another parent's child | `GuardianRelationship` object authorization |
| Teacher A cannot edit unauthorized subject/class | `TeacherAssignment` scope check |
| Consultant cannot access disabled scope | Explicit per-module consultant grants, default deny |
| Unauthorized users cannot alter results | Result write permissions plus workflow state gate |
| Published result cannot be silently changed | Immutable publication, versioned amendment |
| Positions cannot be manually manipulated | No API field accepts rank; derived only |
| Exam questions cannot be retrieved before permitted time | Per-question server authorization |
| Signed private file URLs expire | Short-TTL signed URLs; buckets private-by-default; `SC-1` public serving is object-level, not bucket listing |
| Payment webhook cannot double-credit | Unique provider event id, idempotent handler |
| Query permissions work | Staff query permission set and scope |
| Tagged staff cannot read unrelated conversation history | Per-message share grants |
| Compromised tenant user is not a platform administrator | Separate principal type and permission namespace |
| General staff cannot reach safeguarding or health records | Restricted category, no standing grant in any role template |
| Exceptional access without reason, step-up or expiry cannot be created | Grant precondition checks, ADR-0018 §4, ADR-0019 §2 |
| Routine clinical work raises no alert, and is still read-audited | Class C is standing permissioned access, ADR-0019 §1 |
| A restricted subject does not appear in list, search, export or analytics | Restriction filter applied in the selector layer, ADR-0017 |
| A held subject cannot be tombstoned, purged, lifecycle-expired or pruned | Hold check in the shared destruction path, ADR-0021 §3 |
| A security-significant event has its notification rows or does not commit | One transaction for domain change, audit row and notification, ADR-0020 §1 |
| A non-confirming channel never reports `DELIVERED` | Delivery state set from provider response only, ADR-0020 §4 |
| A production credential cannot erase audit evidence or backups | Write-once retention on `SC-5` and `SC-6`, ADR-0022 §3 |

## 4. Quality criteria for the documents themselves

| Criterion | Test |
|---|---|
| Traceable | Every document states which spec sections it implements; every non-obvious claim cites one |
| Decisions recorded, not assumed | Anything the spec left open is an ADR with alternatives and rejected reasoning |
| Honest about cost | Every ADR states negative consequences. An ADR with only benefits has not been thought through |
| Conflicts escalated, not resolved unilaterally | `13-CONTRADICTIONS-AND-ASSUMPTIONS.md` |
| Internally consistent | No two documents contradict each other; cross-references resolve |
| No implementation | The phase produces design, not application code (DEVELOPMENT RULE) |
| Verifiable | Every mechanism document ends with what would prove it works |

## 5. What must be true before implementation begins

### 5.1 Phase vocabulary

The original version of this section listed six prerequisites as one flat list, which produced a false
result: because CI implementation and hosting verification cannot be satisfied by a document, the phase
could never be signed off, and "architecture approved" silently came to mean "product is
production-ready". Those are different claims and conflating them blocks work that has no dependency on
either.

Each blocker is now classified by the earliest phase it genuinely blocks. A blocker belongs to the phase
at which its absence would cause work to proceed on an unstated basis — not the phase at which its absence
becomes visible.

| Phase | What it means | What sign-off of it asserts |
|---|---|---|
| `BLOCKS_ARCHITECTURE_BASELINE` | The design cannot be reasoned about or reviewed. Contradictions with no interim position, missing deliverables, absent threat model or permission matrix | The architecture is internally consistent, traceable to the spec, and complete enough to review |
| `BLOCKS_SECURITY_PHASE` | Security properties cannot be specified or verified as designed. Undefined authorization model, unenumerated obligations, unresolved contradiction in a security control | The security model is defined well enough to write tests and CI against |
| `BLOCKS_FOUNDATION_IMPLEMENTATION` | A specific module cannot be built without guessing. Undefined enums, unanswered product decisions, unresolved representation choices | That module may be built |
| `BLOCKS_PILOT` | Real users cannot be exposed to it. Operational gates, unimplemented CI, real test coverage | The system may be used by a real school with real children's data |
| `BLOCKS_PRODUCTION` | Cannot run in production. Provisioned infrastructure, retention schedules, residency, backup and DR verification | The platform may hold production data at scale |

Architecture sign-off (§7) asserts one thing and no more: **the architecture is sufficiently defined to
proceed to the Security Phase.** It does not assert that ZayClass OS is production-ready, that CI runs,
that any test exists, or that a host has been selected. Those are later gates with their own evidence
requirements, recorded in §6 and in `../deployment/PRODUCTION-READINESS.md`.

### 5.2 The prerequisites, by phase

1. **This phase is signed off** by whoever holds product authority, in writing, in the repository.
   `BLOCKS_SECURITY_PHASE` — this is the gate itself.
2. **The three sign-off-blocking decisions are answered.** Done. C-01 record preservation vs erasure,
   C-02 safeguarding access model and C-04 owner authorization boundary are recorded as PD-031, PD-032
   and PD-033, and implemented by ADR-0017, ADR-0018 and ADR-0016
   (`13-CONTRADICTIONS-AND-ASSUMPTIONS.md` §3). Two conditions remain attached and do not block
   implementation: C-01.1 holds audit pruning disabled until a written retention schedule exists, and
   C-02.1 gates the restricted modules on safeguarding-lead confirmation of the designated roles.

   Four further decisions were recorded after review found the first three insufficient: PD-034 splits
   exceptional access into three classes, PD-035 makes retention a first-class hold rather than a field
   on the erasure request, PD-036 corrects a delivery guarantee the schema could not provide, and PD-037
   makes hosting capability a launch gate. They amend rather than reopen the originals, and the amendment
   chain is in `../decisions/README.md`.
3. **An `/AGENTS.md` exists at the repository root**, because the spec makes it the first document any
   agent reads (SOURCE OF TRUTH). Done. It carries the phase gate, the eleven AI-GENERATED CODE
   prohibitions mapped to the control that detects each, the settled design rules, and the known gaps.
4. **The testing strategy is written.** Done. `../testing/TEST_STRATEGY.md` defines the taxonomy,
   identifier scheme, per-module obligation, coverage floors and determinism rules; the four registers
   enumerate every obligation that a security, isolation, authorization or integrity property depends on.
   QUALITY requires unit, integration, authorization and tenant-isolation tests per module, and TESTING
   names thirteen tests that must exist — those are `SEC-001` to `SEC-013`.
5. **The security test suite is protected in CI.** Specified, not operational.
   `../testing/CI_GATES.md` defines the pipeline, the required checks, the protected paths, the skip
   prohibition, the no-quarantine rule and the traceability checks that answer abuse case A-26.

   **Phase: split.** `B-07A` (document, register, obligation, toolchain and self-verification controls)
   is satisfied and does not block Prompt 3 technical foundation. `B-07B` (controls that inspect an
   artifact which does not exist yet) remains open and lands in the same pull request as that artifact,
   never after, and before the first business module. Prompt 3 technical foundation is not a business
   module. A-26 is an attack on a test suite, and there is no test suite to attack until tests exist;
   `PRE-001` and `PRE-004` keep watching the `B-07B` transitions so they cannot stay silently deferred
   once their prerequisite arrives.
6. **Hosting capability is confirmed** against AS-02, AS-03, AS-04 and AS-16: PostgreSQL RLS with a
   non-bypassing application role, external key management, and object storage with signed URLs,
   versioning and write-once retention. The capability list and its fail-closed disposition are in
   `../deployment/PRODUCTION-READINESS.md` (PD-037).

   **Phase: `BLOCKS_PILOT` for the capability check, `BLOCKS_PRODUCTION` for provisioning.** Confirming
   that *some* host can do these things is architectural risk management, and it is already recorded as
   AS-02 to AS-04 and AS-16 with the consequence of each being false. Selecting and provisioning a
   specific host is an operational act. No line of application code depends on which host is chosen: RLS
   policies, storage classes and KMS access all reach the provider through domain-owned ports
   (`12-INTEGRATIONS-AND-PROVIDERS.md`, ADR-0014, ADR-0022), which is the design property that makes this
   deferrable. If the eventually chosen host cannot meet the capability list, PD-037 blocks launch rather
   than downgrading the design.

Items 2, 3 and 4 are satisfied. Item 1 is this document's §7. Items 5 and 6 are open and are **not**
Architecture Baseline or Security Phase blockers, for the reasons stated against each.

One thing must not be misread from that split: `B-07A` being satisfied is not permission to defer
`B-07B` past the code it analyses, and `B-07` remaining Open is not a ban on Prompt 3 technical
foundation. `B-07B` is the control standing between an AI-generated pull request and a silently
disabled security test (A-26, `../../AGENTS.md` §5) once the artifact exists. Its deadline is the same
pull request as that artifact, and in any case before the first business module.

## 6. Current status

**Architecture Baseline: approved** (§7). Security Phase exit criteria: `../security/SECURITY-PHASE-EXIT.md`.
Nothing below is a claim that any test runs or that any infrastructure exists.

Every blocker carries a stable ID so it can be referenced without restating it, and the phase it blocks
under §5.1.

| ID | Blocker | Nature | Phase blocked | State |
|---|---|---|---|---|
| `B-01` | C-01, C-02, C-04 | Product and legal decisions affecting data and permission model | — | **Closed.** Answered: PD-031, PD-032, PD-033 |
| `B-02` | Review findings on those decisions | Exceptional-access classes, retention holds, delivery honesty, hosting gate | — | **Closed.** Answered: PD-034 to PD-037, ADR-0019 to ADR-0022 |
| `B-03` | `/AGENTS.md` missing | Required by the spec's own reading order | — | **Closed.** Written |
| `B-04` | `docs/testing/` empty | No testing strategy; QUALITY and TESTING both depend on it | — | **Closed as specification.** `../testing/TEST_STRATEGY.md`, four registers, `../testing/CI_GATES.md`. No test exists |
| `B-05` | `docs/product/` empty | Reading-order item 3 present with no content | — | **Closed.** Approved by the founder, 2026-09-03, and retained as reading-order item 3. `../product/README.md` plus four documents |
| `B-06` | Architecture sign-off anchor | §7 requires a named person, a decision date and a baseline anchor that resolves | `BLOCKS_FOUNDATION_IMPLEMENTATION` | **Closed 2026-09-11**, re-closed by recovery. It was Closed on 2026-09-05 on the historical tag `refs/tags/zayclass-pre-code-baseline-v1` (tag object `6fc7d5cd`, commit `7ae58c58`). This repository was reconstructed from an exported working-tree snapshot that did not include the original `.git` directory, so that ref cannot resolve here and is not re-created (`RECOVERY-BASELINE.md`). The 2026-09-03 architecture decision, its date and its three conditions are unchanged. The recovering anchor `refs/tags/zayclass-recovered-baseline-v1` (tag object `aa6bbf20`, peeling to commit `d28499ed`) now resolves, §7 names it as `Baseline-Ref`, and the pending field was observed to be refused the moment the tag existed, exactly as the 2026-09-05 sequence recorded |
| `B-07` | CI pipeline split: `B-07A` satisfied, `B-07B` open | `tools/ci/` runs 45 checks and 268 hostile-change demonstrations; the first business domain supplies stages 3 to 5 and `ARC-011` to `ARC-013`, so they report verdicts, while every host-enforced control is not covered | `B-07A` does not block Prompt 3 technical foundation. `B-07B` activates in the same pull request as the artifact it inspects, and before the first business module | **Open.** `B-07A` satisfied 2026-09-03. `B-07B` remains open on the host-enforced controls alone. Do not mark this row Closed. Remaining scope in `../testing/CI_GATES.md` §2.1 |
| `B-08` | No test implementation | Every register row was an obligation with nothing behind it; a first, application-layer tranche now exists | `BLOCKS_PILOT` | **Narrowed.** The Prompt-4 applicable clauses are evidenced by protected, database-free tests under `tests/tenancy/`, `tests/authorization/` and `tests/security/`, and `ARC-014`/`ARC-015` report verdicts rather than `INERT`. The remaining register rows are still obligations with no test, so this row is **not Closed** and cannot close before the code each one tests exists. `../testing/APPLICABILITY.md` §4 fixes the boundary: no clause is evidenced by a test of a different clause |
| `B-09` | Hosting capability unverified | AS-02 to AS-04 and AS-16 determine whether ADR-0003, ADR-0014 and ADR-0022 hold | `BLOCKS_PILOT` | **Open.** `../deployment/PRODUCTION-READINESS.md` §9 verdict: failed, no infrastructure provisioned |
| `B-10` | No production host selected or provisioned | Operational prerequisite | `BLOCKS_PRODUCTION` | **Open.** Explicitly not a Security Phase blocker |
| `B-11` | C-16 platform-principal representation | ADR-0016 requires a separate principal type; `../database/ERD.md` §1 implemented a boolean discriminator, which ADR-0016 explicitly rejected | `BLOCKS_FOUNDATION_IMPLEMENTATION` — identity module | **Closed 2026-09-03, Security Phase.** Resolved in favour of ADR-0016: `../database/ERD.md` §1.1 defines a separate `PLATFORM_PRINCIPAL` entity, `USER.is_platform_principal` is deleted, and the ADR is unamended. `PRM-070` to `PRM-073`, `ARC-017`, `ARC-018` added |
| `B-12` | C-02.1 designated role definitions | Safeguarding-lead confirmation | `BLOCKS_FOUNDATION_IMPLEMENTATION` — restricted modules only | **Open.** Does not block V1 modules |
| `B-13` | C-01.1 retention schedule | Written legal/DPO sign-off | `BLOCKS_PRODUCTION` | **Open.** Audit pruning stays disabled, which is the safe state |
| `B-14` | Eleven module-scoped product decisions | C-03, C-05, C-06, C-07, C-09, C-10, C-11, C-12, C-14, C-15, and C-08/C-13 for launch | `BLOCKS_FOUNDATION_IMPLEMENTATION` per module; C-08 and C-13 are `BLOCKS_PRODUCTION` | **Open.** Each has an interim position; none blocks the Security Phase |
| `B-15` | Undefined enum values and one missing table | `ATTEMPT.state`, `IMPORT_BATCH.status`, `IMPORTED_QUESTION_DRAFT.review_state`, `SUPPORT_TICKET.status`, `SAAS_INVOICE.status`, `APPROVAL_STEP` columns, no attendance table (`../product/WORKFLOWS.md` §14) | `BLOCKS_FOUNDATION_IMPLEMENTATION` per module | **Open** for the enum values; the attendance-table half is resolved by `../database/ERD.md` §3.1. Each remaining enum blocks only its own module |

Five distinctions in that table matter more than the row count.

`B-04` is closed as a **specification**, not as coverage. Every register row is an obligation with no test
behind it. Prompt 3 added foundation tests under `tests/` that do not cover register ids. `../testing/TEST_STRATEGY.md` §1 states it: no test
in that directory exists yet, and nothing there may be described as passing. `B-08` is the row that tracks
actual coverage, and it is open.

`B-06` was **reopened and then closed on the same day, and the approval it records was never withdrawn.**
The two are separable and keeping them separate is the whole point. Product authority approved the
architecture for Security Phase entry on 2026-09-03; that decision, its date and its three conditions stand
unaltered. What was false was the anchor: §7 cited `architecture/2026-09-03-baseline` in a column headed
Commit, no ref of that name has ever existed in this repository, and the row had been recorded Closed citing
it. So the row went back to Open on the one requirement that had never been met, rather than the phase being
unwound over a clerical field, and `PRV-001` now resolves the anchor against git's own ref storage so the
next occurrence is a red build instead of a reading. Two temptations were available and both were refused:
inventing a plausible historical commit id, which would have made the record worse while making it look
better, and rewriting the approval to match the repair, which would have let a correction edit a founder
decision. The row closed only once the tag resolved and §7 named it as `Baseline-Ref` — the sequence in §7
was walked in order, `PRV-001` was observed rejecting the pending field at step 4 as designed, and the
rejection is the evidence that the bootstrap boundary is enforced rather than described. On 2026-09-11 the
row was reopened again, for a different reason: the repository was reconstructed from an exported
snapshot without its original git objects, so the historical tag cannot resolve here and the anchor
requirement is unmet in this tree until the recovered baseline tag exists (`RECOVERY-BASELINE.md`, and
the recovery subsection in §7). No re-creation of the historical tag is attempted, and no object id is
invented to stand in for it.

`B-07` is **not closed** and must not be described as closed. The row splits. `B-07A` is satisfied and
does not block Prompt 3 technical foundation. `B-07B` remains open: its in-repository prerequisite
arrived with the first business domain, so the test stages and `ARC-012` now report verdicts, but the
host-enforced controls cannot be satisfied by any file inside the repository. It must not stay silently
deferred after its prerequisite arrives. Prompt 3 technical foundation is not a business module.

What exists (`B-07A`): `tools/ci/run.sh` runs a pipeline of 45 checks, all 45 of which pass over the
documents, registers, ADR obligations, abuse-case coverage, the protected test tree, the migration-built
platform-core schema and, now that the `organization` domain package, migrations and services exist, the
first business suites, and `tools/ci/selftest/` holds 268 executable demonstrations.
Every check is driven by at least one hostile-change demonstration, including `ARC-017` and `ARC-018`,
which report verdicts over the platform-core schema the migrations build, and `ARC-012`, which reports a
verdict over the `organization` resource registry. `ARC-014` and `ARC-015`
report verdicts over the applicable clauses, so `B-08` is narrowed rather than closed.

What does not exist, and is what keeps `B-07B` and therefore the `B-07` row open:

| Missing | Why it cannot be built yet |
|---|---|
| No self-approval, protected paths, no direct push to main, required-check configuration | Repository-host settings. `B-10`. No file inside a repository can refuse a write to that repository |

Stages 3, 4 and 5 and `ARC-012` are no longer in that table: the first business domain brought a package,
migrations and a service module, so the three stages came due on their own artifacts and `ARC-012`
resolves the `organization` registry row against the `TEN-001`/`TEN-002` parameterization. Each of those
obligations left `../testing/CI_GATES.md` §2.1's deferral table in the same change that supplied its
artifact.

The distinction is worth keeping precise because three errors are costly. Calling `B-07` closed would let
a business module merge without the host-enforced controls `B-07B` still owes. Calling it an unconditional ban on
Prompt 3 technical foundation would stall work that `B-07A` already gates. Calling it wholly unimplemented
would misdescribe controls that now run on every change, and a document that tells a reader no gate
protects this repository teaches the reader — and any agent — that removing one costs nothing. `PRE-002`
fails the build on the first and third of those; this paragraph is the record against the second.

That claim needed narrowing once. `PRE-002` was reading five enumerated documents and four fixed phrasings
while four denials sat in four other documents, so it did not fail the build on the underclaim direction at
all — it only appeared to. It now scans every document except the ADRs and
`13-CONTRADICTIONS-AND-ASSUMPTIONS.md`, whose job is to preserve what was true when they were written, and
`../testing/CI_GATES.md` §9.1 records the case. `PRE-003` was added alongside it for the same class of
drift in the other direction: a blocker this table records as **Closed** must not be described elsewhere as
still blocking, which is what `B-11` was in four documents after it was resolved.

`../testing/CI_GATES.md` §2 carries the same boundary in more detail, §2.1 splits the row into `B-07A` and
`B-07B` with a prerequisite and an activation event recorded against every deferred obligation, and §9
records which demonstrations are executed, which are deferred to `B-08`, and which are deferred to a host.

`B-05` is closed as a **restatement**, not as new product authority. Those four documents summarise
`../MASTER_PRODUCT_SPEC.md`, `../PRODUCT_DECISIONS.md` and the ADRs, and record the gaps they cannot
close. None of those gaps was created by writing the documents; they were already there and are now
visible, tracked as `B-11` and `B-15`.

`B-09` and `B-10` are separated deliberately, and the separation is the substance of the reclassification.
Verifying that the capability list is satisfiable is risk management that belongs before a pilot. Choosing
and provisioning a host is an operational act that belongs before production. Neither blocks writing
Django models against a local PostgreSQL with RLS enabled, which is what the next phase requires.

The remaining open escalations in `13-CONTRADICTIONS-AND-ASSUMPTIONS.md` §4 are classified by phase in
§7 of that document. None blocks the Architecture Baseline, the Security Phase, or Prompt 3 technical
foundation. C-16, the only architectural one, was resolved during the Security Phase (`B-11` below).

## 7. Sign-off record

Approval asserts what §5.1 defines and nothing further: **the architecture is sufficiently defined to
proceed to the Security Phase.** It does not assert that ZayClass OS is production-ready, that any CI gate
runs, that any test exists, or that a host has been chosen. Those are `B-07` to `B-10`. `B-07` remains
Open; `B-07A` is satisfied and does not block Prompt 3 technical foundation.

On approval, ADR-0001 to ADR-0015 move from Proposed to Accepted. ADR-0016 to ADR-0022 were already
Accepted, because they implement recorded product decisions PD-031 to PD-037.

Two dates are recorded, and separating them is the point. The **decision date** is when product authority
approved the architecture. The **anchor date** is when the approved repository state was made immutably
citable. They are not the same event and were not the same day here, and the table below says so rather
than implying a single act.

| Role | Name | Decision date | Decision |
|---|---|---|---|
| Product authority | Founder, ZayClass OS | 2026-09-03 | **Approved for Security Phase.** `docs/product/` approved and retained as reading-order item 3. CI implementation (`B-07`) reclassified `BLOCKS_FOUNDATION_IMPLEMENTATION`; hosting capability (`B-09`) `BLOCKS_PILOT`; host provisioning (`B-10`) `BLOCKS_PRODUCTION`. Absence of a selected production host does not block the next phase |
| Security review | Deferred to Security Phase exit | — | Not a precondition of baseline approval. `../security/SECURITY-PHASE-EXIT.md` carries the security-architecture review required to begin Prompt 3. Independent penetration testing and production security review remain later gates; the implemented test suite does not exist yet (`B-08`) |
| Engineering lead | Not appointed | — | No engineering lead is assigned. Recorded rather than left blank to imply oversight that does not exist |

### Baseline anchor

The decision above is anchored to a repository state, and the anchor is a machine-checked field rather
than prose:

| Anchor | Value | Established | Verified by |
|---|---|---|---|
| Baseline-Ref: `refs/tags/zayclass-recovered-baseline-v1` | Annotated tag over the re-verified recovered snapshot (`RECOVERY-BASELINE.md`). Tag object `aa6bbf20`, peeling to commit `d28499ed`. The historical anchor `refs/tags/zayclass-pre-code-baseline-v1` — tag object `6fc7d5cd`, peeling to commit `7ae58c58` — is quoted as history only: the original ref store did not survive the export and no ref of that name resolves here | 2026-09-11, recovered snapshot | `PRV-001` |
| Baseline-Bootstrap-Authority: Founder, ZayClass OS, 2026-09-11 | Authorisation to establish the recovered anchor above under the bootstrap gate, recorded because a transitional state with no attribution is a bypass. It replaces the original 2026-09-05 authorisation, which is retained as history in `RECOVERY-BASELINE.md` | 2026-09-11 | `PRV-001` |

Five things about those rows are deliberate, and three of them are corrections.

**It replaced a reference that did not exist.** This row previously read
`architecture/2026-09-03-baseline` in a column headed Commit. No ref of that name has ever existed in
this repository — not as a tag, not as a branch, not in any qualified form — and `B-06` was recorded
**Closed** on the strength of it. The defect was found by reading, not by a check: `DOC-004` resolves
document and section citations, and a git ref is a different resolver that nothing resolved. An approval
anchored to a ref that resolves to nothing is worse than an unsigned one, because it reads as
provenance. PD-030 makes the repository the permanent record; a sign-off is the one record whose entire
value is that it names a verifiable state.

**The substance of the approval is untouched.** What was approved, by whom, on what date, and subject to
which conditions is exactly as recorded on 2026-09-03. Only the anchor changed, because only the anchor
was false. Rewriting the decision to match a repair would be the larger error.

**It is a tag, not a branch and not a commit id.** §7 of `../testing/CI_GATES.md` requires linear history
and no force push, neither of which makes a branch immutable — a branch is a pointer that is meant to
move, so anchoring an approval to one records where development reached rather than what was approved. A
commit id would be immutable and is refused for a different reason: this document is committed by the
commit it would have to name, so the id cannot be known when the text is written.

**The field has two forms, and the pending form is why the plain one above can be trusted.** An anchor
cannot resolve inside the commit that introduces it, because the tag is created after that commit exists. So
the pending form states the approved anchor before the tag exists and `B-06` may not be Closed while it
stands; the plain form states it afterwards and must resolve. `PRV-001` fails the build on a pending field
whose tag now exists, which makes promoting it the one step the build demands rather than the one step nobody
notices — and that is not a claim about what the check would do, because it is what the check did. The row
above reads `Baseline-Ref` because `PRV-001` refused to let it stay pending once the tag was created; the
recovered repository re-enters the pending form for a new anchor, as the recovery subsection below records.
Ordinary prose is never scanned for anything ref-shaped — `13-CONTRADICTIONS-AND-ASSUMPTIONS.md` must stay
free to quote the false ref that was found here.

**Pending is a bootstrap, not an exemption, and three conditions say so.** A transitional state that is
merely tolerated never ends, because nothing forces it to. `PRV-001` therefore admits a pending anchor
only while all three hold: `B-06` is recorded **Open**; no baseline anchor resolves anywhere in this
repository; and the `Baseline-Bootstrap-Authority` field above names who authorised it and when. The
middle one is the condition that cannot be talked around — it reads git's ref storage, so keeping a
pending field admissible after the tag exists means deleting the tag, which is a destructive act against
the object store rather than an edit to prose. The other two are document fields, and the authority field
is attribution rather than access control: an agent with commit access can write a name and a date. That
limit is stated rather than glossed, because a control described as preventing what it cannot prevent
earns trust it has not got. What the field buys is that a pending anchor asserted on an agent's own
initiative is distinguishable, in the diff, from one authorised by the founder. The bootstrap this
paragraph governs has ended; the conditions are retained because they are what the next baseline, at the
next phase boundary, will be admitted under.

The unavoidable sequence is therefore checkable at every step, and no step in it is invisible. It was
walked in order on 2026-09-05 and the observed column is what the pipeline actually reported, not what it
was expected to report:

| Step | State of the anchor | What `PRV-001` asserts | Observed 2026-09-05 |
|---|---|---|---|
| 1. Pending declaration | `Baseline-Ref-Pending` | Well-formed, a tag, does not yet resolve, and all three bootstrap conditions hold | PASS, pending under authorised bootstrap |
| 2. Pre-tag pipeline run | `Baseline-Ref-Pending` | Same. This is the green state a baseline commit may be made from | PASS. The pipeline was green and every demonstration passed |
| 3. Baseline commit | `Baseline-Ref-Pending` | Same. The commit contains the pending field, which is why the field exists | PASS at commit `7ae58c58`; same counts |
| 4. Annotated tag created | `Baseline-Ref-Pending` | **Fails.** The tag now resolves, so the pending field is false about the present | **FAIL, as designed.** "names refs/tags/zayclass-pre-code-baseline-v1, which now resolves to 6fc7d5cda647 … promote it to Baseline-Ref". 22 passed, 4 inert, 1 failed |
| 5. Promotion | `Baseline-Ref` | Resolves. This is a post-baseline administrative commit and is not itself the baseline | PASS, resolving to tag object `6fc7d5cd` |
| 6. `B-06` Closed | `Baseline-Ref` | Resolves, and no pending field remains | PASS. `B-06` Closed in §6 on the resolving anchor |

Step 4 is the row that matters most, and it is the reason the other five are worth reading. A bootstrap
condition that has never been observed to fire is indistinguishable from a comment. This one fired, on a
repository whose next commit was authorised, and the correct response to a red build was to promote the
field rather than to widen the check.

Promotion had a second consequence, and it is recorded rather than left to the commit history because it
is the more general finding. Nine of `PRV-001`'s own hostile-change demonstrations had taken their starting
state from this document — anchor pending, `B-06` Open — without saying so, and all nine went red the
moment that stopped being true. Each was still failing the check on a real finding; none was still
attacking the case its name claims, and the clean-run case had become an assertion that `PRV-001` tolerates
an unresolvable `Baseline-Ref`. They now state the precondition they attack. `../testing/CI_GATES.md` §9.4
is the record, and it sits beside §9.1 to §9.3 as the fourth way a green demonstration can certify a
control that is not being tested: not too narrow, but dependent on a document that was always going to
change.

Step 5 is why `PRV-001` never asserts that the tag points at `HEAD`, and it must not be changed to. The
promotion is a commit made after the tagged commit, so a check demanding `tag == HEAD` would be
unsatisfiable in exactly the commit that closes the bootstrap — and the only ways to satisfy it would be
to move the tag, which rewrites what was approved, or to leave `B-06` open forever. The baseline is one
immutable commit; the documents recording its provenance are edited by later ones, and those later
commits are administrative rather than approved states. In the original 2026-09-05 repository this
document was one of those later commits: the tag peeled to `7ae58c58`, `HEAD` was ahead of it, and that
divergence was the intended end state rather than drift. That repository no longer exists (see the
recovery subsection below), so those ids are history rather than resolvable state.

### Recovery of this repository from an exported snapshot

The repository holding this sign-off was reconstructed on 2026-09-11 from an exported working-tree
snapshot of the ZayClass OS source. The export carried the Prompt 3 to Prompt 5 implementation and a
partial start on Prompt 6, but not the original `.git` directory: no object database, no refs and no
pack files survived it. The historical anchor `refs/tags/zayclass-pre-code-baseline-v1` (tag object
`6fc7d5cd`, peeling to commit `7ae58c58`) therefore cannot resolve in this repository, and it is not
re-created and no object id is invented to stand in for it. `RECOVERY-BASELINE.md` is the full record.

What this changes is the anchor alone, not the decision. The approval of 2026-09-03, its date, its
conditions and the three condition rows below are untouched. The requirement that a baseline anchor
resolve is met by a new annotated tag, `refs/tags/zayclass-recovered-baseline-v1`, established under the
bootstrap sequence this section defines. The sequence was walked in order on 2026-09-11: the anchor row
above was `Baseline-Ref-Pending` while the tag did not yet exist, `B-06` was Open on that requirement
(§6), and the `Baseline-Bootstrap-Authority` field records who authorised it. The tag was then created
(tag object `aa6bbf20`, peeling to commit `d28499ed`), `PRV-001` was observed refusing the pending field
the moment it resolved, and this post-baseline administrative commit promoted the field to
`Baseline-Ref` and re-closed `B-06`. No cryptographic continuity with the historical baseline is
claimed, and none can be from a tree that no longer holds its objects.

### What this approval is conditional on

Approval is granted with three conditions, and each is a real constraint rather than a formality:

1. **`B-07A` is satisfied before Prompt 3 technical foundation; `B-07B` lands with the artifact it
   inspects, and before the first business module.** Prompt 3 technical foundation is not a business
   module. `B-07` remains Open. This is the control against A-26 — an agent silently disabling a
   security test — and it is worthless if added afterwards, because it will not cover what was already
   merged.
2. **`B-11` (C-16) is answered before the identity module.** Closed 2026-09-03 in favour of ADR-0016:
   `../database/ERD.md` §1.1 defines a separate `PLATFORM_PRINCIPAL` entity. Identity is the first
   module in the V1 sequence (`../roadmap/V1-V2-FUTURE.md` §6).
3. **No claim of test coverage.** `../testing/` is a specification. No register row may be described as
   satisfied, passing or implemented until a test exists and runs. This applies to progress reports as
   much as to documents.

### Why REVIEW SEVERITY is satisfied rather than waived

REVIEW SEVERITY forbids approving progression while an unresolved BLOCKER or CRITICAL problem affects
security, tenant isolation, financial integrity, result integrity, exam confidentiality or data loss. That
requirement is met, and it is met by argument rather than by assertion:

- No design-level BLOCKER or CRITICAL remains open. At sign-off `B-11` was the only architectural
  contradiction, it concerned representation rather than the security property itself, the property is
  asserted behaviourally by `PRM-047`, `PRM-066` to `PRM-069`, `TEN-028` and `SEC-013`, and the interim
  position followed the Accepted ADR rather than the Proposed ERD. It has since been closed outright,
  during the Security Phase, in favour of ADR-0016 (§6, `B-11`), so the argument below no longer rests on
  an interim position.
- `B-07` is a CRITICAL control that remains Open. `B-07A` is operational for the documents and
  registers that exist. `B-07B` is specified and not operational, and is not being waived: it is
  assigned a same-PR deadline earlier than the code it protects. What would violate REVIEW SEVERITY is
  merging application or test artifacts without the checks that inspect them.
- `B-08`, `B-09` and `B-10` cannot be closed at this phase by anyone. No test can pass before code exists;
  no host can be verified before one is selected. Holding the architecture unsigned for them would not
  make the system safer, it would only make the phase gate meaningless — which is the failure mode
  `../../AGENTS.md` §5 warns about in the opposite direction.

The distinction throughout: this approval permits **specification and security work** to proceed. It does
not permit business-module implementation, which still requires `B-07B` in the same pull request as the
artifacts it inspects, and the module's own prerequisites answered. Prompt 3 technical foundation is not
a business module and is not blocked by satisfied `B-07A`. No application code exists in this repository,
and none is authorised by this signature.
