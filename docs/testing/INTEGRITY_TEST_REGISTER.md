# Integrity Test Register

Status: Proposed — no test in this register exists yet
Traces to: MASTER_PRODUCT_SPEC.md — RESULT INTEGRITY, RESULT SECURITY, FINANCIAL SECURITY, ACID,
AUDIT LOGGING, BROADSHEET, EXAM SECURITY, PART 4
Governed by: `TEST_STRATEGY.md`
Sources consolidated: `../architecture/02-DOMAIN-MODEL.md` §16, `../architecture/10-AUDIT.md` §10,
`../architecture/09-EVENTS-AND-OUTBOX.md` §10, `../architecture/07-BACKGROUND-JOBS.md` §11,
`../architecture/11-SUBSCRIPTIONS.md` §10, `../architecture/01-MODULE-BOUNDARIES.md` §14,
`../database/ERD.md` §16, ADR-0005, ADR-0007 to ADR-0011, ADR-0015, ADR-0017, ADR-0020, ADR-0021

## 1. What integrity means here

Four properties, each of which the spec treats as non-negotiable:

- A published academic result cannot change without leaving a complete record of what changed and who
  changed it (RESULT INTEGRITY).
- A financial record cannot be destroyed, and money cannot be created or lost by arithmetic
  (FINANCIAL SECURITY, ADR-0005).
- The audit trail cannot be altered by anyone, including someone holding database access (AUDIT LOGGING,
  ADR-0007).
- A historical figure re-derives identically from its own snapshot, years later, after the live
  configuration has moved on (PLATFORM DESIGN PRINCIPLE: "Historically reproducible").

The fourth is the one most systems fail, and it fails silently. A report card reprinted in 2029 that
shows different marks from the one issued in 2026 is a catastrophic defect that no error log records.
`INT-014` is the test that catches it.

## 2. Results engine

| ID | Obligation | Source | Category | Gate |
|---|---|---|---|---|
| INT-001 | No model field, serializer field, form, import path, service argument or management command accepts a position value | RESULT SECURITY, PD-008, ADR-0008, A-06 | ARC | Merge |
| INT-002 | A direct write attempt against a rank column is rejected | TESTING, ADR-0008 | INT | Merge |
| INT-003 | Broadsheet and report card figures match exactly for the same cohort, figure for figure | BROADSHEET, PD-010, ADR-0008 | INT | Merge |
| INT-004 | Changing one student's score updates every affected student's position in the cohort | RESULT SECURITY, ADR-0008 | INT | Merge |
| INT-005 | Two runs of the engine over identical inputs produce identical output, including position | `../architecture/02-DOMAIN-MODEL.md` §16, ADR-0008 | INT | Merge |
| INT-006 | Tie configuration produces deterministic, repeatable ordering with no reliance on database row order | GRADING, ADR-0008 | INT | Merge |
| INT-007 | Concurrent score submissions do not produce inconsistent rankings | ACID, ADR-0008, A-21 | INT | Merge |
| INT-008 | Disabling ranking removes it from every output without altering any score | ADR-0008 | INT | Merge |
| INT-009 | A published historical rank re-derives from its publication snapshot | ADR-0008, ADR-0009 | INT | Merge |
| INT-010 | A scheme whose component weights do not reconcile is refused at the database level, not only in application validation | `../architecture/02-DOMAIN-MODEL.md` §16 | INT | Merge |
| INT-011 | Cohort ranks recompute consistently after a score change, and simultaneous recalculations do not interleave | `../architecture/07-BACKGROUND-JOBS.md` §11 | INT | Merge |
| INT-012 | Rapid repeated triggers coalesce into one recalculation without dropping the last change | `../architecture/07-BACKGROUND-JOBS.md` §11 | INT | Merge |

`INT-001` is an architecture test rather than a behavioural one because behavioural coverage cannot be
complete here. Any new serializer could add a writable rank field, and only static analysis over every
write schema catches the one nobody thought to test.

## 3. Publication immutability

| ID | Obligation | Source | Category | Gate |
|---|---|---|---|---|
| INT-013 | Any in-place mutation of a published result is rejected | TESTING, RESULT INTEGRITY, ADR-0009, A-05 | INT | Merge |
| INT-014 | A publication re-derives fully from its stored snapshot and matches its content hash | ADR-0009, `../architecture/02-DOMAIN-MODEL.md` §16 | INT | Merge |
| INT-015 | Changing a grade scale or assessment scheme after publication alters no published figure | ADR-0009, `../architecture/02-DOMAIN-MODEL.md` §16 | INT | Merge |
| INT-016 | Amendment produces version N+1 and leaves version N readable with its own audit trail | RESULT INTEGRITY, PD-009, ADR-0009 | INT | Merge |
| INT-017 | Amendment without a reason fails; amendment without step-up fails | ADR-0009 | INT | Merge |
| INT-018 | Concurrent publication attempts produce exactly one publication | ACID, ADR-0009, A-22 | INT | Merge |
| INT-019 | No code path deletes a result or a publication | ADR-0009, ADR-0017 | ARC | Merge |
| INT-020 | Recalculation cannot silently alter a published version | `../architecture/07-BACKGROUND-JOBS.md` §11 | INT | Merge |
| INT-021 | Promotion creates a new enrollment row and leaves prior rows byte-identical | PROMOTION, `../architecture/02-DOMAIN-MODEL.md` §16 | INT | Merge |
| INT-022 | Editing an assessment scheme alters no already-published result | `../architecture/02-DOMAIN-MODEL.md` §16 | INT | Merge |
| INT-023 | Correcting an attendance record preserves the prior value and its actor | `../architecture/02-DOMAIN-MODEL.md` §16 | INT | Merge |

`INT-014` is the highest-value test in this register. It fails if any calculation reads live configuration
instead of the snapshot, which is the single most likely route by which a historical report card silently
changes.

## 4. Money

| ID | Obligation | Source | Category | Gate |
|---|---|---|---|---|
| INT-024 | No float type appears in any monetary field, asserted by schema introspection | ADR-0005, `../database/ERD.md` §16 | ARC | Merge |
| INT-025 | Currency mismatch in any arithmetic operation raises | ADR-0005 | UNT | Merge |
| INT-026 | Percentage discount allocation across invoice lines sums exactly to the intended total | ADR-0005 | UNT | Merge |
| INT-027 | A round trip through storage preserves the exact amount | ADR-0005 | INT | Merge |
| INT-028 | Zero-decimal currency handling is correct | ADR-0005 | UNT | Merge |
| INT-029 | A price change to a fee structure or a subscription plan alters no already-issued invoice | ADR-0005, `../architecture/11-SUBSCRIPTIONS.md` §10 | INT | Merge |
| INT-030 | No financial record has a destructive delete path; void and reversal only | EXPENSES, FINANCIAL SECURITY, ADR-0017, A-15 | ARC | Merge |
| INT-031 | A replayed payment webhook credits exactly once | TESTING, ADR-0006, A-10 | INT | Merge |
| INT-032 | A webhook whose amount or currency mismatches the invoice never applies | `../architecture/12-INTEGRATIONS-AND-PROVIDERS.md` §11 | INT | Merge |
| INT-033 | No expense model accepts a class or arm allocation | PD-012, `../architecture/02-DOMAIN-MODEL.md` §16 | ARC | Merge |
| INT-034 | Metering over identical snapshots yields an identical invoice figure | `../architecture/11-SUBSCRIPTIONS.md` §10 | INT | Merge |
| INT-035 | Repeated scheduled subscription runs do not double-advance or double-invoice | `../architecture/11-SUBSCRIPTIONS.md` §10 | INT | Merge |
| INT-036 | No query or report joins school fees with platform subscription revenue | `../architecture/11-SUBSCRIPTIONS.md` §10 | ARC | Merge |
| INT-037 | Manual payment recording requires step-up and a reference, and produces an audit record | `../architecture/11-SUBSCRIPTIONS.md` §10 | INT | Merge |

`INT-026` looks trivial and is not. Percentage allocation across lines is where rounding creates or
destroys a unit of currency, and a discount that sums to one kobo less than intended is a defect that
compounds across every invoice a school issues.

## 5. Audit chain

| ID | Obligation | Source | Category | Gate |
|---|---|---|---|---|
| INT-038 | Every action in the registry produces exactly one audit row | AUDIT LOGGING, ADR-0007 | INT | Merge |
| INT-039 | A rolled-back operation leaves no audit row; a committed operation always has one | ADR-0007 | INT | Merge |
| INT-040 | The application role cannot update or delete audit rows, and the trigger rejects the attempt | AUDIT LOGGING, ADR-0007, A-23 | INT | Merge, and CAP via G-01.6 |
| INT-041 | Chain verification detects an injected, altered or removed row | ADR-0007, A-23 | INT | Merge |
| INT-042 | No credential, token, secret or answer key appears in any audit payload | ADR-0007 | INT | Merge |
| INT-043 | Archival preserves chain verifiability | ADR-0007, `../architecture/10-AUDIT.md` §10 | INT | Merge |
| INT-044 | No code path prunes audit rows while pruning is disabled | PD-031, `../architecture/10-AUDIT.md` §10 | ARC | Merge |
| INT-045 | A held audit range is skipped by archival and by pruning even when pruning is enabled | ADR-0021 §3, `../architecture/10-AUDIT.md` §10 | INT | Merge |
| INT-046 | Actions under a support grant record both the platform actor and the grant | ADR-0007, ADR-0016 | INT | Merge |
| INT-047 | Denied sensitive operations are recorded | `../architecture/10-AUDIT.md` §10 | INT | Merge |
| INT-048 | Audit export requires permission and step-up, and is itself audited | `../architecture/10-AUDIT.md` §10 | INT | Merge |
| INT-049 | No service performs a registered auditable action without emitting its event | `../architecture/10-AUDIT.md` §10 | ARC | Merge |

`INT-049` is the anti-bypass test. `INT-038` proves the registered actions audit correctly; `INT-049`
proves nobody added a second write path that skips the audit call, which is how audit coverage decays.

## 6. Events and outbox

| ID | Obligation | Source | Category | Gate |
|---|---|---|---|---|
| INT-050 | A rolled-back transaction leaves no outbox row and sends nothing | ADR-0006, `../architecture/09-EVENTS-AND-OUTBOX.md` §10 | INT | Merge |
| INT-051 | No handler observes uncommitted state | ADR-0006, `../architecture/09-EVENTS-AND-OUTBOX.md` §10 | INT | Merge |
| INT-052 | Duplicate dispatch produces one effect per handler | ADR-0006, `../architecture/09-EVENTS-AND-OUTBOX.md` §10 | INT | Merge |
| INT-053 | The declared handler graph is acyclic | `../architecture/09-EVENTS-AND-OUTBOX.md` §10 | ARC | Merge |
| INT-054 | No sensitive field name appears in any event payload | `../architecture/09-EVENTS-AND-OUTBOX.md` §10 | ARC | Merge |
| INT-055 | A consumer rejects an unsupported schema version rather than misreading it | `../architecture/09-EVENTS-AND-OUTBOX.md` §10 | INT | Merge |
| INT-056 | Replay rebuilds projections and sends nothing externally | `../architecture/09-EVENTS-AND-OUTBOX.md` §10 | INT | Merge |
| INT-057 | Exhausted retries land in dead-letter with full context, in both the job and the event paths | `../architecture/07-BACKGROUND-JOBS.md` §11, `../architecture/09-EVENTS-AND-OUTBOX.md` §10 | INT | Merge |
| INT-058 | Running each critical task twice produces one effect | `../architecture/07-BACKGROUND-JOBS.md` §11 | INT | Merge |
| INT-059 | A failing bulk import leaves no partial data | `../architecture/07-BACKGROUND-JOBS.md` §11 | INT | Merge |
| INT-060 | Data migrations touching results or money produce the same end state when applied twice | `../architecture/01-MODULE-BOUNDARIES.md` §14 | INT | Merge |

`INT-056` matters because replay is a recovery tool. A replay that re-sends notifications turns an
incident recovery into a second incident: every guardian receives every fee reminder again.

## 7. Restriction, tombstoning and retention

The data-protection design in ADR-0017 and ADR-0021 rests on a claim that must be tested from both
directions: nothing is destroyed, and restricted subjects are nonetheless invisible.

| ID | Obligation | Source | Category | Gate |
|---|---|---|---|---|
| INT-061 | No code path hard-deletes a person, enrollment, result, publication, financial record or audit row | ADR-0017 §1, A-35 | ARC | Merge |
| INT-062 | A restricted subject is absent from list, search, export, analytics and notification paths in every domain | ADR-0017 §2, A-36 | INT | Merge |
| INT-063 | Restriction is enforced in shared selectors, so a new endpoint inherits it by default | ADR-0017 | ARC | Merge |
| INT-064 | A tombstoned subject's identifiers are unreadable through every API path | ADR-0017 | INT | Merge |
| INT-065 | Foreign keys referencing a tombstoned subject still resolve; tombstoning leaves no orphan | ADR-0017, `../database/ERD.md` §16 | INT | Merge |
| INT-066 | The audit hash chain verifies across restriction and redaction | ADR-0017 §5, A-37 | INT | Merge |
| INT-067 | Redaction removes personal identifiers from audit payloads while preserving actor, action and chain fields | ADR-0017 §5 | INT | Merge |
| INT-068 | A published result remains re-derivable and hash-verifiable after its subject is restricted | ADR-0017 | INT | Merge |
| INT-069 | A tombstone transition is refused when requester and approver are the same person | ADR-0017 §8, A-37 | INT | Merge |
| INT-070 | Restriction can be lifted with authority and reason, and the lift is audited | ADR-0017 | INT | Merge |
| INT-071 | Tombstoning a subject under an active hold is refused, the refusal names the hold to an authorized actor, and the refusal is recorded append-only | ADR-0021 §5, A-40 | INT | Merge |
| INT-072 | The refusal is non-specific to an actor who may not know a safeguarding concern exists, and specific to one who may | ADR-0021 §8, A-34 | INT | Merge |
| INT-073 | Raising a safeguarding concern creates a hold without human action; disputing an invoice or payment does the same | ADR-0021 §7 | INT | Merge |
| INT-074 | Tenant purge, object lifecycle expiry, orphan reaping, audit pruning and backup expiry are each refused for held scopes | ADR-0021 §3, A-41 | INT | Merge |
| INT-075 | No destruction entry point bypasses the hold check | ADR-0021 §3, A-41 | ARC | Merge |
| INT-076 | Release by the creating principal is refused; release by a different authorized principal succeeds, is audited, and emits a security notification | ADR-0021 §6, A-42 | INT | Merge |
| INT-077 | An expired hold destroys nothing; destruction still requires the separate tombstoning act | ADR-0021 §6 | INT | Merge |
| INT-078 | A subject may carry overlapping holds from different bases, and releasing one leaves the others in force | ADR-0021 §9 | INT | Merge |
| INT-079 | Restriction of a held subject succeeds while the record survives | ADR-0021 | INT | Merge |

`INT-075` is the structural counterpart to `INT-074`. Enumerating five destruction paths and testing each
is necessary but insufficient, because the sixth path someone adds next year is the one that destroys held
evidence. The architecture test asserts the check lives in the shared path, so a new caller inherits it.

## 8. Security notification atomicity

| ID | Obligation | Source | Category | Gate |
|---|---|---|---|---|
| INT-080 | A rolled-back exceptional-access transaction leaves no grant, no audit event and no security notification | ADR-0020 §1, A-43 | INT | Merge |
| INT-081 | A committed grant always has at least one notification row per required recipient, asserted at database level rather than by application convention | ADR-0020 §3 | INT | Merge, and CAP via G-01.12 |
| INT-082 | With every external provider unavailable, exceptional access still succeeds and the in-product notification exists in `PENDING` | ADR-0020 §2, A-43 | INT | Merge |
| INT-083 | No code path sets `DELIVERED` without a recorded provider confirmation payload | ADR-0020 §4, A-44 | INT | Merge |
| INT-084 | A channel that cannot confirm delivery terminates at `ACCEPTED_BY_PROVIDER`, and no operator surface renders that as delivered | ADR-0020 §4, PD-036 | INT | Merge |
| INT-085 | Recipient preferences, quiet hours, digesting, coalescing and SMS cost caps do not suppress a security notification | ADR-0020 §5, A-45 | INT | Merge |
| INT-086 | Total delivery failure across all channels raises an escalation that stays outstanding until worked | ADR-0020 §6, A-45 | INT | Merge |
| INT-087 | A Class A grant is created outstanding and cannot be closed without a recorded review outcome | ADR-0019 §3, A-46 | INT | Merge |
| INT-088 | Security notifications dispatch on their own queue and are not delayed by a saturated reports queue | ADR-0020 §9 | INT | Merge |
| INT-089 | `alerted_at` exists on no migration and is referenced by no code | ADR-0020 | ARC | Merge |
| INT-090 | The audit event, the grant and the notification share one correlation id | ADR-0020 | INT | Merge |

`INT-089` is unusual: a test asserting the absence of a column. It exists because the removed field
encoded a false guarantee, and a reintroduced `alerted_at` would silently restore the belief that a
non-null timestamp proves an alert was delivered.

## 9. Exam and question integrity

| ID | Obligation | Source | Category | Gate |
|---|---|---|---|---|
| INT-091 | No response during an attempt contains a future question or any correct-answer field, including through nested or prefetched relations | EXAM SECURITY, ADR-0011, A-01 | INT | Merge |
| INT-092 | Client clock manipulation does not extend an attempt | ADR-0011, A-03 | INT | Merge |
| INT-093 | Revoking eligibility mid-attempt stops delivery immediately | ADR-0011 | INT | Merge |
| INT-094 | Reconnection returns the identical resolved question sequence | ADR-0011 | INT | Merge |
| INT-095 | Refresh does not reroll a randomized pool | ADR-0011 | INT | Merge |
| INT-096 | Duplicate submission produces one recorded submission | ADR-0011 | INT | Merge |
| INT-097 | Every question delivery produces an audit record | ADR-0011 | INT | Merge |
| INT-098 | A question imported from a document cannot reach approved state without a recorded human review | PD-018, ADR-0015, `../architecture/02-DOMAIN-MODEL.md` §16 | INT | Merge |
| INT-099 | A successful parse leaves questions in draft, invisible to students | ADR-0015 | INT | Merge |
| INT-100 | Low-confidence extractions are flagged and cannot reach examination-ready state without review | ADR-0010, ADR-0015 | INT | Merge |
| INT-101 | A DOCX equation imports, converts, stores, renders and prints with meaning preserved | ADR-0010 | INT | Merge |
| INT-102 | Preview, delivery and print outputs are identical for the same canonical content | ADR-0010 | INT | Merge |
| INT-103 | Unicode-representable notation is stored as Unicode, not as unnecessary markup | ADR-0010 | UNT | Merge |
| INT-104 | Regenerating cached HTML from canonical content produces identical output | ADR-0010 | INT | Merge |
| INT-105 | Parser and converter versions are recorded on every import batch | IMPORT VERSIONING, ADR-0010, ADR-0015 | INT | Merge |
| INT-106 | No code path sends question content to an external service | PART 4 SECURITY, ADR-0015 | ARC | Merge |

`INT-106` is an architecture test because it is a prohibition rather than a behaviour, and the founder
directive attached to it is unambiguous: no confidential exam content leaves the platform until a
data-processing position exists (`../deployment/PRODUCTION-READINESS.md` §8, G-06.7).

## 10. Schema and structural integrity

| ID | Obligation | Source | Category | Gate |
|---|---|---|---|---|
| INT-107 | Every foreign key into results, scores, invoices, payments and audit uses `PROTECT`, never `CASCADE` | `../architecture/01-MODULE-BOUNDARIES.md` §14, `../database/ERD.md` §16 | ARC | Merge |
| INT-108 | Declared unique constraints in `../database/ERD.md` §15 exist in the database | `../database/ERD.md` §16 | ARC | Merge |
| INT-109 | The committed ERD matches the generated schema; divergence fails the build | `../database/ERD.md` §16 | ARC | Merge |
| INT-110 | No migration drops or alters the type of a column on an academic or financial model without a referenced ADR | `../architecture/01-MODULE-BOUNDARIES.md` §14 | ARC | Merge |
| INT-111 | A domain writes only its own tables; a foreign key reference is not a write permission | `../architecture/01-MODULE-BOUNDARIES.md` §14 | ARC | Merge |
| INT-112 | Each shared reference table has exactly one owning domain | `../architecture/01-MODULE-BOUNDARIES.md` §14 | ARC | Merge |

`INT-107` matters more here than in most systems. Because no hard delete exists anywhere (ADR-0017), a
stray `CASCADE` never surfaces in normal operation. It surfaces the first time anyone removes a row, which
is exactly the moment when losing a child's academic history would be least recoverable.

`INT-109` is what keeps the rest of `../database/ERD.md` honest. Without it, every other assertion in the
ERD tests the schema and none of them test the document.

## 11. Suspension and lifecycle

| ID | Obligation | Source | Category | Gate |
|---|---|---|---|---|
| INT-113 | Suspension deletes nothing and preserves audit and backups | `../architecture/11-SUBSCRIPTIONS.md` §10, A-25 | INT | Merge |
| INT-114 | Grace expiry suspends exactly once and is reversible on payment | `../architecture/11-SUBSCRIPTIONS.md` §10 | INT | Merge |
| INT-115 | Trial expiry causes no data loss | `../architecture/11-SUBSCRIPTIONS.md` §10 | INT | Merge |
| INT-116 | A replayed platform subscription webhook credits once | `../architecture/11-SUBSCRIPTIONS.md` §10 | INT | Merge |
| INT-117 | A disaster-recovery restore does not overwrite a published result or a financial record in place; corrections follow amendment and void paths | `../deployment/BACKUP-AND-DR.md` §7, A-56, `../security/ASSUME-BREACH.md` §12 | INT | Merge |

## 12. Coverage requirement

Results, money and exam delivery carry a 100 percent branch coverage floor
(`TEST_STRATEGY.md` §7). The reason is specific rather than aspirational: in these three areas an
untested branch does not produce a visible error. It produces a wrong number on a document a parent
keeps, an amount a school reconciles against a bank statement, or a question a candidate should not have
seen. None of those raise an exception, and none appear in a log.
