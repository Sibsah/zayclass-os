# Permission Test Register

Status: Proposed — no test in this register exists yet
Traces to: MASTER_PRODUCT_SPEC.md — CRITICAL SECURITY PRINCIPLE, IDENTITY AND ROLES, TESTING,
CONSULTANTS, SCHOOL OWNER, VERY IMPORTANT SPECIAL REQUIREMENT
Governed by: `TEST_STRATEGY.md`
Sources consolidated: `../architecture/05-AUTHORIZATION.md` §12, `../architecture/04-AUTHENTICATION.md`
§11, `../security/PERMISSION-MATRIX.md` §15, ADR-0013, ADR-0016, ADR-0018, ADR-0019 Verification

## 1. Scope of this register

Intra-tenant authorization: given a principal inside one school, what may it do. The school boundary
itself is `TENANT_ISOLATION_TEST_REGISTER.md`, and the split is deliberate — a teacher reading a
colleague's class is an authorization defect, a teacher reading another school's class is an isolation
defect, and a test that conflates them proves neither.

The controlling principle is CRITICAL SECURITY PRINCIPLE: "A frontend-hidden button is NEVER an
authorization control." Every row here is asserted against the server, through the real request path,
with the real policy layer. `TEST_STRATEGY.md` §9 forbids mocking the policy layer to test an endpoint,
because that proves the endpoint calls a mock.

## 2. The seven layers

`../architecture/05-AUTHORIZATION.md` §2 defines an ordered gate. Each layer needs its own denial test,
because a request denied at layer 2 tells you nothing about whether layers 5 and 6 exist at all.

| ID | Obligation | Source | Category | Gate |
|---|---|---|---|---|
| PRM-001 | An unauthenticated request to every state-changing endpoint is refused | Layer 1, CRITICAL SECURITY PRINCIPLE | PRM | Merge |
| PRM-002 | A principal with no relevant role assignment is refused even holding the permission by another route | Layer 3 | PRM | Merge |
| PRM-003 | A principal lacking the required codename is refused, and the codename checked is the one the registry declares | Layer 4, ADR-0013 | PRM | Merge |
| PRM-004 | A principal holding the permission outside the object's scope is refused | ADR-0028; Layer 5, TESTING | PRM | Merge |
| PRM-005 | A principal holding the permission in scope but lacking a relationship to the specific object is refused | Layer 6, TESTING, A-08 | PRM | Merge |
| PRM-006 | An operation illegal in the current workflow state is refused even with permission and scope | Layer 7 | PRM | Merge |
| PRM-007 | A cross-tenant or unrelated object returns not-found; a permission failure on a visible object returns forbidden | `../architecture/05-AUTHORIZATION.md` §2 | PRM | Merge |
| PRM-008 | Every state-changing service function passes through the policy layer; none authorizes inline | `../architecture/05-AUTHORIZATION.md` §2, §11 | ARC | Merge |

`PRM-008` is a structural test rather than a behavioural one, and it is the one that keeps the other
seven meaningful. A service that authorizes inline will be correct on the day it is written and will drift
the first time someone adds a second entry point.

`PRM-007` deserves its distinction. Not-found where existence is secret, forbidden where it is not. Both
are correct in their place and using one everywhere is a defect: uniform forbidden leaks existence,
uniform not-found makes legitimate permission errors undebuggable.

## 3. Registry and role integrity

| ID | Obligation | Source | Category | Gate |
|---|---|---|---|---|
| PRM-009 | No comparison against a role name anywhere in the codebase | ADR-0013, `../architecture/05-AUTHORIZATION.md` §4, `../security/PERMISSION-MATRIX.md` §15 | ARC | Merge |
| PRM-010 | Every permission referenced in a policy exists in the registry, and every registered permission is enforced somewhere | ADR-0013, `../security/PERMISSION-MATRIX.md` §15 | ARC | Merge |
| PRM-011 | Shipped role templates match `../security/PERMISSION-MATRIX.md` exactly, cell for cell | ADR-0013, `../security/PERMISSION-MATRIX.md` §15 | PRM | Merge |
| PRM-012 | Renaming a role changes no access | ADR-0013, `../architecture/05-AUTHORIZATION.md` §4 | PRM | Merge |
| PRM-013 | A blank cell in the matrix is a server-side denial, asserted per permission per role template | CRITICAL SECURITY PRINCIPLE, `../security/PERMISSION-MATRIX.md` §1 | PRM | Merge |
| PRM-014 | A role assignment carrying a scope confines every permission in the bundle to that scope | ADR-0028; `../architecture/05-AUTHORIZATION.md` §4, §5 | PRM | Merge |
| PRM-015 | No principal can grant a permission they do not hold, or outside their own scope | ADR-0013, A-16 | PRM | Merge |

`PRM-011` is what makes the permission matrix a control rather than a description. Without it the
document is a statement of intent that diverges from the seed data at the first edit, and every reviewer
who trusts it is misled. `../security/PERMISSION-MATRIX.md` §15 states this directly: drift between the document and
the running system is itself a security defect.

`PRM-010` tests both directions on purpose. An unregistered permission is a hole; a registered permission
enforced nowhere is worse than a hole, because it appears in the school's permission UI and creates
false assurance that something is protected.

## 4. List and detail parity

| ID | Obligation | Source | Category | Gate |
|---|---|---|---|---|
| PRM-016 | For every collection endpoint, the filter admits exactly the objects the detail endpoint would allow | ADR-0013, `../architecture/05-AUTHORIZATION.md` §12, `../security/PERMISSION-MATRIX.md` §15 | PRM | Merge |
| PRM-017 | No collection endpoint returns an object whose detail route would deny, including through nested serializers and prefetched relations | `../architecture/05-AUTHORIZATION.md` §12, `../architecture/02-DOMAIN-MODEL.md` §16 | PRM | Merge |
| PRM-018 | Count, aggregate and existence endpoints obey the same policy as the collection they summarise | `../architecture/05-AUTHORIZATION.md` §12 | PRM | Merge |

`PRM-018` covers the leak that survives every other test in this section. A count endpoint that returns
"3 outstanding invoices" for a school the caller cannot read has disclosed the data that mattered, and
no object was ever serialized.

## 5. The cases the spec names

TESTING enumerates twelve. All twelve appear here as authorization obligations, and the integrity half of
each — whether the record itself can be altered — is in `INTEGRITY_TEST_REGISTER.md`.

| ID | Obligation | Source | Category | Gate |
|---|---|---|---|---|
| PRM-019 | Parent A cannot access another parent's child, by id enumeration or by any relationship path | TESTING, A-08 | PRM | Merge |
| PRM-020 | A teacher cannot enter or edit scores for an unassigned subject, class or arm | TESTING, A-07 | PRM | Merge |
| PRM-021 | A student cannot write any score, including their own | A-04 | PRM | Merge |
| PRM-022 | A disabled consultant scope is refused on list and on detail | TESTING, CONSULTANTS, A-13 | PRM | Merge |
| PRM-023 | A consultant scope past its end date is refused, and revocation takes effect immediately | CONSULTANTS, A-13 | PRM | Merge |
| PRM-024 | Unauthorized users cannot alter results at any workflow stage | TESTING, A-05 | PRM | Merge |
| PRM-025 | Questions cannot be retrieved before the permitted window, for every role including the owner | TESTING, ADR-0011, A-01 | PRM | Merge |
| PRM-026 | Query issuance respects the school's configured policy, including the admin-to-owner default denial | TESTING, `../architecture/02-DOMAIN-MODEL.md` §11 | PRM | Merge |
| PRM-027 | A tagged staff member resolves exactly the shared message context and no sibling messages in the same conversation | TESTING, VERY IMPORTANT SPECIAL REQUIREMENT, A-12 | PRM | Merge |
| PRM-028 | Thread access is not implied by a per-message share grant, including through search and through notification payloads | VERY IMPORTANT SPECIAL REQUIREMENT, A-12 | PRM | Merge |
| PRM-029 | Export requires its permission, is rate-limited, requires step-up, and is audited | A-14, `../architecture/10-AUDIT.md` §10 | PRM | Merge |

`PRM-027` and `PRM-028` are separated because the spec singles this out as a special requirement. The
natural implementation grants thread access on share, which is wrong: a staff member tagged on one
message about one student must not thereby read the rest of a private conversation between two other
people.

## 6. Restricted categories and exceptional access

The most heavily gated area in the system, and the one where a test suite that only checks the happy path
is actively dangerous.

| ID | Obligation | Source | Category | Gate |
|---|---|---|---|---|
| PRM-030 | No shipped role template holds standing safeguarding or health access, including `OWN`, `DIR` and `PRI` | PD-032, PD-033, ADR-0018, `../security/PERMISSION-MATRIX.md` §13 | PRM | Merge |
| PRM-031 | Owner, director and principal templates are refused restricted content without exceptional access | ADR-0018 | PRM | Merge |
| PRM-032 | Exceptional access without a typed reason, without step-up, or with no expiry cannot be created | ADR-0018, ADR-0019 | PRM | Merge |
| PRM-033 | Exceptional access scope is a single subject; it does not open the category | ADR-0018 | PRM | Merge |
| PRM-034 | `access_class` is derived server-side from standing permissions and category; a submitted class is ignored | ADR-0019 §4 | PRM | Merge |
| PRM-035 | A designated health lead's routine read is Class C: no alert, no security event, still audited at read level | ADR-0019 §1, A-33 | PRM | Merge |
| PRM-036 | Class B is obtainable with reason, step-up and single-subject scope, and unobtainable lacking any one of them | ADR-0019 §2 | PRM | Merge |
| PRM-037 | A Class B grant yields no safeguarding content and does not reveal that a safeguarding record exists | ADR-0019 §2 | PRM | Merge |
| PRM-038 | A Class B grant expires within the platform maximum and cannot be extended past a bounded reissue count without escalation | ADR-0019 §2 | PRM | Merge |
| PRM-039 | A Class A grant requires the strongest available step-up | ADR-0019 §3 | PRM | Merge |
| PRM-040 | A staff member named in a concern cannot read it, cannot see it exists, and cannot invoke Class A against it, even holding a designated role | ADR-0018 §7, ADR-0019 §3, A-31 | PRM | Merge |
| PRM-041 | The subject-of-concern exclusion is evaluated before the reason field is accepted | ADR-0019 §3 | PRM | Merge |
| PRM-042 | Restricted content is absent from search, list, export, analytics and notification payloads | ADR-0018 §8, A-36 | PRM | Merge |
| PRM-043 | Every restricted read produces an audit event distinguishing standing from exceptional access | ADR-0018 §9, A-32 | PRM | Merge |
| PRM-044 | Guardian access to a child's health record is grantable; guardian access to safeguarding is not granted by default | ADR-0018, `../security/PERMISSION-MATRIX.md` §13 | PRM | Merge |
| PRM-045 | No general model exposes an unbounded text field on a person record where restricted content could be written | ADR-0018 §10, A-39, `../architecture/02-DOMAIN-MODEL.md` §16 | ARC | Merge |

`PRM-041` is a subtle one worth stating separately from `PRM-040`. If the exclusion is checked after the
reason is recorded, the attempt itself becomes an oracle: a staff member learns a concern exists about
them by observing which of two error paths fires.

`PRM-035` exists because the review that produced PD-034 identified the opposite failure. If routine
nursing work raises safeguarding-grade alerts, the alerts become noise and the real one is ignored. Class
C raising no alert is a security property, not a relaxation.

## 7. Owner and platform boundaries

| ID | Obligation | Source | Category | Gate |
|---|---|---|---|---|
| PRM-046 | The owner is refused private message content, restricted records and result alteration | PD-033, `../architecture/05-AUTHORIZATION.md` §8 | PRM | Merge |
| PRM-047 | A tenant user cannot become a platform administrator by any attribute change | PLATFORM SECURITY TEST, ADR-0016 | PRM | Merge |
| PRM-048 | No tenant role template references a `platform.*` permission | ADR-0016 | ARC | Merge |
| PRM-049 | `is_superuser` is consulted in no authorization decision | ADR-0016 | ARC | Merge |
| PRM-050 | A support grant without a reason, without MFA, or without an expiry cannot be created | ADR-0016 | PRM | Merge |
| PRM-051 | Restricted sensitive actions are refused under a support grant even for the highest platform authority | ADR-0016, A-18 | PRM | Merge |
| PRM-052 | Safeguarding and health content is unreachable under any support grant | ADR-0016 §8, ADR-0018 §6, A-18 | PRM | Merge |
| PRM-053 | Impersonation requires a live grant, is visibly indicated throughout, and is fully audited | `../architecture/04-AUTHENTICATION.md` §11, ADR-0016 | PRM | Merge |
| PRM-054 | The affected school can see that platform access occurred | ADR-0016 | ITG | Merge |
| PRM-055 | Billing and subscription platform permissions grant no tenant data access | `../architecture/11-SUBSCRIPTIONS.md` §10 | PRM | Merge |

### 7.1 Identity-plane separation at the employment record

`PRM-047` asserts that no attribute change promotes a tenant user. These four rows close the adjacent
route: the **employment record**. `StaffProfile` is the only entity in the model that ties a person to a
school as a worker rather than as a subject of records, which makes it the natural place for a
tenant-to-platform link to be introduced by accident. `../architecture/02-DOMAIN-MODEL.md` §4 previously
described it as "linked to a platform user"; the wording was corrected, and these rows exist so the
corrected reading is enforced rather than merely written down.

| ID | Obligation | Source | Category | Gate |
|---|---|---|---|---|
| PRM-066 | Tenant staff acquire no `platform.*` permission through `StaffProfile`. Creating, updating or department-reassigning a `StaffProfile` changes no platform authority, and the resolved permission set of its `User` contains no `platform.*` codename | ADR-0016 §1, §2, `../architecture/02-DOMAIN-MODEL.md` §4, PLATFORM SECURITY TEST | PRM | Merge |
| PRM-067 | A platform principal is not a tenant staff principal. Holding any `platform.*` permission, with or without a live `SupportAccessGrant`, yields no `SchoolMembership`, no `StaffProfile`, no role assignment and no staff-scoped permission in any school | ADR-0016 §4, §5, `../architecture/03-TENANCY.md` §10 | PRM | Merge |
| PRM-068 | `StaffProfile` cannot reference a control-plane principal. Its `user_id` must resolve to a `User` with a staff `SchoolMembership` in the same `school_id`; a `User` whose only principal status is platform is refused at the service layer and by a database constraint, and no `StaffProfile` column references a control-plane table | ADR-0016 §1, ADR-0016 §10, `../database/ERD.md` §3 | PRM | Merge |
| PRM-069 | Identity reuse does not collapse the planes. One account cannot hold both platform authority and a tenant staff role: the attempt is refused at both entry points — granting a `platform.*` permission to a `User` holding any staff `SchoolMembership`, and creating a staff `SchoolMembership` or `StaffProfile` for a `User` holding platform authority. Where two accounts legitimately belong to one human, neither account's permission resolution consults the other | ADR-0016 §1, §10, Consequences; `../architecture/04-AUTHENTICATION.md` §2; `PRM-061` | PRM | Merge |

`PRM-069` encodes a consequence ADR-0016 states and no other row tests: "Platform staff cannot also hold
tenant roles on the same account, so an operator who is genuinely also a school user needs two accounts."
That is a real constraint with a real cost, and it is the kind of inconvenience that gets quietly relaxed
during implementation by someone adding a staff membership to their own operator account for convenience.
`PRM-061` already forbids a *session* crossing planes; `PRM-069` forbids the *account* holding both, which
is a different code path and would otherwise be untested. Both directions must be asserted, because
whichever one is implemented first tends to be the only one implemented.

`C-16` — the structural question these four rows were written to survive — is now **resolved**
(`../architecture/13-CONTRADICTIONS-AND-ASSUMPTIONS.md` §4). ADR-0016 §1 and
`../architecture/04-AUTHENTICATION.md` §2 both required a separate principal type; `../database/ERD.md` §1
had carried `USER.is_platform_principal`, the discriminator ADR-0016 explicitly rejected. The ERD was
corrected, the ADR was not amended, and `../database/ERD.md` §1.1 now defines a separate
`PLATFORM_PRINCIPAL` entity. Two consequences for this register: `PRM-068`'s database-constraint clause has
a concrete target — the composite foreign key into `SCHOOL_MEMBERSHIP (user_id, school_id, person_type)` —
and §7.2 below adds the schema-level assertions the resolution makes possible.

These four rows remain written against observable behaviour rather than representation. That was defensive
drafting while `C-16` was open, and it is still the right shape: behaviour is what a caller experiences, and
a representation change should not silently invalidate a security obligation.

### 7.2 Schema-level plane separation, after C-16

`C-16` is resolved (`../architecture/13-CONTRADICTIONS-AND-ASSUMPTIONS.md` §4). `USER.is_platform_principal`
is deleted and `../database/ERD.md` §1.1 defines `PLATFORM_PRINCIPAL` as a separate entity. That converts
four claims from prose into schema properties, so they get rows that assert the schema rather than the
behaviour. §7.1 remains behavioural and still holds; these are additional, not replacements.

The distinction is the point of ADR-0016's Alternatives table: a behavioural test proves the current code
path is correct, a schema test proves the wrong code path is not expressible. Only the second survives an
author who has not read the ADR.

| ID | Obligation | Source | Category | Gate |
|---|---|---|---|---|
| PRM-070 | No column on `USER` carries platform status, and no foreign key relates `USER` and `PLATFORM_PRINCIPAL` in either direction. Asserted against the live schema, not the model definitions, so a raw migration cannot introduce one | ADR-0016 §1, Alternatives; `../database/ERD.md` §1.1, §15; C-16 resolution | PRM | Merge |
| PRM-071 | The permission namespaces are disjoint by database constraint: no `PERMISSION.codename` matches `^platform\.`, no `PLATFORM_PERMISSION.codename` fails to, and inserting a violation is refused by the database rather than by application code | ADR-0016 §2, `PRM-048`, `../database/ERD.md` §15 | PRM | Merge |
| PRM-072 | A platform session carries no tenant context. `PLATFORM_SESSION` has no `active_school_id` or equivalent column, and no request authenticated on the platform plane resolves a tenant scope — the tenant context resolver refuses rather than defaulting | ADR-0016 §9, `../architecture/03-TENANCY.md` §10, `PRM-061`, `TEN-030` | PRM | Merge |
| PRM-073 | Platform authority is not expressible as a tenant role. `PLATFORM_ROLE` and `ROLE` are separate tables; `PLATFORM_ROLE_ASSIGNMENT` references `PLATFORM_PRINCIPAL` and has no path to `SCHOOL_MEMBERSHIP`; and a null `ROLE.school_id` denotes a system-supplied tenant template, never platform authority | ADR-0016 §1, §2; `../database/ERD.md` §1.1, §15; `../security/PERMISSION-MATRIX.md` §14 | PRM | Merge |
| PRM-074 | `platform.request_tenant_access_grant` and `platform.approve_tenant_access_grant` cannot be exercised by the same principal on the same grant | `../security/PERMISSION-MATRIX.md` §14, `../architecture/05-AUTHORIZATION.md` §9, `../security/ASSUME-BREACH.md` §11 | PRM | Merge |

`PRM-073` covers a specific near-miss the resolution found. The ERD previously annotated `ROLE.school_id`
as "null means platform template", which placed platform authority one nullable column away from a tenant
role — in the same table the tenant permission resolver reads. Nothing exploited it, because no code
exists, but it is the exact shape of the collapse ADR-0016 rejected the discriminator to avoid. The
annotation is corrected and this row keeps it corrected.

Two static counterparts are in `SECURITY_TEST_REGISTER.md` §8: `ARC-017` and `ARC-018` assert the same
properties against the migration graph at merge time, which catches the regression before a behavioural
test has to.

### 7.3 Initial owner bootstrap and provisioning

ADR-0023 separates four trust events — control-plane provisioning, intended-owner authentication and
invitation verification, tenant membership/authority establishment, and activation-code
redemption/onboarding — and states that no event substitutes for another. These rows carry the
authorization half. The tenant-boundary half is `TEN-038`, and the invitation-credential half is
`SEC-065`.

| ID | Obligation | Source | Category | Gate |
|---|---|---|---|---|
| PRM-075 | Owner authority is established only through an active `SCHOOL_MEMBERSHIP` and a `ROLE_ASSIGNMENT` carrying registered permission codenames. No `is_owner`/`is_admin` flag, Django `is_staff`/`is_superuser`, role-name comparison, activation-code possession, or platform permission confers tenant owner authority | ADR-0023 §4, ADR-0013 | PRM | Merge |
| PRM-076 | Provisioning a school, and any pending owner invitation it creates, does not by itself create usable owner authority. Owner authority becomes exercisable only after the intended recipient authenticates and satisfies the invitation/identity-verification flow, and a `SupportAccessGrant` cannot create a school's first owner | ADR-0023 §2, §3, PD-040 | PRM | Merge |
| PRM-077 | Redeeming a School Activation Code is authorization-neutral: it neither proves human identity nor creates `SCHOOL_MEMBERSHIP`, owner authority, `ROLE_ASSIGNMENT`, or platform standing, and a consumed, expired or revoked code cannot be redeemed again | ADR-0023 §5, PD-043, PD-044 | PRM | Merge |

`PRM-075` and `PRM-076` are distinct: the first forbids a parallel authority representation, the second
forbids provisioning from standing in for the human verification step. Implementing only one leaves the
other reachable, and the reachable one is whichever the first implementation happened to skip.

### 7.4 Role-delegation ceiling and owner governance

ADR-0024 amends ADR-0013's delegation rule from a single permission to a per-permission subset test over a
whole role bundle, and records PD-057's owner-governance constraints: multiple owners, co-owner/ownership
transfer as a distinct governance workflow, and the last-owner invariant. These rows carry those
obligations; the delegation service, the transfer workflow and the delegable-permission metadata do not
exist yet, and this section is a specification rather than a claim of coverage.

| ID | Obligation | Source | Category | Gate |
|---|---|---|---|---|
| PRM-078 | A role may be assigned only when every permission it contains is within the grantor's effective permissions, within the grantor's explicitly delegable permissions, and within the grantor's authorized scope; a role name, shipped template or custom role does not bypass the test, and an Administrator cannot assign the Owner role or a capability reserved to a dedicated governance path | ADR-0024 §1, §2, ADR-0013, PD-057 | PRM | Merge |
| PRM-079 | Creating a co-owner or transferring ownership requires an existing authorized Owner, MFA, fresh step-up, a mandatory reason, the intended incoming Owner's explicit acceptance, and a durable audit event; it is not reachable through ordinary role assignment and is never an unprotected assign-then-remove sequence | ADR-0024 §3, PD-057 | PRM | Merge |
| PRM-080 | Once a school holds an accepted active Owner, no ordinary role-management operation leaves it with zero accepted active Owners; the last active Owner cannot revoke, be removed or be demoted by ordinary admin role management, and a custom role holding `authorization.manage_roles` does not satisfy the invariant | ADR-0024 §4, PD-057 | PRM | Merge |
| PRM-081 | Owner authority from an owner-invitation bootstrap becomes usable only when the whole acceptance transaction commits: valid bootstrap, valid pending invitation, matching recipient binding, completed email verification, authenticated recipient, satisfied MFA and fresh step-up, an active `SCHOOL_MEMBERSHIP` and the owner `ROLE_ASSIGNMENT`. A partial failure leaves no active membership, no owner role assignment and no platform standing, and no authority exists before the commit | ADR-0025 §6, §7, §8, ADR-0023 §4 | PRM | Merge |

## 8. Authentication-adjacent authorization

Session and credential properties that gate authorization decisions. The full authentication register is
in `SECURITY_TEST_REGISTER.md` §5; these are the rows where authentication and authorization meet.

| ID | Obligation | Source | Category | Gate |
|---|---|---|---|---|
| PRM-056 | A sensitive permission cannot be held, or granted, without enrolled MFA | ADR-0013, `../architecture/04-AUTHENTICATION.md` §11, `../security/PERMISSION-MATRIX.md` §15 | PRM | Merge |
| PRM-057 | Every step-up permission's operation is refused without fresh step-up, per its configured maximum age | ADR-0013, `../architecture/04-AUTHENTICATION.md` §11, A-17 | PRM | Merge |
| PRM-058 | Every reason-mandatory operation fails without a recorded reason | `../security/PERMISSION-MATRIX.md` §15, `../architecture/10-AUDIT.md` §10 | PRM | Merge |
| PRM-059 | A revoked session cannot be reused, and a credential change invalidates the others | `../architecture/04-AUTHENTICATION.md` §11 | PRM | Merge |
| PRM-060 | Permission revoked between job enqueue and job execution aborts the job | `../architecture/07-BACKGROUND-JOBS.md` §11 | PRM | Merge |
| PRM-061 | A tenant session cannot authenticate to the platform plane, and the reverse | `../architecture/04-AUTHENTICATION.md` §11, ADR-0016 | PRM | Merge |

`PRM-060` covers the window nothing else does. Authorization checked only at enqueue means a dismissed
member of staff's queued export still runs, which is precisely the moment it should not.

## 9. Entitlement gating

Entitlement is an eighth gate in practice: a school without the module must be refused even where the
permission is held (`../architecture/11-SUBSCRIPTIONS.md` §8).

| ID | Obligation | Source | Category | Gate |
|---|---|---|---|---|
| PRM-062 | A disabled module refuses the operation even when the principal holds the permission | `../architecture/11-SUBSCRIPTIONS.md` §10, `../architecture/05-AUTHORIZATION.md` §12 | PRM | Merge |
| PRM-063 | Re-enabling a module restores prior records intact | `../architecture/11-SUBSCRIPTIONS.md` §10 | ITG | Merge |
| PRM-064 | A platform kill switch overrides all entitlements | `../architecture/11-SUBSCRIPTIONS.md` §10 | PRM | Merge |
| PRM-065 | A suspended school can still request its own data export | `../architecture/11-SUBSCRIPTIONS.md` §10, A-25 | PRM | Merge |

## 10. Parameterization

`PRM-001` to `PRM-007`, `PRM-013` and `PRM-016` are matrix tests, not single cases. They run over the
product of the endpoint registry and the role templates in `../security/PERMISSION-MATRIX.md`, and
`ARC-013` asserts the product is complete. A hand-picked subset is how a gap survives: the endpoint
nobody thought to add is the endpoint nobody authorized.

Expected shape once implemented:

```text
tests/authorization/
├── test_layers.py                 # PRM-001..PRM-008
├── test_registry_integrity.py     # PRM-009..PRM-015
├── test_list_detail_parity.py     # PRM-016..PRM-018
├── test_spec_named_cases.py       # PRM-019..PRM-029
├── test_restricted_access.py      # PRM-030..PRM-045
├── test_platform_boundary.py      # PRM-046..PRM-055, PRM-066..PRM-069
├── test_stepup_and_session.py     # PRM-056..PRM-061
├── test_entitlements.py           # PRM-062..PRM-065
└── matrix/                        # generated parameterization over endpoints x roles
```

## 11. Deliberate omission

There is no test asserting that a UI hides a control. Hiding is a usability property and asserting it
would imply it were a control, which is the exact confusion CRITICAL SECURITY PRINCIPLE forbids. The UI
may hide whatever it likes; the server denies regardless, and only the server is tested here.
