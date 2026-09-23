# Tenant Isolation Test Register

Status: Proposed — no test in this register exists yet
Traces to: MASTER_PRODUCT_SPEC.md — MULTI-TENANCY, TESTING, PLATFORM SECURITY TEST
Governed by: `TEST_STRATEGY.md`
Sources consolidated: `../architecture/03-TENANCY.md` §10, ADR-0003 Verification, ADR-0004
Verification, `../architecture/01-MODULE-BOUNDARIES.md` §14, `../database/ERD.md` §16,
`../security/THREAT-MODEL.md` §9

## 1. Why this register is separate

Tenant isolation is the property whose failure ends the business. A school that sees another school's
students has no remedy and the platform has no defence, so these obligations are held apart from general
authorization tests and gated separately in `CI_GATES.md` §3.

The spec requires two independent layers — application scoping and PostgreSQL RLS
(`../architecture/03-TENANCY.md` §2, ADR-0003). Two layers are worth having only if each one works
alone. `TEN-004` and `TEN-005` are the tests that establish that, and they are the reason this register
exists rather than being folded into `PERMISSION_TEST_REGISTER.md`.

## 2. Reading the table

| Column | Meaning |
|---|---|
| ID | Stable. Never reused, never renumbered |
| Obligation | The property asserted, stated as an outcome rather than as an implementation |
| Source | Requirement, ADR, abuse case or architecture section that demands it |
| Category | Per `TEST_STRATEGY.md` §3 |
| Gate | `Release` blocks a release; `Merge` blocks a pull request; `Launch` blocks production launch |

Every row is `Merge` unless it needs infrastructure a pull request does not have.

## 3. The tenant boundary itself

| ID | Obligation | Source | Category | Gate |
|---|---|---|---|---|
| TEN-001 | An authenticated user of School A receives not-found — never forbidden — for every School B object, exercised per API resource, not once | TESTING, ADR-0003, `../architecture/03-TENANCY.md` §10, A-08 | TEN | Merge |
| TEN-002 | Creating or mutating a row carrying another school's `school_id` fails | ADR-0003, `../architecture/03-TENANCY.md` §4 | TEN | Merge |
| TEN-003 | A query through `objects` with no tenant bound raises rather than returning rows | ADR-0003, `../architecture/03-TENANCY.md` §4 | TEN | Merge |
| TEN-004 | With application scoping deliberately disabled in the harness, RLS alone still returns no cross-tenant rows | ADR-0003, `../architecture/03-TENANCY.md` §10 | TEN | Merge |
| TEN-005 | With RLS disabled in the harness, application scoping alone still blocks cross-tenant rows | `../architecture/03-TENANCY.md` §10 | TEN | Merge |
| TEN-006 | The application role cannot disable RLS, and `rolbypassrls` is false for it | ADR-0003, G-01.2 | TEN | Merge, and CAP at launch |
| TEN-007 | Every model inheriting the tenant base has a non-null tenant foreign key, a tenant-leading composite index, and an RLS policy | ADR-0003, `../database/ERD.md` §16, `../architecture/01-MODULE-BOUNDARIES.md` §14 | ARC | Merge |
| TEN-008 | An insert with no tenant is refused by constraint or RLS, not merely by the ORM | `../architecture/01-MODULE-BOUNDARIES.md` §14 | TEN | Merge |

`TEN-004` and `TEN-005` are the two tests in the entire suite permitted to touch the RLS toggle
(`TEST_STRATEGY.md` §9). `ARC-011` asserts no other test does.

`TEN-001` says not-found deliberately. A forbidden response confirms the object exists, which leaks
across the boundary even when the data does not (`../architecture/03-TENANCY.md` §11).

## 4. Tenant resolution and spoofing

| ID | Obligation | Source | Category | Gate |
|---|---|---|---|---|
| TEN-009 | A tenant identifier in a request body, query parameter or header cannot override the bound tenant | `../architecture/03-TENANCY.md` §5, §10 | TEN | Merge |
| TEN-010 | A host resolving to School A with a session holding membership only at School B is rejected, not reconciled | `../architecture/03-TENANCY.md` §5, §10 | TEN | Merge |
| TEN-011 | School switching rotates the active school explicitly and is audited | `../architecture/03-TENANCY.md` §5 | ITG | Merge |
| TEN-012 | A second request on a reused pooled connection cannot see the previous tenant's rows | `../architecture/03-TENANCY.md` §10 | TEN | Merge |
| TEN-013 | Tenant context is cleared at request end, and a subsequent unbound query raises | `../architecture/03-TENANCY.md` §4 | TEN | Merge |

`TEN-012` is the one that catches a whole class of production-only defect. Connection pooling means the
session GUC carrying the tenant can outlive the request that set it, and a test suite that opens a fresh
connection per test will never see it.

## 5. Every route out of the boundary

Isolation holds only if it holds on every path that emits data. Each row is a route that has leaked in
some other system.

| ID | Obligation | Source | Category | Gate |
|---|---|---|---|---|
| TEN-014 | Bulk exports contain only the bound tenant's rows, and are audited | `../architecture/03-TENANCY.md` §10, A-14 | TEN | Merge |
| TEN-015 | Permission-aware search returns no cross-tenant match, including on an exact name match | SEARCH, `../architecture/03-TENANCY.md` §10 | TEN | Merge |
| TEN-016 | Analytics and aggregate read models are built per school; no global scan is filtered in application code | `../architecture/03-TENANCY.md` §11 | TEN | Merge |
| TEN-017 | Notifications never cross schools | `../architecture/08-NOTIFICATIONS.md` §10 | TEN | Merge |
| TEN-018 | Every cache key is tenant-prefixed | `../architecture/03-TENANCY.md` §11 | ARC | Merge |
| TEN-019 | Object storage keys are tenant-prefixed, and School A cannot mint or fetch School B's object | `../architecture/06-STORAGE.md` §10, ADR-0014 | TEN | Merge |
| TEN-020 | A Celery task without tenant context fails rather than running unscoped | `../architecture/07-BACKGROUND-JOBS.md` §11, `../architecture/03-TENANCY.md` §10 | TEN | Merge |
| TEN-021 | An event consumer binds tenant from the event and cannot cross tenants | `../architecture/09-EVENTS-AND-OUTBOX.md` §10 | TEN | Merge |
| TEN-022 | Structured logs carry tenant id as metadata and no PII in the message body | `../architecture/03-TENANCY.md` §11 | UNT | Merge |
| TEN-023 | Generated documents and report cards resolve assets only within the bound tenant | `../architecture/06-STORAGE.md` §10 | TEN | Merge |
| TEN-024 | A webhook cannot select its tenant from unverified body content | `../architecture/12-INTEGRATIONS-AND-PROVIDERS.md` §11, A-11 | TEN | Merge |

`TEN-016` states the rule the wrong way round on purpose, because the wrong implementation is the natural
one: fetch broadly, filter in Python. That passes a functional test and leaks the moment a filter is
forgotten in one branch.

## 6. Raw SQL and unscoped access

| ID | Obligation | Source | Category | Gate |
|---|---|---|---|---|
| TEN-025 | RLS still applies to raw SQL executed on the application role | ADR-0003, `../architecture/03-TENANCY.md` §11 | TEN | Merge |
| TEN-026 | `all_tenants` is reachable only from `control_plane` and management commands | `../architecture/03-TENANCY.md` §4, §11 | ARC | Merge |
| TEN-027 | Any tenant-data read through `all_tenants` emits an audit event | `../architecture/03-TENANCY.md` §4, `../architecture/10-AUDIT.md` §10 | ITG | Merge |

## 7. The platform boundary

The tenant boundary and the platform boundary are different boundaries, and the second is the one whose
failure is unbounded: it crosses every tenant at once.

| ID | Obligation | Source | Category | Gate |
|---|---|---|---|---|
| TEN-028 | No attribute change on a tenant user grants platform authority | PLATFORM SECURITY TEST, ADR-0016 | TEN | Merge |
| TEN-029 | A platform principal without a live support grant cannot read tenant student, result or exam data | ADR-0016, `../architecture/03-TENANCY.md` §10 | TEN | Merge |
| TEN-030 | Platform access after grant expiry is denied immediately | ADR-0016, `../architecture/03-TENANCY.md` §10 | TEN | Merge |
| TEN-031 | An owner holding roles in two schools cannot read across them, and no aggregate exposes both | PD-033, A-38, ADR-0016 | TEN | Merge |
| TEN-032 | An Organization membership alone yields no access to any school's data, on list and on detail | ADR-0004 | TEN | Merge |
| TEN-033 | Adding a school to an organization grants nobody new access | ADR-0004 | TEN | Merge |
| TEN-034 | Group aggregate reporting includes only permitted schools and labels its coverage | ADR-0004 | ITG | Merge |
| TEN-035 | Granting group access to a school produces an audit record visible to that school | ADR-0004 | ITG | Merge |
| TEN-036 | A tenant cannot read another tenant's or the platform's audit events | `../architecture/10-AUDIT.md` §10, ADR-0007 | TEN | Merge |
| TEN-037 | Redis holds no authorization decision and no database secret; a flushed or hostile Redis fails closed — re-authentication required, no grant inferred — and cache keys remain tenant-prefixed | `../architecture/03-TENANCY.md` §11, `../security/ASSUME-BREACH.md` §6, A-55, TEN-018 | TEN | Merge |
| TEN-038 | A pending owner invitation, and the `SCHOOL_MEMBERSHIP` it activates, are bound to exactly one school. An invitation for one school cannot activate membership or authority in another, and a cross-tenant invitation reference is refused rather than resolved | ADR-0023 §3, `../architecture/03-TENANCY.md` §9 | TEN | Merge |

`TEN-031` and `TEN-032` together encode the decision that group structure is not an access path
(ADR-0004). It is counter-intuitive to an owner and it is the correct default: inheritance by hierarchy
is how one compromised group account becomes twelve compromised schools.

## 8. Per-resource coverage

`TEN-001` and `TEN-002` are not single tests. ADR-0003 requires them "for every API resource", so they
are parameterized over the full resource registry, and `ARC-012` asserts the parameterization is
complete rather than a curated subset that happens to cover the resources someone remembered.

The `Domain` column is the mapping `ARC-012` reads: it names the package under `domains/<domain>/`, and
a domain is objectively present when that package exists (`domains/<domain>/__init__.py`) or when a
migration for it exists under `domains/<domain>/migrations/`. The check is scoped per present domain, so
a row whose domain is not present is a future obligation that owes no evidence yet, and one whose domain
*is* present owes its complete resource list in the change that makes it present. A present domain that
no row here names — or that carries an empty row — is a finding, because a resource this table does not
list is a resource the parameterized pair will not cover.

| Domain | Resources requiring the parameterized pair |
|---|---|
| organization | School, campus, SchoolBrand, OwnerInvitation, OwnerBootstrapSession, OwnerEmailVerification |
| academics | session, term, department, class, arm, Subject, class-subject, teacher assignment |
| enrollment | Student, enrollment, guardian, guardian relationship, promotion record, staff, person document |
| assessment | Assessment, grading scale, assessment scheme, score, score batch |
| results | Result, result version, publication, amendment, broadsheet |
| attendance | attendance state, attendance register, attendance record, attendance correction |
| finance | Fee structure, invoice, invoice line, payment, expense, budget, approval |
| communication | Conversation, message, share grant, announcement, notification |
| staffquery | Query, response, outcome |
| learning | Course, material, assignment, submission |
| examination | Exam, attempt, delivery record, submission |
| questionbank | Question, option, import batch, review record |
| documents | Template, generated document |
| calendar | Event, appointment |
| admissions | Application, decision |
| consent | Consent record |
| analytics | Every read model |
| restricted | Safeguarding concern, health record, restricted attachment, access grant |

The `organization` row lists only that domain's resources. The academic-structure entities `session`,
`term`, `department`, `class` and `arm` belong to `academics`
(`../architecture/01-MODULE-BOUNDARIES.md` §5; `../database/ERD.md` §2), and the staff employment
record (`staff`) belongs to `enrollment` (`../database/ERD.md` §3; `APPLICABILITY.md` §6). Listing
them under their owning domain defers each obligation until that domain is present; it does not remove
it. `role assignment` is not a business-domain resource at all: `ROLE_ASSIGNMENT` is a
`platform_core/authorization` table, tenant-scoped by the membership-subquery RLS policy
(`platform_core/tenancy/migrations/0002_row_level_security.py`), and its cross-tenant write obligation
is `TEN-002` activated by the platform-core schema, exercised by `tests/tenancy/test_rls_postgres.py`.
This registry lists business-domain resources only.

`grading scale` and `assessment scheme` were previously listed on the `academics` row. They are not
academic-structure configuration: `../architecture/01-MODULE-BOUNDARIES.md` §5 and
`../database/ERD.md` §2 place grading and assessment configuration under `assessment` (Prompt 11), and
the academics module implements neither. They are moved to the `assessment` row, which is where their
obligation belongs; nothing is dropped, and both remain future obligations that owe no evidence until
`assessment` is present. `teaching assignment` is named `teacher assignment` here to match the
`TeacherAssignment` model class the parameterized pair exercises; it is the same obligation under the
model's own name.

The restricted row carries an extra condition: cross-tenant isolation must hold *and* the intra-tenant
restricted-category controls must hold. `PRM-030` onward covers the second, and neither substitutes for
the other.

### 8.1 Non-tenant and global models

`ARC-012` enumerates the persistent model classes under each live `domains/<domain>/` and requires each
one to be accounted for. The table above is where a tenant-owned model is accounted for; this table is
where a genuinely non-tenant model is. An entry here is an assertion that the model holds no tenant data
and is shared across tenants, with the reason recorded, so that a reader can disagree with it. Silence is
never an exemption: a model that neither the resource table nor this table names is a finding, because a
model this register cannot classify is treated as tenant-owned until a human states otherwise. "Every
read model" in the `analytics` row is the one wildcard, and it covers every model in that domain.

| Domain | Model | Why it is not tenant-owned |
|---|---|---|
| organization | Organization | The school group above `SCHOOL`. `../database/ERD.md` §1 defines no `school_id` on `ORGANIZATION`, and ADR-0004 makes group membership no access path to any school's data |
| enrollment | RestrictionState | Not a persistent model. It is the `models.TextChoices` enumeration of the shared restriction states used by `Student`, `Guardian` and `StaffProfile`; it has no table, no `school_id` and holds no tenant data |

## 9. What this register does not cover

- **Intra-tenant authorization** — `PERMISSION_TEST_REGISTER.md`. A teacher reading another teacher's
  class within the same school is an authorization failure, not an isolation failure, and conflating the
  two produces tests that assert neither cleanly.
- **Infrastructure capability** — `../deployment/PRODUCTION-READINESS.md` gate G-01. `TEN-006` asserts
  the application cannot bypass RLS; `G-01.2` asserts the deployed database role genuinely cannot. The
  first can pass on a database where the second fails.
- **Restriction and tombstoning** — `INTEGRITY_TEST_REGISTER.md`. Absence because a subject is restricted
  is a different property from absence because the subject belongs to another school.
