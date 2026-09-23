# Workflows

Status: Proposed
Authority: subordinate to `../MASTER_PRODUCT_SPEC.md`; state machines are settled by
`../architecture/02-DOMAIN-MODEL.md`, enum values by `../database/ERD.md`, and integrity rules by the ADRs
cited per workflow
Traces to: MASTER_PRODUCT_SPEC.md — SCHOOL ONBOARDING, RESULT WORKFLOW, RESULT SECURITY, RESULT
INTEGRITY, FINANCE, FINANCIAL SECURITY, EXPENSES, PROCUREMENT/APPROVAL, ATTENDANCE, PROMOTION,
EXAM/CBT SECURITY, MESSAGING, QUESTION IMPORT WORKFLOW, SUBSCRIPTIONS, PLATFORM SUPPORT

## 0. Scope of this document

The workflows a school actually experiences, end to end, with the state names the system uses. Every
state name and step below is taken from a source document and cited. Where a workflow is not yet defined,
this document says so rather than inventing one — an invented workflow read as approved is worse than an
acknowledged gap.

Two rules apply to every workflow here:

- **Authorization is checked in the service at every transition**, all seven layers, never in a view
  (ADR-0013, `../architecture/05-AUTHORIZATION.md` §2). A workflow diagram is not an authorization model.
- **The stages themselves are configuration where the spec says so.** Which result stages exist and who
  may act at each is school configuration (`../architecture/02-DOMAIN-MODEL.md` §7), stored in
  `RESULT_WORKFLOW_STATE` per school (`../database/ERD.md` §5).

## 1. School onboarding

SCHOOL ONBOARDING collects 31 items. They are the school describing itself, and the reason the platform
hard-codes none of them (CORE PRODUCT PRINCIPLE):

School identity, logo, motto, brand colours, addresses, contact information, academic session, terms,
departments, custom class names, class ordering, arms/streams, subjects, assessment structures, grading
systems, assessment keys/rubrics, fee structures, expense categories, staff, students, parents, teacher
assignments, management structure, permissions, consultant scope, payment configuration, communication
settings, notification settings, signatures/authorized officials, report settings, integrations.

Bulk import sub-flow, same section: downloadable template, validation, preview, error report, safe
transactional import, duplicate handling. The ordering rule is explicit —
"Validation and preview happen before any write, and the write is one transaction"
(`../architecture/07-BACKGROUND-JOBS.md` §8).

Onboarding sits inside the tenant lifecycle (`../architecture/03-TENANCY.md` §9): Provisioned →
Onboarding → Active → Past due / grace → Suspended → Cancelled → Purge. Partial onboarding state is
resumable, which matters because 31 items are not collected in one sitting. Completion is gated by
`organization.complete_onboarding` `[M][U]`.

## 2. Result lifecycle

The workflow the product is most often judged on, and the one with the strictest integrity rules.

```mermaid
graph TD
    D["Draft"] --> TS["TeacherSubmitted"]
    TS --> D
    TS --> HR["HODReview"]
    HR --> TS
    HR --> AR["AcademicReview"]
    AR --> HR
    AR --> AP["Approved"]
    AP --> AR
    AP --> PB["Published"]
    PB --> AMR["AmendmentRequested"]
    AMR --> AMA["AmendmentApproved"]
    AMA --> PB
```

States from `../architecture/02-DOMAIN-MODEL.md` §7. Two other vocabularies exist for the same lifecycle
and should be read as the same thing: RESULT WORKFLOW says Draft → Teacher submitted → HOD review →
Academic review → Principal/authorized approval → Published, and RESULT SECURITY compresses it to Draft →
Submitted → Reviewed → Approved → Published.

| Transition | Permission | Default holders |
|---|---|---|
| Draft → TeacherSubmitted | `results.submit_results`, scope `subject_offering` | HOD, TCH in scope |
| TeacherSubmitted → Draft | `results.return_results_for_correction` `[R]` | PRI, VP, HOD in scope |
| TeacherSubmitted → HODReview | `results.review_results` | PRI, VP, HOD in scope |
| HODReview → TeacherSubmitted | `results.return_results_for_correction` `[R]` | PRI, VP, HOD in scope |
| HODReview → AcademicReview | `results.review_results` | PRI, VP, HOD in scope |
| AcademicReview → HODReview | `results.return_results_for_correction` `[R]` | PRI, VP, HOD in scope |
| AcademicReview → Approved | `results.approve_results` `[M][U]` | PRI |
| Approved → AcademicReview | `results.revoke_approval` `[M][U][R]` | PRI |
| Approved → Published | `results.publish_results` `[M][U]` | PRI |
| Published → AmendmentRequested | `results.amend_published_result` `[M][U][R]` | PRI |
| AmendmentRequested → AmendmentApproved | Same permission; approver authority undecided, C-15 | PRI |
| AmendmentApproved → Published | `results.amend_published_result` `[M][U][R]` | PRI |
| Unpublish | `results.unpublish_results` `[M][U][R]` | PRI |

Teacher edit rights end at submission until the work is returned (RESULT WORKFLOW).
`results.submit_results` and `results.approve_results` are never in the same template
(`../security/PERMISSION-MATRIX.md` §6) — the person who enters a mark does not approve it.

### What publication does

ADR-0009. Publishing writes an append-only `ResultPublication`; it never updates one in place. Each
publication is a self-describing snapshot: session, term, class and arm scope, version number,
published-by, published-at, the exact `AssessmentScheme` version, the exact `GradeScale` version, and a
serialized snapshot of the configuration inputs (`../database/ERD.md` §5).

The point of the snapshot is reproducibility. A result published two years ago must be reproducible
exactly, which is impossible if it references live configuration that has since changed. Scheme and scale
versions are frozen once referenced; editing creates a new version.

A content hash over the canonical serialization gives tamper evidence. ADR-0009 states plainly that this
is not access control.

### What amendment does

Amendment creates version N+1. Version N remains readable with its own audit trail, and it is visible
that an amendment occurred (ADR-0009). The amendment is itself a workflow — request, authorization,
reason, recomputation, republication — each step permissioned, reason-bound and audited, MFA-gated and
step-up protected.

There is no delete: no permission and no code path (ADR-0009). `INT-013` and `INT-016` are the register
rows that assert a published result cannot be quietly overwritten.

### Ranking

ADR-0008. There is no writable rank anywhere: no API accepts a position value, no serializer exposes a
writable rank field, no admin form, no management command, no import path, and no permission — "because a
permission would imply an endpoint".

`SUBJECT_RESULT.subject_position` and `TERM_RESULT.overall_position` are annotated "engine written only"
(`../database/ERD.md` §5). The engine writes them inside its own transaction, and a single score change
recalculates the entire affected cohort — the class or arm, subject and term combination — under
`SELECT FOR UPDATE`, because rank is a property of a cohort and not of a student. Ties are deterministic
and tie behaviour is school configuration; nothing relies on database row order. Ranking may be switched
off as a first-class configuration state.

The principle in one line, from ADR-0008: "Inputs are correctable, outputs are not."

The derivation pipeline (`../architecture/02-DOMAIN-MODEL.md` §6): component aggregation per scheme
version → subject total and grade per grade-scale version → aggregate, average, GPA where configured →
ranking with deterministic tie rules → report card and broadsheet rendering. One engine, two renderings
(PD-010).

## 3. Fees, payments and expenses

### Invoice and payment states

`../database/ERD.md` §6.

| Enum | Values |
|---|---|
| `INVOICE.status` | `draft`, `issued`, `part_paid`, `paid`, `void` |
| `PAYMENT.verification_state` | `pending`, `verified`, `failed`, `reversed` |
| `DISCOUNT_APPLICATION.kind` | `discount`, `scholarship`, `sibling` |
| `EXPENSE.status` | `draft`, `pending`, `approved`, `paid`, `rejected`, `void` |

### How a payment becomes real

"Browser 'success' is never sufficient proof" (FINANCE). A payment becomes verified only after provider
verification and signed-webhook confirmation, validating amount, currency, reference and target invoice
(`../architecture/02-DOMAIN-MODEL.md` §9).

Webhook ingress order (`../architecture/12-INTEGRATIONS-AND-PROVIDERS.md` §6):

1. Verify the signature over the exact raw body.
2. Check timestamp freshness.
3. `INSERT` a `WebhookDelivery` row, unique on `(provider_key, provider_event_id)`.
4. Acknowledge with 200.
5. Enqueue.
6. Call the provider's server-side verification.
7. Apply the effect in a transaction with an idempotency key.

`PAYMENT.provider_reference` is unique where not null, which makes the database "the final word on webhook
idempotency" (`../database/ERD.md` §15). Replay cannot double-credit. Unmatched or mismatched payloads are
quarantined for operator review, never auto-applied.

Balances are derived from invoices, verified payments, discounts and reversals. A cached balance exists
only as a materialization refreshed in the same transaction as the ledger writes. Corrections are
reversals, never deletions (EXPENSES, FINANCIAL SECURITY).

School fee collection and platform subscription billing are separate domains with separate credentials
that never interchange (PD-021, `SEC-053`).

### Expense approval

PROCUREMENT/APPROVAL defines the shape: Request → Review → Approval → Purchase → Payment →
Inventory/expense, with approval thresholds. The permission ladder
(`../security/PERMISSION-MATRIX.md` §8): `finance.create_expense` → `finance.approve_expense_within_threshold`
`[M][U]` → `finance.approve_expense_above_threshold` `[M][U][R]` → `finance.void_expense` `[M][U][R]`.

Expenses are categorized by expenditure purpose and are not artificially allocated to classes (PD-012).

`APPROVAL_STEP` exists as a table in `../database/ERD.md` §6 with no columns defined, and the generic
`ApprovalRequest` in `../architecture/02-DOMAIN-MODEL.md` §9 is described only as "Generic threshold-based
approval". The detailed approval step model is not yet specified.

## 4. CBT examination

The eight checks that run before any question reaches any client (EXAM/CBT SECURITY, ADR-0011):
authenticated user, correct tenant, correct exam, correct candidate, enrollment and eligibility, exam open
according to server time, attempt permitted, that specific question permitted.

All eight are re-evaluated on every question request, not once per attempt (ADR-0011). The policy entry
point is `examination.policies.can_receive_question(principal, attempt, question) -> Decision`
(`../architecture/05-AUTHORIZATION.md` §6).

Structural expression rather than conditional logic (`../database/ERD.md` §8):

| Field | Meaning |
|---|---|
| `ATTEMPT_QUESTION.delivered_at` | Null means the question has not been released to that candidate |
| `ATTEMPT.started_at` | Server authoritative |
| `QUESTION_OPTION.is_correct` | Never serialized to a candidate |
| `EXAM.opens_at`, `closes_at`, `duration_seconds`, `randomize` | Server-side window and selection |
| `CANDIDATE.is_eligible` | Eligibility, checked per request |

Answers are excluded structurally, not conditionally (ADR-0011). Pools and randomization are resolved
server-side and persisted per attempt. Reconnection is server-enforced. Submission is idempotent and
server-authoritative. Every delivery is audited. PD-020 states the rule the client side must never break:
future or unavailable questions must never be pre-sent and merely hidden.

`ATTEMPT.state` is a string column whose enum values are **not defined** in
`../database/ERD.md` §8. What is defined is the append-only `AttemptEvent` audit of start, delivery,
answer, reconnect and submit (`../architecture/02-DOMAIN-MODEL.md` §12). The attempt state vocabulary is a
gap to close before the module is built.

`QUESTION.status`: `draft`, `review`, `approved`, `retired` (`../database/ERD.md` §8).

## 5. Question import

The pipeline exists so that a document a teacher found on the internet cannot become an examination
question without a human agreeing to it.

QUESTION IMPORT WORKFLOW, thirteen stages:

Upload → Security validation → Quarantine → Malware/file analysis → Parse → Extract → Detect questions,
options, answers and resources → Generate import preview → Teacher review → Validation → Teacher
correction → Approval/confirmation → Save into Question Vault.

`../architecture/02-DOMAIN-MODEL.md` §13 draws the same pipeline as eleven nodes: Upload → Validate type,
size, MIME, content → Quarantine in private storage → Malware and file analysis → Parse in isolated worker
→ Extract structure, math, assets → Detect questions, options, answers → Import preview with warnings and
confidence → Teacher review and correction → Explicit approval → Question Vault.

The governing rule, from the spec: "No imported question becomes examination-ready solely because parsing
succeeded." PD-018 records the same decision at product level.

Controls that make the pipeline safe rather than merely orderly:

| Control | Source |
|---|---|
| Import sources stored in `SC-3` with envelope encryption, never served to any client | ADR-0022, `../architecture/06-STORAGE.md` §7 |
| Parsing happens in an isolated worker with no outbound network, no provider credentials, macros disabled, resource caps, ephemeral temp files | ADR-0015, `../architecture/07-BACKGROUND-JOBS.md` §7 |
| Network isolation asserted by test, not by configuration review | ADR-0015, `SEC-042` |
| OCR output is untrusted, confidence recorded, never silently promoted | PDF INGESTION |
| No confidential question content sent to third-party AI or OCR without an approved data-processing policy | PART 4 SECURITY, C-09 |
| Provenance retained: original document, hash, uploader, school, timestamp, parser version, template version, extraction metadata, status, confirming user and time | IMPORT VERSIONING, `../architecture/02-DOMAIN-MODEL.md` §13 |

`IMPORT_BATCH.status` and `IMPORTED_QUESTION_DRAFT.review_state` exist as columns with enum values **not
defined** (`../database/ERD.md` §8). Another gap to close before the module is built.

## 6. Message sharing

The workflow behind VERY IMPORTANT SPECIAL REQUIREMENT and PD-014: tagging a third party on one message
must not expose the conversation around it.

| Entity | Role |
|---|---|
| `CONVERSATION` | Container, kind `staff_staff`, `parent_staff` or `group` |
| `CONVERSATION_PARTICIPANT` | Whole-conversation access. "There is no participant row granting whole-conversation access to a tagged third party" |
| `MESSAGE` | Ordered within its conversation by `sequence`, unique per conversation |
| `MESSAGE_SHARE` | An explicit grant of one message or a bounded contiguous range to one recipient, with actor, reason and timestamp |
| `SHARE_THREAD_MESSAGE` | Replies authored in the shared context, visible to share participants and the sharer, not to the untouched original conversation |

Readability rule (`../architecture/02-DOMAIN-MODEL.md` §10):

```text
readable(user, message) :=
    user is a participant of message.conversation
    OR exists MessageShare(message OR range containing message, recipient=user)
    OR message belongs to a ShareThread the user participates in
```

Enforcement is by query construction: out-of-range messages "are never selected by the query", derived
from `MESSAGE_SHARE.from_sequence` and `to_sequence` (`../database/ERD.md` §7). MESSAGING states the rule
that makes this a security property rather than a UI choice: enforce at database and API authorization
level, do not merely hide historical messages in the frontend. `PRM-027` and `PRM-028` are the register
rows, separated because the natural implementation grants thread access on share, which is wrong.

## 7. Restriction, tombstoning and retention holds

The erasure response. Nothing important is hard-deleted (ADR-0017).

| Enum | Values |
|---|---|
| `SUBJECT_RESTRICTION.state` | `restricted`, `tombstoned`, `lifted` |
| `restriction_state` on STUDENT, GUARDIAN, STAFF_PROFILE | `active`, `restricted`, `tombstoned` |
| `RETENTION_HOLD.state` | `active`, `released`, `expired` |
| `RETENTION_HOLD.basis` | `safeguarding_concern`, `financial_dispute`, `legal_dispute`, `regulatory_retention`, `audit_requirement`, `litigation_hold`, `other_lawful_obligation` |
| `RETENTION_HOLD.scope` | `identifiers`, `financial`, `academic`, `restricted`, `audit`, `all` |
| `DESTRUCTION_REFUSAL.attempted_operation` | `tombstone`, `tenant_purge`, `object_delete`, `audit_prune`, `backup_expiry` |

Restriction removes a subject from operational use — excluded from lists, search, dashboards, exports,
analytics and notifications — and is reversible. Tombstoning replaces identifiers with a tombstone
reference and is not reversible. Audit history is never pruned; payload identifiers are redacted in place
(ADR-0017). Tombstoning requires two-person control: `approved_by` must differ from `requested_by`
(`../database/ERD.md` §15).

A retention hold blocks five destruction paths (ADR-0021 §3):

1. The tombstoning step.
2. Tenant purge.
3. Object deletion, lifecycle expiry and orphan reaping.
4. Audit archival or pruning across the held range.
5. Backup expiry for recovery points needed to reconstruct the held subject.

It does not block restriction (§4), because the data subject's request can still be honoured
operationally while the obligation is preserved. Refusal is explicit, names the hold, its basis and its
authority, and is audited; silent no-ops are forbidden (§5) — with one qualification from §8, that where
the basis is `safeguarding_concern` an unprivileged actor receives a non-specific refusal and only an
authorized reader receives the reason, because the refusal must not disclose that a concern exists.
Release requires a principal who did not create the hold and emits a security notification (§6). Expiry
moves the state to `expired` and destroys nothing: destruction still requires the separate tombstoning
act with its own controls.

Holds are created automatically on safeguarding concern creation and on invoice or payment dispute (§7).

Tenant deletion is therefore: export, then restriction, then tombstoning (ADR-0017 §9) — and it stops if a
hold is active.

## 8. Exceptional access to restricted records

Class assignment happens first and is not the actor's choice: it is derived from the actor's standing
permissions and the category being accessed (ADR-0019 §4, `../database/ERD.md` §14). Three values appear
on `RESTRICTED_ACCESS_EVENT.access_class` — `A_safeguarding`, `B_emergency_clinical`,
`C_ordinary_clinical` — and only two on `RESTRICTED_ACCESS_GRANT.access_class`, because Class C is
standing permissioned access and creates no grant.

### Class B — emergency clinical

ADR-0019 §2, in document order:

1. Explicit reason, free-text, typed at the moment of access, not selected from a convenient list.
2. Narrow scope: one student, health category only. It does not open safeguarding and does not open the
   category.
3. Short expiry: minutes, self-closing, configurable within a platform-enforced maximum.
4. Step-up authentication, deliberately the cheapest factor the account holds.
5. Clear indication: an unmistakable persistent in-product banner stating that emergency access is in
   force, on whose authority, over which subject, and when it expires.
6. Complete audit: the grant, every read under it, and its closure.
7. A security-classified event, not merely an audit row.
8. Notification to the designated health lead plus school-configured recipients.

`review_state` is `not_required` for Class B.

### Class A — safeguarding

ADR-0019 §3. Everything in Class B, plus, in order:

1. Subject-of-concern exclusion, evaluated before the reason is even accepted.
2. Step-up authentication at the strongest factor the account holds.
3. A reason recorded as a safeguarding-relevant disclosure, not merely an access note.
4. Immediate high-priority notification to the designated safeguarding lead and audit administrators, not
   suppressible by recipient preference or quiet hours.
5. Mandatory post-hoc review: the grant is created `outstanding` and stays visible as outstanding until a
   designated lead records an outcome, then becomes `reviewed`.

The grant, the security event and the required notification are written in one transaction with the access
itself (ADR-0019 §6, ADR-0020). That is the correction PD-036 forced: a nullable `alerted_at` column
proved nothing.

### Class C — ordinary clinical

Standing permissioned access for the designated health lead. Audited at read level. No alert, no security
event (ADR-0019 §1, `PRM-035`).

## 9. Platform support access

`../architecture/05-AUTHORIZATION.md` §9, in order: request access with ticket, reason, scopes and
duration → approval required → approve → verify MFA and step-up → create time-limited grant → display
active-access indicator to the tenant → audit grant creation → access within granted scopes only → audit
every access under the grant → expire grant automatically → audit expiry.

Never open-ended; a grant requires a named target tenant, a stated reason, a scope, an expiry, MFA at the
time of request, and approval where sensitivity requires it (ADR-0016 §5). Impersonation is visibly
indicated for its duration and audited with both the platform actor and the grant reference (§6). The
school can see that platform access occurred, when, by whom in role terms and why (§7, `PRM-054`) — that
is the difference between support access and secret access. Result amendment, publication, permission
grants, financial adjustments and the entire restricted category are unreachable under any grant (§8,
ADR-0018), and `PRM-051` asserts that this holds for the highest platform authority.

`SUPPORT_TICKET.status` is a string with values **not defined** (`../database/ERD.md` §11).

## 10. Subscription lifecycle

`SUBSCRIPTION.status`: `trial`, `active`, `past_due`, `grace`, `suspended`, `cancelled`
(`../database/ERD.md` §10).

Transitions (`../architecture/11-SUBSCRIPTIONS.md` §5): Trial → Active on first payment; Trial →
Cancelled when the trial expires unconverted; Active → PastDue when an invoice is overdue; PastDue →
Active on payment; PastDue → Grace when the grace period begins; Grace → Active on payment; Grace →
Suspended when grace is exhausted; Suspended → Active on payment and reactivation; Suspended → Cancelled
on termination; Active → Cancelled when the school cancels.

`PLAN.pricing_model`: `per_student`, `fixed`, `enterprise`.

`SAAS_INVOICE.status` is now defined (PD-051): `draft`, `issued`, `partially_paid`, `paid`,
`overdue`, `void`. The legal transitions are `draft → issued`, `issued → partially_paid → paid`,
`issued|partially_paid → overdue`, and any unpaid state `→ void`. `paid` and `partially_paid` are
derived from the authoritative verified-payment allocation; a client never assigns them, and `void`
preserves the row and its history.

`SAAS_PAYMENT.status` (PD-048, PD-052): `recorded` is a claim awaiting verification; `verified` is
the only state that counts as money and permits activation or an activation code; `rejected` and
`reversed` are terminal displayed states. Recording and verification are separate permissions, so
the operator who records a claim is not, by that act alone, able to declare the money true. Reversal
is a third permission, distinct from verification, so declaring money true does not also grant the
power to undo it. Recording and reversal are reason-mandatory (`[R]`); the append-only audit kernel
is not installed yet, so the required reason is stored on the payment row (`recording_reason`,
`reversal_reason`) and must be forwarded to the ledger when it exists
(`../security/PERMISSION-MATRIX.md` §14 note 6).

`SUBSCRIPTION_ACTIVATION_CODE.status`: `issued`, `redeemed`, `revoked`, `expired`. Redemption is
single-use and atomic, and every failure answers with one generic invalid-code error.

Two open decisions attach here: C-05, what counts as a billable active student, and C-06, whether a
suspended school retains published-result read and self-export. C-06 matters to guardians, not only to the
school.

## 11. Notification delivery states

The distinction PD-036 exists to enforce: accepted by a provider is not delivered.

Ordinary notifications (`../architecture/08-NOTIFICATIONS.md` §7): `queued` accepted for a channel; `sent`
handed to the provider successfully; `delivered` provider confirmed, where the channel can confirm;
`failed` terminal failure with reason; `suppressed` not attempted because of preference, quiet hours,
invalid address or hard bounce.

Security notifications (`SECURITY_NOTIFICATION_DELIVERY.state`, ADR-0020 §4): `PENDING` written and
committed, not yet handed to any provider; `ATTEMPTED` dispatch attempted, outcome unknown or retryable
failure recorded; `ACCEPTED_BY_PROVIDER` provider accepted the request — "This is not delivery";
`DELIVERED` provider affirmatively confirmed, only set where the channel can confirm; `FAILED` terminal
failure with reason.

`DELIVERED` is never inferred, and a check constraint requires `provider_confirmation` to be present when
the state is `DELIVERED` (`../database/ERD.md` §15). Security notifications are non-suppressible, and total
failure escalates and stays outstanding rather than disappearing (ADR-0020 §5, §6). Acknowledgement is
tracked separately from delivery.

Scope of security notification (ADR-0020 §8): all three access classes, MFA disablement, permission
escalation, support-grant creation, audit-configuration change, tombstone approval, retention-hold
release.

## 12. Promotion

**No workflow state machine is defined.** What exists:

Outcomes (PROMOTION): Promoted, Repeated, Transferred, Withdrawn, Graduated. `ENROLLMENT.status`:
`active`, `promoted`, `repeated`, `transferred`, `withdrawn`, `graduated`
(`../database/ERD.md` §3).

Rule: bulk promotion at the end of an academic session creates new enrollment records and never destroys
previous enrollment history.

Authority is undecided — C-14. Interim position: the engine computes and recommends; a human with
authority confirms, and the promotion is recorded as a decision with an actor, like publication.

## 13. Attendance

**No workflow state machine is defined**, and this is correct rather than missing: attendance states are
school configuration.

Seeded defaults (ATTENDANCE): Present, Absent, Late, Excused, plus school-configurable states.
`../architecture/02-DOMAIN-MODEL.md` §8 is explicit that these are "seeded defaults, not an enum in code".
Staff attendance is a parallel record against `StaffProfile`. Absence emits `attendance.absent`.

The daily student attendance tables now exist: `../database/ERD.md` §3.1 (`ATTENDANCE_STATE`,
`ATTENDANCE_REGISTER`, `ATTENDANCE_RECORD`, `ATTENDANCE_CORRECTION`) closes the missing-table half of
`B-15` in §14. Staff attendance is **not** modelled: `attendance.mark_staff_attendance` and
`attendance.view_staff_attendance` are reserved codenames only (PD-069), and no staff-attendance table
exists.

## 14. Gaps this document deliberately leaves open

Recording these here so they are found before implementation rather than during it.

| Gap | Where it bites |
|---|---|
| `ATTEMPT.state` enum values undefined | `examination` module |
| `IMPORT_BATCH.status` and `IMPORTED_QUESTION_DRAFT.review_state` values undefined | `questionbank` module |
| `APPROVAL_STEP` columns undefined; generic approval model unspecified | `finance` expense approval |
| `SUPPORT_TICKET.status` values undefined | `control_plane` support module |
| Attendance table absent from the ERD | **Closed** for daily student attendance by `../database/ERD.md` §3.1; staff attendance remains deliberately unmodelled (PD-069) |
| Result amendment approver authority | C-15, blocks the amendment workflow |
| Promotion confirmation authority | C-14, blocks automatic promotion |
