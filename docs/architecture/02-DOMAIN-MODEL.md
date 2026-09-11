# 02 — Domain Model

Status: Proposed
Traces to: MASTER_PRODUCT_SPEC.md — ACADEMIC DATA MODEL, ASSESSMENTS, GRADING, RESULT WORKFLOW, RESULT INTEGRITY, BROADSHEET, FINANCE, MESSAGING, EXAM/CBT SECURITY, PART 4

Entity diagrams are in `docs/database/ERD.md`. This document defines the concepts,
invariants and engines behind them.

## 1. Bounded contexts

```mermaid
graph TB
    subgraph Foundation
        ORG["Organization / School / Campus"]
        ACA["Academic Structure"]
        ENR["People and Enrollment"]
    end
    subgraph Academic
        ASM["Assessment"]
        RES["Results"]
        ATT["Attendance"]
        LRN["Learning / LMS"]
        EXM["Examination / CBT"]
        QBK["Question Vault"]
    end
    subgraph Operations
        FIN["Finance"]
        COM["Communication"]
        QRY["Staff Query"]
        CAL["Calendar"]
        DOC["Documents"]
    end
    subgraph Kernel
        IDN["Identity and Authorization"]
        AUD["Audit"]
        EVT["Events"]
        NTF["Notifications"]
    end

    ORG --> ACA --> ENR
    ENR --> ASM --> RES
    ENR --> ATT
    ACA --> LRN
    QBK --> EXM --> ASM
    ENR --> FIN
    ENR --> COM
    ENR --> DOC
    RES --> DOC
    IDN --> ORG
```

## 2. Tenancy hierarchy

The spec mandates: Platform → Organization/School Group → School → Campus → Academic
Session → Term → Department → Class → Arm/Stream → Subject (ARCHITECTURAL HIERARCHY).

Modelling decisions:

- **School is the tenant boundary.** Every tenant-owned row carries `school_id`. This is
  the unit of data isolation, subscription, branding and configuration.
- **Organization is optional and above the boundary.** A school may exist with
  `organization_id = NULL` ("A school can operate independently"). Organization enables
  future group-level roll-up without restructuring.
- **Campus is optional and below the boundary.** `campus_id` is nullable on rows where it
  is meaningful. A single-campus school never sees the concept. Nullable-from-the-start
  avoids a painful backfill later ("A school may eventually have multiple campuses").
- **Session and Term are tenant data, not global.** Each school defines its own calendar,
  term count and names. Nothing assumes three terms.
- **Department, Class, Arm, Subject are all tenant-configured rows.**

Why not make Organization the tenant boundary: most customers are single schools, and
authorization, subscription and isolation all naturally attach to a school. Making the
common case pay for the rare case would complicate every query. Group-level access is
expressed instead as a principal holding grants across several schools
(`05-AUTHORIZATION.md` §8). Recorded as ADR-0004.

## 3. Academic structure

| Entity | Notes |
|---|---|
| `AcademicSession` | Per school; name is free text; start and end dates; exactly one current session enforced by partial unique index |
| `Term` | Belongs to session; ordered; arbitrary count; non-overlapping dates enforced by exclusion constraint |
| `Department` | Optional grouping; HOD assignment attaches here |
| `SchoolClass` | School-defined name and explicit `order_index`; progression target for promotion |
| `ClassArm` | Optional stream within a class |
| `Subject` | School-defined; reusable across classes |
| `SubjectClassAssignment` | Subject offered to a class, optionally arm-specific, session-scoped, with a per-offering assessment scheme reference |
| `TeacherAssignment` | Staff + subject + class/arm + session (+ term where needed); the authorization source for score entry |
| `ClassTeacherAssignment` | Pastoral ownership of a class/arm per session; drives parent-teacher channels and report remarks |

Hard rules:

- Class names are data. "Never hard-code: Creche, Nursery, Primary, JSS, SS, Grade, Year"
  (CLASS CONFIGURATION). Ordering is an integer the school controls; promotion mapping is
  an explicit edge, not `order_index + 1`, because progression is not always linear.
- Teacher assignments are session-aware ("Teacher assignments are session-aware",
  ACADEMIC DATA MODEL). Losing an assignment must not retroactively remove the record that
  the teacher entered a score last year.
- Score-entry authorization derives from `TeacherAssignment`, never from a job title
  ("Do not derive authorization merely from job-title strings", IDENTITY AND ROLES).

## 4. People and enrollment

| Entity | Notes |
|---|---|
| `Student` | Person record; tenant-scoped; admission number unique per school |
| `Guardian` | Parent or guardian; may relate to several students; may span siblings |
| `GuardianRelationship` | Student ↔ guardian with relationship type, custody and contact flags, and communication permission |
| `StaffProfile` | Employment-facing record for a **tenant principal**: a tenant `User` holding a `SchoolMembership` of `person_type` staff in this school (ADR-0016 §1). Never a `PlatformPrincipal`, and no `StaffProfile` column may reference a control-plane principal |
| `Enrollment` | Student + session + class + optional arm + status; the historical spine |

`StaffProfile` is tenant-scoped and sits wholly in the tenant plane. Employment is a relationship between
a school and a person, so the record carries `school_id` and its authority derives from
`SchoolMembership` and the role assignments hanging off it (`../database/ERD.md` §3). A `PlatformPrincipal`
is a separate principal type that can hold no tenant permission at all (ADR-0016 §1), so it cannot be the
subject of employment in a school. Any schema, service or import that lets a `StaffProfile` point at a
control-plane principal creates exactly the cross-plane link ADR-0016 §10 declares structurally
impossible, and `PRM-047`, `PRM-066`, `PRM-067`, `PRM-068` and `PRM-069` exist to fail the build on it.

`Enrollment` is the single most important structural decision in the academic model.
"Enrollment should connect student + session + class/arm. Do NOT simply overwrite a
student's class each year" (ACADEMIC DATA MODEL).

Therefore `Student` has no `current_class` column as source of truth. Current class is
derived from the enrollment for the current session. A denormalized pointer may exist as
a cache, but it is rebuilt from enrollments and is never authoritative.

Enrollment status: active, promoted, repeated, transferred, withdrawn, graduated
(PROMOTION). Promotion creates new rows; it never mutates or deletes old ones. Graduation
produces an alumni view over preserved history rather than a data migration into a
separate table (ALUMNI: "Historical academic records remain preserved").

Parent access derives strictly from `GuardianRelationship`, evaluated per request.
"Parent A cannot access another parent's child" is a required test (TESTING).

## 5. Assessment

The configurability requirement is sharpest here. Schools define their own assessment
model, and values are not necessarily numeric (ASSESSMENTS).

| Entity | Notes |
|---|---|
| `AssessmentScheme` | Named, versioned set of components; attached to class/subject/session offerings |
| `AssessmentComponent` | Name, `max_value`, `weight`, `value_type`, ordering, sequence |
| `AssessmentValueType` | numeric, grade_key, rubric, boolean, descriptive |
| `RubricKeySet` / `RubricKey` | Key, label, description, optional `numeric_equivalent` |
| `GradeScale` / `GradeBand` | Boundaries, labels, remarks, optional points/GPA |
| `Score` | Enrollment + component + subject offering + term; typed value; entered-by; status |
| `ScoreRevision` | Immutable prior values with actor, timestamp and reason |

Design points:

- `Score` stores the raw entered value in a form appropriate to its type, plus an
  optional derived numeric used only for calculation. Display always uses the original.
  "Allow optional internal numerical mapping when calculations require it while preserving
  displayed key/value" (ASSESSMENTS).
- Component weights are validated at scheme level with a database check. A scheme whose
  weights do not reconcile cannot be activated. Which reconciliation rule applies —
  weights summing to 100, or `max_value` totals — is a configuration property of the
  scheme, because both patterns appear in the spec's examples.
- Schemes are versioned and immutable once used by a published result. Editing creates a
  new version. This is what makes historical reproduction possible (§7).
- Descriptive and boolean components can be non-contributing to aggregate score. A
  behaviour rubric may appear on a report card without polluting the academic total. The
  scheme declares contribution explicitly rather than inferring it.

## 6. Results engine

The single most integrity-sensitive component in the product.

```mermaid
graph LR
    A["Approved Scores"] --> B["Component aggregation<br/>per scheme version"]
    B --> C["Subject total and grade<br/>per GradeScale version"]
    C --> D["Aggregate, average,<br/>GPA where configured"]
    D --> E["Ranking, when enabled,<br/>with deterministic tie rules"]
    E --> F["Report card and broadsheet<br/>rendering"]
```

Non-negotiable properties, each traceable:

1. **Rank is computed, never stored as input.** No API accepts a position value; no
   serializer exposes a writable rank field. "There must not be a normal API allowing
   someone to directly type/change calculated overall position" (RESULT SECURITY, PD-008).
   A computed rank may be materialized for performance, but only ever written by the
   engine inside its transaction, and the engine is the only writer.
2. **One engine, two renderings.** Broadsheet and report card call the same function.
   "Never implement independent calculation rules" (BROADSHEET, PD-010). Enforced by a
   test asserting figure-for-figure equality across both outputs for the same cohort.
3. **Score change triggers cohort recalculation.** "Changing a score can change multiple
   students' positions, so affected ranking must be consistently recalculated"
   (RESULT SECURITY). Recalculation scope is the ranking cohort — the class/arm, subject
   and term combination — inside one transaction with row locks on the affected result set.
4. **Deterministic ties.** Tie behaviour is configuration (GRADING: "Tie behavior") and
   the ordering used to break ties is fully specified, so the same inputs always produce
   the same output. No reliance on database row order.
5. **Ranking may be disabled.** Some schools deliberately do not rank. Disabling is
   first-class, not a UI toggle over a computed value.
6. **Concurrency control.** Publication, amendment and recalculation take `SELECT FOR
   UPDATE` on the result set, so two simultaneous approvals cannot interleave
   (ACID: "Result publication races", "Position calculation inconsistencies").

## 7. Result workflow and publication

State machine (RESULT WORKFLOW), with the exact stages configurable per school:

```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> TeacherSubmitted: submit
    TeacherSubmitted --> Draft: return for correction
    TeacherSubmitted --> HODReview: advance
    HODReview --> TeacherSubmitted: return
    HODReview --> AcademicReview: advance
    AcademicReview --> HODReview: return
    AcademicReview --> Approved: approve
    Approved --> AcademicReview: revoke before publication
    Approved --> Published: publish
    Published --> AmendmentRequested: request amendment
    AmendmentRequested --> AmendmentApproved: authorize
    AmendmentApproved --> Published: publish new version
```

Rules:

- Teacher edit rights end at submission until explicitly returned ("Once submitted,
  teacher edits can be restricted until returned", RESULT WORKFLOW).
- A published result is never mutated in place. "Once published, result cannot be silently
  overwritten. Corrections require amendment workflows" (RESULT WORKFLOW). Amendment
  creates version N+1; version N remains readable with its own audit trail (PD-009).
- Which stages exist, and who may act at each, is school configuration. The state machine
  is generic; the stage set is data. This is the workflow-engine seed (WORKFLOW ENGINE).

`ResultPublication` is the reproducibility record. It stores: session, term, class/arm
scope, version number, published-by, published-at, references to the exact
`AssessmentScheme` version and `GradeScale` version used, a serialized snapshot of the
configuration inputs, and a content hash over the canonical serialization of published
figures.

"Published result must retain sufficient configuration/input snapshot/version references
to reproduce what was originally published" (RESULT INTEGRITY). The content hash provides
tamper evidence: a stored artifact can be re-derived and compared. It is explicitly not
an access control — "Never pretend hashing replaces authorization" (RESULT INTEGRITY).

## 8. Attendance

`AttendanceRecord` links enrollment, date, optional period, and a school-configured state.
Present, absent, late and excused are seeded defaults, not an enum in code
("School-configurable states if required", ATTENDANCE).

Staff attendance is a parallel record against `StaffProfile`. Aggregations feed the owner
dashboard. Absence emits `attendance.absent`, which the notification layer may turn into a
guardian alert subject to that guardian's contact permissions and preferences.

## 9. Finance

Two financial domains that must never mix: school fees collected from parents, and the
platform's SaaS subscription revenue. "Do not mix school SaaS subscription money with
parent school-fee money" (SUBSCRIPTIONS, PD-021). School fees live in `domains/finance`
under the tenant boundary; SaaS billing lives in `control_plane/subscriptions`. Separate
tables, separate services, separate reporting, separate providers and separate
reconciliation.

| Entity | Notes |
|---|---|
| `FeeType` | School-defined category |
| `FeeStructure` / `FeeStructureLine` | Amounts by class, session, term; versioned |
| `Invoice` / `InvoiceLine` | Issued to a student for a period; immutable once issued |
| `Payment` | Money received; provider reference; verification state |
| `Receipt` | Branded artifact for a verified payment |
| `Discount` / `Scholarship` / `SiblingDiscount` | Applied as explicit invoice lines, never by silently editing amounts |
| `PaymentPlan` / `Installment` | Scheduled expectations |
| `Expense` | Category, amount, date, payee, documents, creator, approver, status |
| `ExpenseCategory` | School-configured |
| `ApprovalRequest` | Generic threshold-based approval |
| `Budget` / `BudgetLine` | Future; period, planned, actual, variance |
| `LedgerEntry` | Append-only financial event log |

Integrity rules:

- **No destructive deletion.** Void and reversal only ("Important financial records should
  use void/reversal rather than destructive deletion", EXPENSES). Foreign keys use
  `PROTECT`.
- **Balances are derived.** Outstanding balance is computed from invoices, verified
  payments, discounts and reversals. A cached balance column is permitted only as a
  materialization refreshed inside the same transaction that writes ledger entries.
- **Payment verification is server-side and idempotent.** A payment becomes verified only
  after provider verification and signed-webhook confirmation, validating amount,
  currency, reference and target invoice. Webhook handling is idempotent on provider event
  id with a unique constraint, so replay cannot double-credit
  (FINANCE, FINANCIAL SECURITY). "Payment webhook cannot double-credit" is a required test.
- **Expenses are categorized by purpose, never allocated to classes.** "Expenses are NOT
  artificially assigned to classes" (SCHOOL OWNER, PD-012). Revenue may be analyzed by
  class and student; expenses may not.
- **Concurrency.** Payment application and approval transitions lock the invoice row
  (ACID: "Duplicate payments", "Incorrect balances", "Double approvals").

## 10. Communication and the tagging rule

The spec flags one requirement as "VERY IMPORTANT SPECIAL REQUIREMENT" and states it twice:
tagging a third party into a private conversation must not expose the whole conversation.

Naive designs fail this. If access is `Conversation.participants`, adding Staff C grants C
the entire history. If access is filtered in the client, the API still returns it.

Model that satisfies it:

| Entity | Notes |
|---|---|
| `Conversation` | Container with original participants |
| `Message` | Belongs to conversation; author; body; attachments; ordered |
| `MessageShare` | Explicit grant of one message, or a bounded contiguous message range, to one recipient, with actor, reason, timestamp |
| `ShareThread` | Replies authored in the shared context; visible to share participants and the sharer, not to the untouched original conversation |

Access rule, evaluated server-side per message:

```text
readable(user, message) :=
    user is a participant of message.conversation
    OR exists MessageShare(message OR range containing message, recipient=user)
    OR message belongs to a ShareThread the user participates in
```

```mermaid
graph TB
    subgraph "Private conversation A ↔ B"
        M1["msg 1"]
        M2["msg 2"]
        M3["msg 3 — C tagged here"]
        M4["msg 4"]
    end
    subgraph "Shared context"
        S["MessageShare: msg 3 → C"]
        R1["C's reply"]
        R2["A's reply in shared context"]
    end
    M3 --> S
    S --> R1
    R1 --> R2

    C["Staff C"] -.->|"can read"| M3
    C -.->|"can read"| R1
    C -.->|"can read"| R2
    C -.->|"DENIED"| M1
    C -.->|"DENIED"| M2
    C -.->|"DENIED"| M4
```

"Enforce at database/API authorization level. Do not merely hide historical messages in
frontend" (MESSAGING). The queryset for a tagged user is built from the share grant, so
unshared messages are not fetched at all. Required test: "Tagged staff cannot read
unrelated conversation history" (TESTING).

Parent channels are separate from staff-to-staff conversations. A parent may reach staff
connected to their child plus school-enabled roles, determined by `GuardianRelationship`,
`ClassTeacherAssignment`, `TeacherAssignment` and school channel configuration
(PARENT COMMUNICATION, PD-015). Staff personal phone numbers are not exposed
("Do not expose staff personal telephone numbers unnecessarily").

## 11. Staff query

"A query is NOT an ordinary chat" (STAFF QUERY SYSTEM). It is a disciplinary or
administrative instrument holding sensitive employee information, so it is a separate
domain with its own permissions and audit stream.

`Query` carries issuer, recipient, subject, body, issued time, response deadline, CC
recipients, attachments and status across: draft, issued, delivered, seen, responded,
under review, closed, escalated, overdue. Deadline countdown, reminders and escalation are
scheduled jobs driven by configuration.

Who may query whom is policy, not hierarchy guessed from titles. "Admin cannot issue query
to owner by default but can issue to permitted subordinate roles. School policy/permission
system remains authoritative."

## 12. Examination and CBT

Delivery-time authorization is the whole design. Before any question reaches a client, the
server verifies: authenticated user, correct tenant, correct exam, correct candidate,
enrollment and eligibility, exam open by server clock, attempt permitted, and that
specific question permitted (EXAM/CBT SECURITY).

| Entity | Notes |
|---|---|
| `Exam` | Subject, class scope, session, term, window, duration, delivery settings |
| `ExamQuestionSelection` | Pool references and randomization rules; the plan, not the payload |
| `Candidate` | Eligible enrollment for an exam |
| `Attempt` | One candidate's sitting; server-authoritative start time, state, reconnection count |
| `AttemptQuestion` | Materialized per-attempt question order, generated at start |
| `AttemptResponse` | Candidate answer, server receipt time, revision trail |
| `AttemptEvent` | Append-only audit of start, delivery, answer, reconnect, submit |

Absolute rule: "NEVER SEND FUTURE/HIDDEN QUESTIONS TO CLIENT EARLY" (capitalized in the
spec) and "Hidden HTML/CSS/JavaScript is not exam security" (PD-020). The API returns only
the question or page the server currently permits. There is no bulk endpoint that returns
an exam's full question set to a candidate.

Timing is server-derived. The client displays a countdown for usability; the server
recomputes remaining time from `Attempt.started_at` on every request and rejects late
submissions. A manipulated client clock changes nothing.

Marking: objective marking is automatic against stored correct answers, which are never
serialized to a candidate. Theory marking is a human workflow feeding `Score`, joining the
same result pipeline (§6).

Invasive proctoring is not built by default (EXAM/CBT SECURITY).

## 13. Question Vault and import

Questions are confidential examination content. The Vault is the canonical store; import
is a pipeline that ends in human approval, never in automatic availability.

| Entity | Notes |
|---|---|
| `Question` | Canonical structured content, type, marks, subject, topic, difficulty, tags, status |
| `QuestionOption` | Option content and correctness flag; correctness never leaves the server for a candidate |
| `QuestionAsset` | Images and diagrams in private storage |
| `QuestionPool` | Named grouping for selection and randomization |
| `QuestionVersion` | Immutable prior content |
| `ImportBatch` | Uploaded document, hash, uploader, school, timestamp, parser version, template version, status |
| `ImportedQuestionDraft` | Extracted candidate content, warnings, confidence, review state |

Canonical content is structured, not rendered HTML. "Do not store only rendered HTML as
the authoritative source if a structured/canonical representation is required for
long-term portability" (QUESTION RENDERING). Mathematical content is stored in a
sanitized canonical form (MathML and/or LaTeX per ADR-0010) so that the same content
renders identically in the editor, CBT delivery, teacher review and printed papers.

Pipeline (PART 4, QUESTION IMPORT WORKFLOW):

```mermaid
graph LR
    U["Upload"] --> V["Validate type, size, MIME, content"]
    V --> Q["Quarantine in private storage"]
    Q --> M["Malware and file analysis"]
    M --> P["Parse in isolated worker"]
    P --> E["Extract structure, math, assets"]
    E --> D["Detect questions, options, answers"]
    D --> PR["Import preview with warnings and confidence"]
    PR --> TR["Teacher review and correction"]
    TR --> A["Explicit approval"]
    A --> VA["Question Vault"]
```

"No imported question becomes examination-ready solely because parsing succeeded"
(PART 4). Parsing never executes macros or active content. Parsing runs in an isolated
worker with no outbound network access (`07-BACKGROUND-JOBS.md` §7). Confidential content
is not sent to third-party AI or OCR services without an explicitly approved
data-processing policy (PART 4 SECURITY).

Import provenance is retained for troubleshooting when parser behaviour changes: original
document, hash, uploader, school, timestamp, parser version, template version, extraction
metadata, status, and confirming user and time (IMPORT VERSIONING).

## 14. Cross-cutting model conventions

| Convention | Rule |
|---|---|
| Tenant key | Every tenant-owned table has non-null `school_id` with a tenant-leading composite index |
| Primary keys | UUIDv7 for tenant data; hardening only, never authorization |
| Soft deletion | Academic and financial records use status or void, never row deletion; `PROTECT` on foreign keys |
| Timestamps | `created_at`, `updated_at` in UTC; business dates carry explicit school timezone semantics |
| Actor attribution | Any consequential row records the acting principal |
| Money | Integer minor units plus currency code |
| Configuration snapshots | Published artifacts embed the versioned configuration used |
| Custom fields | Controlled, typed, validated, permissioned; not an unbounded JSON dumping ground |
| Restriction | Every person entity carries `restriction_state`; erasure is restriction plus tombstoning, never deletion (ADR-0017) |

## 15. Future modules: reserved shape

Not built in V1, but their ownership is fixed now so they can be added without
restructuring:

| Module | Owns | Depends on |
|---|---|---|
| Library | Book, Copy, Loan, Fine | enrollment, finance |
| Inventory | Asset, Consumable, Stock, Location, Assignment | finance |
| Transport | Vehicle, Route, Stop, Driver, Assignment | enrollment, notifications |
| Pickup | AuthorizedPerson, PickupEvent, verification | enrollment, audit |
| Health | Allergy, MedicalNote, ClinicVisit — restricted, separately permissioned | enrollment |
| Safeguarding | Incident, restricted access, own audit stream | enrollment |
| HR | Documents, qualifications, contracts, leave, reviews | staff, workflow |
| Timetable | Period, Slot, Room, conflict detection | academics |
| Form builder | FormDefinition, FormResponse | configuration |
| Workflow engine | Generalization of result, expense, query and admission workflows | events, audit |
| Credentials | Verifiable credential issuance and public verification | documents, results |

Health and safeguarding are deliberately isolated. Their sensitivity means the general
model must not offer a convenient free-text field where such data would otherwise be
dumped (SAFEGUARDING). The access model is decided: restricted category, no standing access in
any shipped role template, and three named exceptional-access classes with per-class notification
policy (PD-032, PD-034, ADR-0018, ADR-0019). The tables are shaped in
`../database/ERD.md` §14 even though the modules ship after V1, because retrofitting isolation onto
an existing student record is how this data ends up in the wrong column.

## 16. Testing obligations

The invariants in this document are model-level, so they are provable without a running request. Each
row names the property, not the code that happens to implement it, so the test survives refactoring.

| Test | Asserts |
|---|---|
| Enrollment history | Promotion creates a new `ENROLLMENT` row and leaves prior rows byte-identical. "Do NOT simply overwrite a student's class each year" (§4) |
| Configuration versioning | Editing an assessment scheme does not alter any already-published result (§5, §7) |
| Result derivation | Two runs of the results engine over identical inputs produce identical output, including position (§6) |
| Publication reproducibility | A published artifact re-derives from its own embedded configuration snapshot after the live configuration has changed (§7, ADR-0009) |
| Rank is derived | No model field, serializer field or service argument accepts a position value (§6, ADR-0008) |
| Weight reconciliation | A scheme whose component weights do not reconcile is refused at the database level, not only in `clean()` (§5) |
| Attendance immutability of history | Correcting an attendance record preserves the prior value and its actor (§8) |
| Expense categorization | No expense model accepts a class or arm allocation (§9, PD-012) |
| Tagging scope | A tagged staff member resolves exactly the shared message context and no sibling messages in the same conversation (§10, PD-014) |
| Query routing | A query respects the school's configured policy, including the admin-to-owner default denial (§11) |
| Question delivery | No serializer can emit a question whose window has not opened, including as a nested or prefetched relation (§12, ADR-0011) |
| Import review gate | A question imported from a document cannot enter approved state without a recorded human review (§13, PD-018) |
| No free-text safeguarding sink | No general model exposes an unbounded text field on a person record where restricted content could be written (§15, ADR-0018) |
| Restriction excludes | A restricted person is absent from every list, search, export and analytics path in every domain (§14, ADR-0017) |

The publication reproducibility test is the one that catches the largest class of error: it fails if
any calculation reads live configuration instead of the snapshot, which is the single most likely way
for a historical report card to silently change.

