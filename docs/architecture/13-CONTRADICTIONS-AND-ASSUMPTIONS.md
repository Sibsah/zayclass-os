# 13 — Contradictions, Assumptions and Required Decisions

Status: Proposed. Decided items in §3; remaining open items in §4 (C-16 resolved there)
Traces to: MASTER_PRODUCT_SPEC.md — SOURCE OF TRUTH, DEVELOPMENT RULE, PLATFORM DESIGN PRINCIPLE, REVIEW SEVERITY

## 1. Purpose

The spec is the authority: "Treat MASTER_PRODUCT_SPEC.md as the authoritative product requirements
unless a later explicitly approved ADR/product amendment supersedes part of it" (SOURCE OF TRUTH).

Three things follow, and this document exists to hold all three in one place:

1. Where the spec conflicts with itself, an engineer must not silently pick a side.
2. Where a decision is commercial, legal or product rather than technical, an engineer must not make
   it. Recording it here is how it gets escalated rather than guessed.
3. Where the architecture rests on an assumption about the environment or the market, the assumption
   must be written down with its failure consequence, because an unexamined assumption is the most
   expensive kind.

Nothing here is an excuse for delay. Each item states what the architecture does in the meantime, so
work continues on a stated interim position rather than stalling.

Decided items move to §3 and stay in this document. They are not deleted, because the reasoning behind
a decision is what someone needs a year later when they ask why the platform behaves this way.

## 2. Contradictions found inside the spec

| # | Tension | Resolution |
|---|---|---|
| X-01 | "Historical information must never be destroyed by changing present settings" (ACADEMIC DATA MODEL) vs "Appropriate retention" (BACKUPS) and audit pruning | Resolved by PD-031: academic and financial *records* are never destroyed; erasure is satisfied by restriction and tombstoning (ADR-0017). Audit pruning stays disabled pending C-01.1; backup durations remain C-08 |
| X-02 | Owner gets "executive school visibility" (SCHOOL OWNER, PD-011) vs staff-to-staff private conversations being confidential, flagged twice as a "VERY IMPORTANT SPECIAL REQUIREMENT" | Resolved by PD-033, reading "subject to system/security rules" (OWNER) as binding. Visibility is broad **read of aggregates and records**, never private message content or restricted records |
| X-03 | Suspension for non-payment must gate access (SUBSCRIPTIONS) vs a published result being a child's record the school already issued | Architecture forbids data loss on suspension in all cases. Whether *read* of already-published results survives suspension is C-06 |
| X-04 | "Do not build invasive proctoring by default" (EXAM/CBT SECURITY) vs exam integrity expectations | Resolved, no escalation. Confidentiality comes from not giving the client the data (ADR-0011), not from surveillance. Any proctoring is opt-in and a later decision |
| X-05 | Rich DOCX and PDF question import (PART 4) vs "Never claim arbitrary PDF/DOCX extraction is 100% accurate" (ARBITRARY DOCUMENT IMPORT) | Resolved, no escalation. Import produces reviewable drafts with recorded confidence; approval is always human (ADR-0015) |
| X-06 | "QServers can be used only if chosen service provides required infrastructure/control" (HOSTING) vs required capabilities: managed PostgreSQL with RLS, KMS, object storage with signed URLs and object lock | Resolved as a conditional: the hosting choice is constrained by capability, not preference. See AS-02 to AS-04 and C-13 |
| X-07 | "Appropriate realtime/WebSocket technology where justified" vs "Require evidence before increasing architectural complexity" (ENGINEERING APPROACH) | Resolved by ADR-0012: no realtime transport in V1, architecture kept realtime-ready |
| X-08 | Twenty named role titles (IDENTITY AND ROLES) vs "Do not derive authorization merely from job-title strings" and "the school defines its structure" | Resolved by ADR-0013: the named roles ship as editable templates; authority comes from permissions |

## 3. Decisions taken

Three items are decided. They are retained here rather than deleted, because the reasoning that made
them decisions matters when someone later asks why the platform behaves this way.

| # | Decision | Outcome | Recorded as | Implemented by |
|---|---|---|---|---|
| C-01 | Record preservation vs erasure | Retain, with statutory/safeguarding override. Erasure satisfied by restriction and tombstoning, not hard delete | PD-031 | ADR-0017 |
| C-02 | Safeguarding and health access | Isolated restricted category, no default access for general staff, break-glass with alerting and audit | PD-032 | ADR-0018 |
| C-04 | Owner authorization boundary | Broad read within own school; no result alteration, no private message content, no restricted records, no audit weakening. No cross-tenant owner access in V1 | PD-033 | ADR-0016, `05-AUTHORIZATION.md` §8 |

Two conditions attach to these approvals and remain open. They do not block implementation, and they
do gate specific behaviour.

### C-01.1 — Retention schedule requires written legal/DPO sign-off

Condition on PD-031. Until a retention schedule exists in writing from legal or DPO authority, **audit
pruning stays disabled**. The maintenance job archives and does not delete
(`10-AUDIT.md` §8, ADR-0017 §6).

Owner: DPO and legal. Blocks: enabling any audit or log deletion. Does not block: implementation, since
archive-only is the default and pruning is a configuration change gated on the signed schedule.

This condition subsumes the audit half of C-08. C-08 remains open for backup retention durations, which
are a commercial as well as a legal question.

### C-02.1 — Designated role definitions require safeguarding-lead confirmation

Condition on PD-032. The architecture provides separate designated roles for safeguarding and health,
plus the three exceptional-access classes of ADR-0019. The exact definitions need confirmation from the
safeguarding lead:

- Whether the designated safeguarding lead is one named person or a small named group.
- Whether the health lead is the nurse role or separate from it.
- Who receives Class A and Class B notifications when the designated lead is the person invoking access.
- Which additional recipients a school may configure for Class B, within the platform-enforced minimum.

Resolved since this condition was written: whether health access should be lower-friction than
safeguarding. ADR-0019 answers yes and separates the two, because treating routine clinical work as
break-glass produces the alert fatigue that defeats the control. Class C is the health lead's ordinary
work and raises no alert at all.

Owner: safeguarding lead, with product. Blocks: the health and safeguarding modules, which are V2.
Does not block: the permission reservations, which are already in
`../security/PERMISSION-MATRIX.md` §13, or V1 work.

Interim position: identical treatment for both categories, single designated role each, alerts to the
designated lead and audit administrators.

## 4. Decisions still required

Twelve items require a product, business or legal decision. Each states the interim position the
architecture takes so that implementation is not blocked, and what changes if the decision differs. C-16 and
C-17 are retained in the table and below as **resolved**, because a closed contradiction that vanishes from
the record teaches nothing about how it arose.

| # | Decision | Owner | Blocks |
|---|---|---|---|
| C-03 | Consultant identity across multiple schools | Product | Identity implementation |
| C-05 | Billable "active student" definition | Business | Subscription implementation |
| C-06 | Suspension vs published-result read and self-export | Business + Legal | Subscription implementation |
| C-07 | SMS and notification cost model | Business | Notification implementation |
| C-08 | Backup retention durations | Legal + Business | Nothing immediately; needed before launch |
| C-09 | Third-party AI/OCR data processing | Business + Legal | Nothing in V1; gates any OCR feature |
| C-10 | Offline CBT delivery | Product | Nothing in V1; would be a major V2 redesign |
| C-11 | Currency scope at launch | Business | Finance implementation |
| C-12 | Digital consent evidentiary requirements | Legal | Consent module, not V1 |
| C-13 | Hosting region and data residency | Business + Legal | Production provisioning |
| C-14 | Authority to promote students automatically | Product | Promotion feature |
| C-15 | Result amendment approval authority | Product | Result workflow implementation |
| C-16 | Platform-principal representation: separate entity or discriminator column | Architecture | **RESOLVED 2026-09-03** in favour of ADR-0016; ERD corrected, ADR unamended (§4) |
| C-17 | Pre-membership first-owner authentication surface (ADR-0023 §1 event 2) | Architecture | **RESOLVED 2026-09-15** by ADR-0025; a dedicated `OwnerInvitationBootstrap` context, not a relaxed tenant or platform plane (§4) |

### C-03 — Consultant identity across multiple schools

A consultant commonly serves several schools. ADR-0004 establishes that group membership never
inherits school access, and consultant scope is per school, explicit and revocable (CONSULTANTS).

Interim position: one identity may hold separate, independently scoped grants per school, with an
explicit school switch and no cross-school aggregate view. Sessions are bound to one tenant at a
time (`03-TENANCY.md`).

Decision needed on: whether a single login across schools is acceptable to customers at all. Some
schools will object to their consultant using the same credential elsewhere; the alternative is
separate accounts per school, which is safer and worse to use.

### C-05 — Billable "active student" definition

Per-student pricing needs a count that survives a billing dispute
(`11-SUBSCRIPTIONS.md` §4).

Interim position: an enrollment with active status in the school's current session, snapshotted
daily, immutably, with invoices referencing the snapshots they derive from.

Decision needed on: whether a student who withdraws mid-term is billable for that period, and
whether the billed figure is the period maximum, the period average, or the count at period end.
These produce materially different revenue and materially different customer reactions.

### C-06 — Suspension vs published-result read and self-export

Per X-03 and `11-SUBSCRIPTIONS.md` §7. Suspension may never delete or alter tenant data, delete
backups, remove audit history, or silently disable security controls. That much is settled.

Interim position, recommended for adoption: a suspended school retains read access to
already-published academic results and the ability to export its own data. Withholding a child's
report card over the school's unpaid platform invoice is a reputational and possibly legal risk that
a payment-status flag should not be able to create.

The architecture supports either policy. The recommendation is stated explicitly so the safer default
is a decision rather than an accident of whoever writes the gating code.

### C-07 — SMS and notification cost model

SMS costs real money per message and is the obvious vector for both accidental and malicious spend
(abuse case A-28).

Interim position: per-school rate limits and cost caps, with SMS reserved for genuinely urgent
categories and in-app notifications as the default channel.

Decision needed on: whether SMS is included in plans, metered as usage, or prepaid from a school
wallet; and what happens when a school hits its cap mid-term — degrade to in-app silently, or block
and notify. Silent degradation of an urgent notification is a safety question, not just a billing
one.

### C-08 — Backup retention durations

Retention classes are defined in `10-AUDIT.md` §8 and backup tiers in
`../deployment/BACKUP-AND-DR.md` §4. The durations are not.

The audit half of this item is now covered by C-01.1, which holds pruning disabled until a written
schedule exists. What remains here is backup tier durations, which are commercial as well as legal:
longer immutable retention costs money, and the monthly locked tier is the ransomware defence.

Interim position: retain each tier for the longest period the storage budget supports, with the
monthly locked tier prioritized over the intermediate tiers if a trade is required.

Decision needed on: exact durations per tier, informed by Nigerian statutory expectations for school
and financial records, and by the storage budget. Engineering cannot set these, and picking a plausible
number would create a false impression of compliance.

### C-09 — Third-party AI/OCR data processing

The spec forbids sending confidential question content to third-party AI or OCR services "without an
explicitly approved data-processing/privacy policy" (PART 4 SECURITY).

Interim position: no such call exists in the code path at all — not behind a disabled flag, because a
flag is one misconfiguration away from posting an unpublished exam paper to a third party
(ADR-0015).

Decision needed on: whether to seek that approval, and for which provider. Until then, scanned and
handwritten import accuracy is limited to what can be done in an isolated worker with no network,
and the product must say so plainly rather than implying otherwise.

### C-10 — Offline CBT delivery

ADR-0011 requires per-question server authorization, which makes offline exam delivery impossible by
construction. In a market with unreliable connectivity, some schools will ask for it.

Interim position: online-only CBT. The spec's requirement is absolute and an offline client
necessarily holds questions locally.

Decision needed if offline is ever required: it must be a separate, explicitly approved product
decision with its own threat model and its own ADR, not an optimization bolted onto delivery. The
honest framing is that offline delivery trades exam confidentiality for availability, and someone
with authority has to make that trade knowingly.

### C-11 — Currency scope at launch

Money is stored as integer minor units with an explicit currency (ADR-0005), and the spec wants
currency adaptability "eventually" (INTERNATIONALIZATION).

Interim position: single currency per school for fees, and a platform billing currency that may
differ. No cross-currency arithmetic anywhere.

Decision needed on: which currencies at launch, whether a school may invoice in more than one, and
who bears FX risk when the SaaS billing currency differs from the school's fee currency. Multi-currency
introduced later is a data migration; deciding now is cheap.

### C-12 — Digital consent evidentiary requirements

The spec requires digital parent consent for excursions, media use and health-related activities
(CONSENT). Whether a click constitutes valid consent for a medical activity concerning a minor is a
legal question.

Interim position: consent records capture the guardian identity, the exact text version consented to,
timestamp, and the authenticated session, and are immutable. The consent module is not V1.

Decision needed on: required identity assurance, whether some categories need a wet signature or a
separate channel, and retention.

### C-13 — Hosting region and data residency

Deployment topology is defined (`../deployment/DEPLOYMENT-ARCHITECTURE.md`) but the region is not.
Region choice affects latency for Nigerian users, cost, available managed services, and any residency
obligation.

Interim position: a single region with off-site backups in a separate region, chosen for capability
per AS-02 to AS-04 rather than price.

Decision needed on: region, and whether any customer or regulator requires in-country residency.
Residency requirements discovered after launch are an expensive migration.

### C-14 — Authority to promote students automatically

"Promotion requirements" are configurable (GRADING), which leaves open whether the
platform decides promotion or recommends it.

Interim position: the engine computes and recommends; a human with authority confirms. Promotion is
recorded as a decision with an actor, like publication.

Decision needed on: whether schools may enable fully automatic promotion. Automatic promotion of a
child based on a misconfigured threshold is the kind of error that surfaces a year later.

### C-15 — Result amendment approval authority

Amendment after publication is a versioned, reason-bound workflow (ADR-0009). The spec does not say
who may approve one.

Interim position: amendment requires a permission distinct from publication, MFA-held and step-up
protected, not granted to any shipped template below principal level, and always audited with reason.

Decision needed on: whether amendment requires a second approver, and whether a school may configure
that. Two-person control on amendments is the stronger design and adds friction to a process schools
will sometimes need to run quickly.

### C-16 — Platform-principal representation

**RESOLVED 2026-09-03, Security Phase.** Resolved in favour of ADR-0016 as written; the ERD was corrected.
No Accepted ADR was amended, so no founder ratification was required. Recorded here in full because the
reasoning matters more than the outcome.

Found while correcting an identity-plane ambiguity in `02-DOMAIN-MODEL.md` §4. Two accepted documents
described the same thing incompatibly, and both were specific enough that neither could be read as loose
prose.

- ADR-0016 §1 requires a **separate principal type**: "A `PlatformUser` is not a tenant `User`." Its
  Alternatives table rejects "same user model with a plane discriminator" because "one bug in the
  discriminator check collapses the boundary. Separate types make the boundary a type error rather than a
  logic error."
- `04-AUTHENTICATION.md` §2 agrees and is explicit: "not a boolean on a tenant user".
- `../database/ERD.md` §1 implemented it as `USER.is_platform_principal`, a boolean on the tenant user
  row. That was precisely the discriminator ADR-0016 rejected, and the ERD's own prose then called the
  column "a distinct principal type", which it was not.

This was not a naming quibble. The whole PLATFORM SECURITY TEST guarantee — "a compromised ordinary tenant
user must not automatically become a platform administrator" — is described in three places as
*structural*. A boolean makes it conditional on every read of that boolean being correct, in perpetuity,
including in code written by someone who has not read ADR-0016. `TEN-028`, `PRM-047` and `SEC-013` all
assert the guarantee; under a discriminator they would assert it about a code path rather than about a
type.

**Resolution.** `../database/ERD.md` §1.1 now defines `PLATFORM_PRINCIPAL` as a separate entity with its
own primary key, its own credential, MFA, session, role and permission tables, and no foreign key in
either direction to `USER`. `USER.is_platform_principal` is deleted. Two consequential corrections came
with it: `ROLE.school_id` null no longer means "platform template" — it means a system-supplied *tenant*
template, because the previous wording put platform authority one nullable column away from a tenant role
— and `AUDIT_EVENT.actor_user_id` is documented as interpreted by `actor_kind` rather than as a foreign key
to `USER`, since a reader assuming the latter would reintroduce the collapse through the audit log.

**Why the ERD was the document to change, not the ADR.** The authority order settles it
(`../../AGENTS.md` §10): ADR-0016 is tier 3 and implements PD-033, which is tier 2; the ERD is tier 4. Two
independent architecture documents already stated the separate-type reading. And the substantive argument
runs the same way — the discriminator's cost is that the guarantee degrades from a type error to a logic
error, which is exactly the failure mode `../../AGENTS.md` §5 exists to prevent. Choosing the cheaper option
would have reopened a decision that was closed deliberately, in the one place where the collapse is
unrecoverable.

**What it cost.** Two identity systems, two authentication flows, two permission registries, and one human
who is both an operator and a parent holding two accounts. ADR-0016 Consequences accepted all of that
already; resolving C-16 this way changed no cost that had not been agreed.

**Verification added.** `PRM-070` to `PRM-073` assert the four schema-level properties behaviourally, and
`ARC-017` and `ARC-018` assert them statically against the migration graph, so a later migration that adds
a platform-status column to `USER` or a `platform.*` codename to `PERMISSION` fails the build rather than
being caught in review. `PRM-068`'s database-constraint clause now has a concrete target.

Owner: Architecture. Closed without founder escalation because the ADR stands unamended.

### C-17 — Pre-membership first-owner authentication surface

**RESOLVED 2026-09-15, Security Phase.** Resolved by explicit founder sign-off on
`../decisions/ADR-0025-owner-invitation-bootstrap-context.md`, which clarifies ADR-0023 §1 event 2 and
amends no Accepted ADR. Recorded here because a gap that is closed silently is a gap the next reader
re-opens.

Found during a read-only design pass over the first-owner flow. ADR-0023 §1 states that the intended
owner authenticates and satisfies the invitation "on the tenant authentication surface", and event 3
establishes authority through the ordinary tenant path. No such surface was reachable: ordinary tenant
login requires a `school_id` and an active `SCHOOL_MEMBERSHIP`
(`platform_core/identity/authentication.py`), tenant resolution refuses a school outside the caller's
memberships (`platform_core/tenancy/resolution.py`), and the tenant principal builder refuses a session
with no membership (`platform_core/authorization/security_context.py`). The platform plane is a separate
principal type (ADR-0016) and is never a tenant recipient's route. So event 2 had no authenticated state
to advance from.

This was not a documentation inconsistency between two documents, which is why it is recorded as a gap
rather than a contradiction. It was a specification whose next step was undefined, and the two shortest
implementations were both forbidden: place a membership or an empty-permission `TenantPrincipal` for an
unverified human into the authorization model, or treat possession of the invitation secret as proof of
identity. Either collapses assertions ADR-0023 keeps separate.

**Resolution.** ADR-0025 defines a dedicated `OwnerInvitationBootstrap` context — a short-lived,
purpose-limited, invitation-bound and recipient-bound server-side record with its own cookie — that runs
event 2 and is consumed by one atomic acceptance transaction. It is not a principal on either plane, the
policy layer never resolves it, and both the tenant API and the platform API reject it. It also records
that email verification is a separate single-use challenge rather than the invitation token, that
account creation confers no authority, that the first owner must satisfy MFA and fresh step-up before
authority is usable, that security email is a narrow port with honest delivery states, that bootstrap rate
limiting is a production-safety obligation, and that the durable audit sink remains PENDING. The
`../database/ERD.md` §1.2 model and `../architecture/04-AUTHENTICATION.md` §2, §5 and §10 were updated to
match.

**Why it required founder escalation rather than an engineering choice.** Unlike C-16, the resolution is
not a correction of one document to agree with an Accepted ADR; it adds a new context type and a new
email port in front of the accepted authorization model. That is a material design decision with security
and scope consequences, so the decision was taken explicitly and recorded as ADR-0025 rather than
assumed.

**What it cost.** A second session-like context, a separate cookie, a separate challenge token, an email
port and their tests must all be built in Prompt 8 before the first owner flow works. The bootstrap can
never be treated as a principal, so every authorization claim about it is a negative test.

**Verification added.** `SEC-066` and `SEC-067` assert the bootstrap context's isolation and the separate
email challenge, and `PRM-081` asserts that owner authority appears only when the whole acceptance
transaction commits. `SEC-065`, `SEC-064`, `PRM-075`, `PRM-076`, `PRM-077` and `TEN-038` continue to carry
the invitation and authority obligations ADR-0023 states. The three new rows are mapped to the absent
`identity.owner_bootstrap` capability in `../testing/APPLICABILITY.md` §6, so they are SPECIFIED until the
bootstrap service exists, and must not be described as passing.

Owner: Architecture, decided by founder sign-off on 2026-09-15.

## 5. Assumptions

Each is stated with what breaks if it is false, because the point of listing an assumption is to make
its failure recognizable early.

| # | Assumption | If false |
|---|---|---|
| AS-01 | The first market is Nigerian, but no Nigerian structure is hard-coded anywhere | If Nigerian assumptions have leaked into core logic, international expansion becomes a rewrite. Guarded by the configurability tests |
| AS-02 | The chosen PostgreSQL host permits the role and policy configuration RLS requires, including a non-bypassing application role | ADR-0003's database-layer defense degrades to application-only scoping, which the spec's defense-in-depth requirement does not accept. Would force a hosting change |
| AS-03 | A KMS is available for envelope encryption of the exam vault | ADR-0014's exam vault design weakens to server-side encryption only, and "Consider envelope encryption/KMS for high-value question banks" goes unmet |
| AS-04 | Object storage supports signed URLs, versioning and object lock | ADR-0014 and the immutable backup tier both fail. This is the capability that most likely disqualifies a cheap host |
| AS-05 | Target devices render MathML natively or via a bundled polyfill | ADR-0010's canonical form still holds, but the rendering layer needs a fallback path; equations must never silently render as raw markup to a student mid-exam |
| AS-06 | SMS sender-ID registration and deliverability are achievable in-market | Urgent notifications lose their most reliable channel in a low-smartphone-penetration context; in-app-only changes the notification design |
| AS-07 | Peak load is concentrated in exam windows and result publication | Capacity planning is aimed at the wrong event. Measured, not assumed (`../deployment/DEPLOYMENT-ARCHITECTURE.md` §9) |
| AS-08 | Connectivity at schools is adequate for online-only CBT during exam sittings | The riskiest assumption in the architecture. If false, C-10 becomes urgent and the answer is not a quick fix |
| AS-09 | Teachers will accept mandatory review of imported questions | Import adoption suffers, and the pressure will be to auto-approve, which the spec forbids. Mitigation is making review fast, not optional |
| AS-10 | Schools accept that published results are amendable only through a visible, audited workflow | Expect pushback from schools used to quiet corrections. The requirement is explicit in the spec and not negotiable at the engineering level |
| AS-11 | Payment provider webhook signature schemes are verifiable and stable | Webhook trust degrades to independent server-side verification only, which is already required as the authoritative check (FINANCE) |
| AS-12 | A single region with off-site backup meets availability expectations | Multi-region active deployment is a significant change to the data tier. Tied to C-13 |
| AS-13 | Restriction under PD-031 satisfies erasure obligations in the target market | If a regulator requires actual destruction, ADR-0017 needs a targeted redaction path with audit-chain re-anchoring. Designed for, not built |
| AS-14 | Exceptional access under Classes A and B will be rare once designated roles are configured correctly | Frequent Class A or B use means the role design is wrong, not that the alerts are wrong. Volumes are reported per class so routine Class C work cannot mask the signal (ADR-0019) |
| AS-15 | Schools will release retention holds when the obligation ends | Holds accumulate and subjects stay unerasable. Long-lived holds are surfaced for review rather than auto-expired, because a date typed once should not become a destruction trigger (ADR-0021) |
| AS-16 | The chosen host provides private-by-default object storage, external key management and write-once retention | If it does not, ADR-0014 and ADR-0022 do not hold and launch is blocked rather than downgraded (PD-037, `../deployment/PRODUCTION-READINESS.md`) |
| AS-17 | `PERMISSION-MATRIX.md` §14 and the runtime platform registry agree on what a Platform Owner holds | They do not today, and §15 makes the registry the source of truth, so the seed and the Platform Owner role carry the accepted runtime codenames only. The matrix lists further, unimplemented codenames (`platform.suspend_tenant`, `platform.manage_plans`, `platform.manage_platform_users`, and others) and a `platform.view_tenant_list` name whose runtime equivalent is `platform.view_tenant_directory`. If the matrix were treated as the register, the owner role would either hold dead permissions or omit accepted ones; the gap is closed by registering each codename with the module that enforces it (ADR-0026 §6) |

## 6. What is not open

Recorded to prevent relitigation during implementation. These are settled by the spec or by an accepted
decision, and an engineer encountering friction with them must escalate rather than work around them:

- Exam questions are never sent to a client before their window (PD-020).
- Positions are never manually writable where system ranking is enabled (RESULT INTEGRITY).
- Published results are never silently overwritten (RESULT SECURITY).
- No public file URLs for exam content (EXAM/CBT SECURITY).
- Platform staff have no automatic access to customer data (PLATFORM/PROGRAMMER DASHBOARD).
- A tenant user cannot become a platform administrator (PLATFORM SECURITY TEST).
- Financial records are voided or reversed, never deleted (EXPENSES).
- Tenant isolation is enforced at both application and database layer (ADR-0003).
- Security tests may not be weakened or removed to make a build pass (AI-GENERATED CODE).
- No personal data is hard-deleted; restriction and tombstoning are the erasure response (PD-031).
- No role template grants standing access to safeguarding or health content (PD-032).
- No owner receives cross-tenant access in V1 (PD-033).

## 7. Blocking status

Per REVIEW SEVERITY: "Do NOT approve progression while unresolved BLOCKER/CRITICAL problems affect
security, tenant isolation, financial integrity, result integrity, exam confidentiality or data
loss."

Phase vocabulary is `14-ACCEPTANCE-CRITERIA.md` §5.1. An item blocks the earliest phase at which its
absence would cause work to be built on an unstated basis — not the phase at which it becomes visible.

| Class | Items | Phase blocked | Effect |
|---|---|---|---|
| Blocks Architecture Baseline | None outstanding | — | C-01, C-02 and C-04 are decided (§3) |
| Conditions on accepted decisions | C-01.1, C-02.1 | C-01.1: BLOCKS_PRODUCTION. C-02.1: BLOCKS_FOUNDATION_IMPLEMENTATION of the restricted modules only | C-01.1 holds audit pruning disabled, which is the safe state and needs no decision to remain safe; C-02.1 gates the V2 restricted modules |
| Blocks the affected module only | C-03, C-05, C-06, C-07, C-11, C-14, C-15 | BLOCKS_FOUNDATION_IMPLEMENTATION of the named module | Other domains proceed. C-16 was the earliest of these and is now resolved (§4), so identity — the first module built (`../roadmap/V1-V2-FUTURE.md` §6) — is no longer blocked on a contradiction |
| Required before production launch | C-08, C-13 | BLOCKS_PRODUCTION | Backup retention and residency must be real before real data arrives |
| Not blocking V1 | C-09, C-10, C-12 | BLOCKS_PILOT or later, per feature | Gate future features; recorded so they are not assumed away |

None of the twelve remaining items blocks the Architecture Baseline or the Security Phase, and all twelve
are product, business or legal decisions that no engineer may take. C-16 was the earlier exception — an
architectural contradiction that was engineering work rather than a founder decision — and it is resolved
(§4). That it could be closed by correcting the subordinate document, without amending an Accepted ADR,
is why it did not require escalation. C-17, the pre-membership first-owner surface, was an architectural
gap rather than a contradiction, and it added a new context type in front of the authorization model; it
was closed by explicit founder sign-off on ADR-0025 (§4) rather than by a unilateral engineering choice,
and it too amends no Accepted ADR.

The three decisions that blocked sign-off are now answered, and each was answered in the direction that
preserves evidence and restricts access — retention over deletion, no default access to restricted
records, and no cross-tenant reach. Those are the conservative directions, and they are the ones that
are cheap to relax later and expensive to tighten after data exists.

