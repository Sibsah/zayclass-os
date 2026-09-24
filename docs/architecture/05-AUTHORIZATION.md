# 05 — Authorization Architecture

Status: Proposed
Traces to: MASTER_PRODUCT_SPEC.md — CRITICAL SECURITY PRINCIPLE, IDENTITY AND ROLES, CONSULTANT, RESULT SECURITY, PLATFORM SUPPORT, TESTING

## 1. Requirement

"Every sensitive server operation must validate: Authentication, Tenant, Role, Permission,
Scope, Object authorization, Workflow state, Relevant business invariants"
(CRITICAL SECURITY PRINCIPLE).

"A frontend-hidden button is NEVER an authorization control."

"Do not derive authorization merely from job-title strings. Permissions must support scopes."
(IDENTITY AND ROLES)

"Avoid: Repeating permission logic throughout views" (CORE ENGINEERING REQUIREMENTS).

## 2. Seven layers

The spec's list is implemented as an ordered gate. Every state-changing service function
passes through all applicable layers; failing any one denies the operation.

```mermaid
graph TD
    L1["1. Authentication — is there a valid principal?"]
    L2["2. Tenant — is the object's school the bound tenant?"]
    L3["3. Role — does the principal hold a relevant role assignment?"]
    L4["4. Permission — does the principal hold the required codename?"]
    L5["5. Scope — does the grant cover this class, subject, department, campus?"]
    L6["6. Object — is this specific object within the principal's relationship?"]
    L7["7. Workflow and invariants — is the operation legal in the current state?"]

    L1 --> L2 --> L3 --> L4 --> L5 --> L6 --> L7
    L7 --> ALLOW["Allow, then audit"]
    L1 -.-> DENY["Deny"]
    L2 -.-> DENY
    L3 -.-> DENY
    L4 -.-> DENY
    L5 -.-> DENY
    L6 -.-> DENY
    L7 -.-> DENY
```

Layers 5 and 6 are the ones most often skipped in practice, and they are exactly what
prevent the spec's named failures: a teacher editing an unassigned subject (scope), and a
parent reading another parent's child (object).

Denial responses distinguish two cases deliberately: a cross-tenant or unrelated object
returns not-found so existence is not confirmed; a permission failure on an object the
principal can legitimately see returns forbidden.

## 3. Permission registry

Permissions are declared codenames in a central registry, contributed by each domain
(`domains/<x>/permissions.py`), never invented ad hoc at a call site.

Each entry declares:

| Field | Purpose |
|---|---|
| `codename` | Stable identifier, `domain.action_object`, used in grants and audit |
| `domain` | Owning module |
| `scope_kind` | none, class, arm, subject_offering, department, campus, student, or custom |
| `is_sensitive` | Requires MFA to hold; may require step-up to exercise |
| `requires_step_up` | Maximum step-up age when exercising |
| `description` | Human-readable text shown in the school's permission UI |

Examples drawn directly from IDENTITY AND ROLES:

```text
academics.view_academic_summary          scope: none        sensitive: no
academics.view_student_academics         scope: class       sensitive: no
assessment.enter_scores                  scope: subject_offering
results.approve_results                  scope: class       sensitive: yes
results.publish_results                  scope: class       sensitive: yes  step_up: yes
results.amend_published_result           scope: class       sensitive: yes  step_up: yes
finance.view_financial_summary           scope: none        sensitive: yes
finance.view_financial_details           scope: none        sensitive: yes
finance.create_expense                   scope: none
finance.approve_expense_within_threshold scope: none        sensitive: yes  step_up: threshold-dependent
staffquery.issue_query                   scope: none        sensitive: yes
staffquery.view_disciplinary_query       scope: none        sensitive: yes
communication.contact_parents            scope: class
communication.send_emergency_announcement scope: none       sensitive: yes
reporting.export_records                 scope: none        sensitive: yes  step_up: yes
organization.configure_school            scope: none        sensitive: yes  step_up: yes
```

The full matrix, mapped to role templates, is in `docs/security/PERMISSION-MATRIX.md`.

## 4. Roles as bundles, not as authority

A `Role` is a named bundle of permissions with a school-defined name. Authority comes from
the permissions inside it, never from its name.

Consequences:

- No code branches on `role.name == "Principal"`. An architecture test greps for exactly
  this anti-pattern.
- Role templates ship as seed data covering the sixteen tenant templates in
  `../security/PERMISSION-MATRIX.md` §1, plus the three platform templates in §14. IDENTITY AND
  ROLES lists twenty names: those nineteen templates, and Organization owner, which is a tenant
  role without a short code (`../product/ROLES_AND_PERSONAS.md` §2). Templates exist to make
  onboarding fast; every school may rename, edit, split or create roles
  ("Schools must eventually support custom roles").
- A role assignment may itself carry a scope: "HOD of Sciences" is the HOD role assigned
  with department scope, not a separate role type.

Job titles are display metadata. This is what "Do not derive authorization merely from job-title strings"
means in practice, and it is the difference between a configurable platform and a Nigerian-school-shaped
hard-coding.

Delegation follows the same principle, and ADR-0024 states the ceiling that keeps a role from being a
bypass: an ordinary role or permission may be delegated only when the target permissions are a subset of
both the grantor's effective permissions and the grantor's explicitly delegable permissions, and the
target scope is a subset of the grantor's authorized scope. The test is evaluated for every permission in
a role bundle, and a role name, a shipped template or a custom role never bypasses it. Possessing a
permission is not the same as being allowed to delegate it; capabilities such as creating or transferring
an Owner, `platform.*` authority and standing restricted-category access use their own governance path
instead. Multiple owners are multiple ordinary assignments on one membership, and ADR-0024 records the
last-owner invariant that ordinary role management must not leave a school with zero accepted owners.

## 5. Scopes

A grant without a scope is school-wide. A grant with a scope is bounded.

| `scope_kind` | Bounded by | Typical use |
|---|---|---|
| `none` | Whole school | View school summary |
| `campus` | One campus | Campus administrator |
| `department` | One department | HOD |
| `class` | One class, or class plus arm | Class teacher, form master |
| `subject_offering` | Subject plus class plus arm plus session | Subject teacher score entry |
| `student` | Named students | Guardian, counsellor caseload |
| `custom` | Domain-defined predicate | Consultant scope bundles |

Scope resolution is derived from real relationships, not asserted by the client:

- Teacher score-entry scope comes from `TeacherAssignment` for the current session.
- Class-teacher scope comes from `ClassTeacherAssignment`.
- Guardian scope comes from `GuardianRelationship`.
- HOD scope comes from department assignment.

A teacher whose assignment was revoked loses scope immediately, while the historical record
that they entered a score remains.

### 5.1 Implementation status — scope is not yet enforced at runtime

The kernel does not yet enforce the table above. `load_tenant_permissions` resolves a principal's
permissions to a flat `frozenset[str]` and discards any `scope_ref`, so a principal holding a
`class`-scoped codename currently exercises it school-wide. This is a platform-wide gap, not an
attendance one, and it is decided rather than ambiguous: ADR-0028 defines scope-bound grants, and
PD-071 records runtime scope enforcement as the next authorization slice and a pre-pilot gate.

Consequences an implementer must not paper over:

- Holding a scoped permission is, until ADR-0028 is implemented, equivalent to holding it
  school-wide. A service may enforce the object-level checks it can (tenant, object liveness,
  enrollment), but it must not claim scope filtering it does not perform.
- A generic Teacher responsibility must not become school-wide authority merely because the kernel
  is flat; no code may derive authority from a job title.
- No document, comment or test may describe scope enforcement as delivered while §5.1 holds.

## 6. Policy objects

Each domain owns policies in `policies.py`. A policy is a function of principal, action and
object returning allow or deny with a reason.

```text
results.policies.can_publish(principal, publication_scope) -> Decision
finance.policies.can_approve_expense(principal, expense) -> Decision
communication.policies.can_read_message(principal, message) -> Decision
examination.policies.can_receive_question(principal, attempt, question) -> Decision
```

Rules:

1. Services call policies. Policies are never called only from views, because the same
   service may be reached from an API, a management command or a task.
2. Policies are pure with respect to authorization inputs, so they are unit-testable without
   HTTP.
3. Selectors used for list endpoints apply the same predicate as the policy, so a collection
   endpoint cannot return an object the detail endpoint would refuse. Divergence between list
   filtering and detail authorization is a classic leak; a test asserts parity.
4. The API layer may declare a coarse required permission for early rejection. This is
   defense in depth, and the service remains authoritative.

## 7. Consultant authorization

"Consultant access is entirely configurable by school... Sensitive scopes default
conservatively" (CONSULTANT). "Consultant must not automatically receive access to all school
information" (CONSULTANTS, Part 3). PD-013.

Implementation: a consultant is a membership holding an explicitly enumerated permission set,
with every sensitive scope off by default. The possible scopes named in the spec — academic
summary, detailed academic results, student attendance, staff analytics, financial summary,
financial details, parent communication, staff communication, queries, reports — are
individual grants a school switches on knowingly.

Required test: "Consultant cannot access disabled scope" (TESTING). A consultant granted
academic summary must be refused detailed results, and the refusal must occur server-side on
both list and detail endpoints.

## 8. Owner authorization

The owner gets broad executive visibility (SCHOOL OWNER, PD-011) — but "subject to
system/security rules" (OWNER, Part 3), not unconditionally.

Decided as PD-033 (C-04 resolved). The owner receives broad **read** visibility over academic,
financial, attendance and operational aggregates with drill-down where authorized, and does
**not** by default receive:

- Ability to alter results or bypass the approval workflow
- Access to staff-to-staff private message content
- Access to restricted health or safeguarding records (ADR-0018)
- Ability to weaken audit logging
- Ability to modify platform or legal branding (PRODUCT IDENTITY)

Owners may hold additional permissions if the school grants them explicitly, with two
exceptions that are not grantable at all: platform or legal branding, and standing access to
restricted-category records. Broad visibility is not unlimited authority.

**No cross-tenant owner access in V1** (PD-033). An owner of a multi-school organization holds
authority in each school separately and sees no aggregated cross-school view. Organization
structure is modelled in V1 and exercised in V2
(`../roadmap/V1-V2-FUTURE.md`), so cross-school executive reporting is a V2 feature with its own
authorization design. Until then, owner scope stops at the school boundary, which keeps the
tenant boundary the same for every principal type and avoids a second cross-tenant read path
alongside platform support grants.

The reasoning matters for support: an owner told they have "full visibility" will ask why a
private staff thread is unreadable. The answer is a recorded product decision, not a support
improvisation.

A school may have multiple owners (PD-057). Each is an ordinary tenant principal holding the owner role
through an active `SCHOOL_MEMBERSHIP` and a `ROLE_ASSIGNMENT` of registered codenames; there is no
exactly-one-owner constraint and no owner flag. Creating a co-owner or transferring ownership is a
distinct high-risk governance workflow — an existing authorized owner, MFA, fresh step-up, a mandatory
reason, the incoming owner's explicit acceptance, an audit event and notification — and is never reachable
through ordinary Administrator role assignment or an unprotected assign-then-remove sequence. Once a school
has an accepted active owner, ordinary role management must not leave it with zero accepted owners; the
last active owner cannot revoke, be removed or be demoted by ordinary admin role management unless another
accepted owner exists, and a custom role holding `authorization.manage_roles` is not owner governance
identity. Exceptional recovery when every legitimate owner has lost access is a separate future
high-assurance process, never ordinary support, support impersonation or an activation code (ADR-0024;
ADR-0023 §6).

## 9. Platform support access

The mechanism that makes "platform staff are not omniscient" enforceable (PD-022,
PLATFORM SUPPORT).

```mermaid
sequenceDiagram
    participant S as Platform support user
    participant A as Approver
    participant G as Grant service
    participant T as Tenant plane
    participant AU as Audit

    S->>G: request access, ticket, reason, scopes, duration
    G->>A: approval required
    A->>G: approve
    G->>G: verify MFA and step-up
    G->>T: create time-limited grant
    G->>T: display active-access indicator to tenant
    G->>AU: audit grant creation
    S->>T: access within granted scopes only
    T->>AU: audit every access under the grant
    G->>T: expire grant automatically
    G->>AU: audit expiry
```

Properties:

- Default platform authority is zero tenant data access. Platform permissions cover
  provisioning, subscriptions, feature flags, operational health and aggregate metrics.
- A grant enumerates scopes; it is not an all-access pass.
- Time-limited with automatic expiry; no indefinite grants.
- Requires a reason and normally a ticket reference.
- Tenant-visible while active. Silent access is not permitted.
- Every read and write under the grant is individually audited.
- Highly sensitive actions remain blocked even under a grant: reading exam answer keys during
  a live exam, reading safeguarding records, and altering published results
  ("Restrict highly sensitive actions", PLATFORM SUPPORT).

## 10. Feature flags and entitlements as an authorization input

A permission grant is necessary but not sufficient. If a module is disabled for the school —
by subscription plan or by feature flag — the operation is refused regardless of permission
(FEATURE FLAGS, SUBSCRIPTIONS).

Order of evaluation: entitlement first, then permission. This prevents a confusing state
where a user has permission for a module the school does not have.

Entitlement denial must not become a data-loss event. Disabling a module hides and gates it;
it never deletes the underlying records (`11-SUBSCRIPTIONS.md` §7).

## 11. Anti-patterns explicitly forbidden

| Anti-pattern | Why forbidden |
|---|---|
| Authorization only in the API layer | The service can be reached another way |
| `if request.user.is_staff` as a business gate | Django's flag is not this system's authority model |
| Branching on role name strings | Roles are configurable bundles |
| Client-supplied `school_id` used as the scope | Trivial tenant spoofing |
| Object id as a secret | Non-guessable ids are hardening only |
| List endpoint filtering that differs from detail authorization | Classic enumeration leak |
| Permission checks duplicated inline across views | Spec forbids it; drift guaranteed |
| Superuser bypass in production code paths | Creates an unaudited god mode |
| Disabling a failing authorization test to ship | Explicitly forbidden (AI-GENERATED CODE) |

## 12. Testing obligations

`tests/authorization/` must cover, at minimum, every case the spec names in TESTING:

| Test | Asserts |
|---|---|
| Cross-tenant | School A user cannot reach School B objects |
| Guardian isolation | Parent A cannot access another parent's child |
| Teacher scope | Teacher cannot enter or edit scores for an unassigned subject, class or arm |
| Consultant scope | Disabled consultant scopes are refused on list and detail |
| Result integrity | Unauthorized users cannot alter results |
| Publication immutability | Published result cannot be silently changed |
| Rank immutability | No API path can set a position value |
| Exam timing | Questions cannot be retrieved before the permitted time |
| File access | Signed private URLs expire and are refused after expiry |
| Payment idempotency | Webhook replay cannot double-credit |
| Query permissions | Query issuance respects the school's policy, including admin-to-owner default denial |
| Message sharing | Tagged staff cannot read unrelated conversation history |
| Platform escalation | Tenant user cannot become a platform administrator |
| Support grant | Access denied without a live grant; denied after expiry; audited while active |
| Entitlement gating | Disabled module refuses the operation even with permission held |
| List and detail parity | Every collection endpoint's filter matches its detail policy |
| Step-up | Listed dangerous operations refuse without fresh step-up |
| Owner boundary | Owner is refused private message content, restricted records and result alteration (PD-033) |
| Owner cross-tenant | An owner of two schools cannot read across them, and no aggregate exposes both (PD-033) |
| Restricted category | No role template holds standing safeguarding or health access; exceptional access required, and its class is derived server-side (ADR-0018, ADR-0019 §4) |
| Restriction enforcement | A restricted subject is absent from list, search, export and analytics paths (ADR-0017) |

A permission matrix test iterates every registered permission against every role template and
asserts the outcome matches `docs/security/PERMISSION-MATRIX.md`, so drift between
documentation and behaviour fails CI.
