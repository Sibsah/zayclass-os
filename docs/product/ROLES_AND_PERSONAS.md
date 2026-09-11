# Roles and Personas

Status: Proposed
Authority: subordinate to `../MASTER_PRODUCT_SPEC.md`, `../PRODUCT_DECISIONS.md` and the accepted ADRs
Traces to: MASTER_PRODUCT_SPEC.md — IDENTITY AND ROLES, SCHOOL OWNER, CONSULTANT, PARENT COMMUNICATION,
STAFF QUERY SYSTEM, PLATFORM/PROGRAMMER DASHBOARD, PLATFORM SUPPORT, HEALTH, SAFEGUARDING

## 0. Read this first

A role name confers nothing. Authority comes from the permissions a role contains, and every role
template below is seed data a school may rename, split, merge or replace
(`../security/PERMISSION-MATRIX.md` §1, ADR-0013).

Two consequences that this document exists to prevent people forgetting:

- **No code anywhere compares against a role name.** ADR-0013 forbids it and `PRM-009` is specified to
  fail the build on it. Renaming a role changes no access (`PRM-012`).
- **A blank cell in the permission matrix is a server-side denial**, not an oversight
  (`../security/PERMISSION-MATRIX.md` §1). `PRM-013` asserts it per permission per role template.

The authoritative permission-by-role grid is `../security/PERMISSION-MATRIX.md`, 149 permission
codenames. This document is the personas behind it. Where the two differ, the matrix is correct.

## 1. The two planes

Tenant and platform identities are disjoint. This is the single most load-bearing distinction in the
identity model (ADR-0016 §1).

```mermaid
graph TD
    subgraph TP["Tenant plane"]
        TU["Tenant user, school memberships"]
    end
    subgraph PP["Platform plane"]
        PU["Platform user, platform.* permissions only"]
    end
    PU -. "SupportAccessGrant: named tenant, reason, scope, expiry, MFA, approval, tenant-visible" .-> TU
```

| Rule | Source |
|---|---|
| Neither type can hold the other's permissions; no attribute, group or flag on a tenant user confers platform authority | ADR-0016 §1 |
| Platform permissions are `platform.*` and disjoint from tenant permissions; no tenant role template may reference one | ADR-0016 §2, `PRM-048` |
| `is_superuser` is consulted in no authorization decision | ADR-0016 §3, `PRM-049` |
| No platform permission grants tenant business data access. Not one | `../security/PERMISSION-MATRIX.md` §14 |
| Cross-plane escalation is structurally impossible; no code path promotes a tenant user to a platform user | ADR-0016 §10, `PRM-047` |
| A support grant is the only cross-tenant read path in V1 | ADR-0016 |

The naming inconsistency this section used to flag is settled. `PlatformUser` (ADR-0016 original
wording) and `PlatformPrincipal` (`../architecture/04-AUTHENTICATION.md` §2) named one concept, and
`USER.is_platform_principal` in `../database/ERD.md` §1 named a different and incompatible one — a boolean
on the tenant user row, which ADR-0016 rejected by name. That was `C-16`, and it was resolved during the
Security Phase in favour of the ADR: `../database/ERD.md` §1.1 now defines `PLATFORM_PRINCIPAL` as a
separate entity with its own primary key and no foreign key to `USER` in either direction, and the boolean
is deleted (`../architecture/13-CONTRADICTIONS-AND-ASSUMPTIONS.md` §4). ADR-0016 now records
`PlatformPrincipal` as the canonical architecture name. That is terminology, not a design amendment.

A fourth use of the phrase was worse than inconsistent, and has been corrected at source.
`../architecture/02-DOMAIN-MODEL.md` §4 described `StaffProfile` as "linked to a platform user". A staff
member is a tenant principal; under ADR-0016 §1 a platform user cannot hold tenant permissions at all, so
read literally that sentence attached the employment record of every teacher to the control plane. It was
almost certainly loose prose meaning "a user of the platform", but it sat in the one place where the
ambiguity is load-bearing, and an implementer who read it literally would build the cross-plane link
`PRM-047` exists to forbid. `../architecture/02-DOMAIN-MODEL.md` §4 now states that `StaffProfile` belongs
to a tenant `User` holding a staff `SchoolMembership`, never a `PlatformPrincipal`, and that no
`StaffProfile` column may reference a control-plane principal. `PRM-066` to `PRM-069` in
`../testing/PERMISSION_TEST_REGISTER.md` carry it as test obligations, so the corrected wording is
asserted by the suite rather than resting on prose.

## 2. Tenant role templates

Sixteen codes, from `../security/PERMISSION-MATRIX.md` §1. Responsibilities below are derived from the
matrix's default cells; prohibitions are quoted from their source.

Legend as the matrix defines it: `Y` in template school-wide, `S` in template but scope-bounded, `O` not
in template though commonly enabled, `C` configurable only, blank a real denial. Markers: `[M]` requires
MFA to hold, `[U]` requires step-up to exercise, `[R]` requires a typed reason recorded in audit.

| Code | Role | Core responsibility | Explicit prohibition |
|---|---|---|---|
| `OWN` | School owner / proprietor | Broad executive read across academic, financial, attendance and operational aggregates; school configuration; role administration; budget; above-threshold expense approval | Cannot alter results, read staff-to-staff private message content, read restricted health or safeguarding records, weaken audit logging, or modify platform or legal branding (`../architecture/05-AUTHORIZATION.md` §8, PD-033) |
| `DIR` | Director | Read-only executive visibility plus staff messaging | Holds no `Y` on any state-changing permission |
| `PRI` | Principal / head teacher | The academic and result spine: session and term, classes, subjects, departments, teacher assignment, timetable, schemes, grade scales, the full result workflow through publication and amendment, exam configuration, question approval, official documents | No standing restricted access; refused restricted content without exceptional access; cannot read a concern naming them (ADR-0018 §2, §7) |
| `VP` | Vice principal | Class management, timetable, teacher assignment, result review and return, exam configuration and monitoring, announcements | No `Y` on approve, publish, unpublish or amend |
| `ADM` | School administrator | Identity and access administration, onboarding and school configuration, enrollment lifecycle, audit log access | May not issue a query to the owner by default (STAFF QUERY SYSTEM, `../security/PERMISSION-MATRIX.md` §10); blank on `results.approve_results` |
| `HOD` | Head of department | Department-scoped academic oversight: subjects, teacher assignment, score entry and submission, result review and return, question approval | Scope-bounded to their department |
| `TCH` | Teacher | Score entry for assigned subject offerings, submission of results, attendance marking, course content, assignments, manual marking | Cannot approve — `results.submit_results` and `results.approve_results` are never in the same template (`../security/PERMISSION-MATRIX.md` §6); cannot enter or edit scores outside assignment (`PRM-020`) |
| `BUR` | Bursar / accountant | School-fee finance: fee structures, invoicing, recording and verifying payments, reversal, discounts, expenses, budget, financial export | `finance.pay_own_invoice` never establishes payment truth; recognition is server-side verification and webhook reconciliation only |
| `HR` | HR | Directory, staff attendance, query issuance, view and escalation | — |
| `NAS` | Non-academic staff | Directory view, staff messaging, announcement view, query response, expense creation where enabled | — |
| `CON` | Consultant | Externally engaged reader. Every capability except `audit.view_own_security_events` is `C`: off until the school knowingly enables it | "Consultant must not automatically receive access to all school information" (CONSULTANTS); never expected to respond to staff queries |
| `LIB` | Librarian | Directory and announcement access only until the library module exists | Not given broad student data access as a placeholder (`../security/PERMISSION-MATRIX.md` §13) |
| `NUR` | Nurse | Directory and announcement access only until the health module exists | Whether the nurse role is the designated health lead is undecided (C-02.1) |
| `TRN` | Transport officer | Directory and announcement access only until the transport module exists | As `LIB` |
| `PAR` | Parent / guardian | Own children only: academics, timetable, profile, published results, attendance, course content, submissions, documents, invoices and payment, contact with authorized staff | Cannot reach another parent's child by any path (`PRM-019`); no score, result, enrollment, finance-administration, identity or configuration permission |
| `STU` | Student | Own record: academics, timetable, published results, attendance, course content, assignment submission, exam attempts, own security events | Cannot write any score, including their own (`PRM-021`); cannot retrieve questions before their window (`PRM-025`) |

Three gaps worth naming rather than papering over:

- `LIB`, `NUR` and `TRN` have codes but no columns in the matrix tables §2 to §12. Their template content
  exists as prose only, because their modules are not V1.
- **Organization owner** appears in IDENTITY AND ROLES and is ruled a tenant role rather than a platform
  role (`../security/PERMISSION-MATRIX.md` §14), but has no short code and no column.
- No counsellor role template exists. The word appears only as an optional parent-communication channel
  and as a scope example.

## 3. Platform role templates

Three codes, from `../security/PERMISSION-MATRIX.md` §14.

| Code | Role | Authority |
|---|---|---|
| `PO` | Platform owner | Highest platform authority. Sole holder of `platform.purge_tenant_data`, which is reason-bound and unreachable from suspension |
| `PA` | Platform administrator | Platform administration within `platform.*` only |
| `PS` | Platform support | Support work; tenant data only under an approved `SupportAccessGrant` |

Constraints that apply to all three:

- MFA is mandatory, always, with no exception path (`../architecture/04-AUTHENTICATION.md` §9,
  ADR-0016 §9).
- Request and approval of a support grant are held by different people; self-approval is rejected by the
  service (`../security/PERMISSION-MATRIX.md` §14, `PRM-050`).
- Excluded even under a live grant: result amendment, publication, permission grants, financial
  adjustments, reading exam answer keys during a live exam, and anything in the restricted category
  (ADR-0016 §8, ADR-0018 §6, `PRM-051`, `PRM-052`).
- The affected school can see that platform access occurred (`PRM-054`).
- Platform staff do not also hold tenant roles on the same account (ADR-0016).

The spec's own words on why: "Do NOT make 'programmer' synonymous with 'can secretly read every school's
data'" (PLATFORM/PROGRAMMER DASHBOARD).

## 4. Scope: the layer people forget

A permission answers "may this action ever be performed". A scope answers "over which objects". Layer 5
of the seven (`../architecture/05-AUTHORIZATION.md` §2).

| `scope_kind` | Bounded by |
|---|---|
| `none` | Whole school |
| `campus` | One campus |
| `department` | One department |
| `class` | One class, or class plus arm |
| `subject_offering` | Subject plus class plus arm plus session |
| `student` | Named students |
| `custom` | Domain-defined predicate, used for consultant scope bundles |

Scope is derived from `TeacherAssignment`, `ClassTeacherAssignment`, `GuardianRelationship` and
department assignment. It is never asserted by the client
(`../architecture/05-AUTHORIZATION.md` §5).

A role assignment carrying a scope confines every permission in the bundle to that scope (`PRM-014`), and
no principal can grant a permission they do not hold or grant outside their own scope (`PRM-015`).

Discrepancy to resolve during implementation: §3 of that document lists `arm` as a scope kind, while the
§5 table and `../security/PERMISSION-MATRIX.md` §1 do not. Raise it; do not choose silently.

## 5. Guardians and students

Access derives from relationships, not from role names. `GuardianRelationship` "is the sole basis of
every parent access decision", and a student is a guardian of themselves for scope purposes
(`../security/PERMISSION-MATRIX.md` §4, §5).

| Capability | `PAR` | `STU` |
|---|---|---|
| View own/child academics, timetable, profile, published result, attendance, course content, documents, dashboard | Own children | Self |
| View own invoices | Yes | Yes |
| Pay own invoice | Own children | Self |
| Contact school staff | Own children's authorized staff | Self |
| Submit assignment, take exam | No | Self |
| View own security events | Yes | Yes |

Additional rules: staff personal telephone numbers are not exposed through parent-facing surfaces at all
(`../security/PERMISSION-MATRIX.md` §9). Parent communication reaches the class teacher, permitted
subject teachers, admin and bursar, with further channels configurable (PARENT COMMUNICATION, PD-015).
`examination.take_exam` is "necessary but nowhere near sufficient" — the full per-question check still
runs (ADR-0011).

## 6. Consultants

PD-013: consultant permissions are determined by each school. The implementation is a membership holding
an explicitly enumerated permission set with every sensitive scope off by default
(`../architecture/05-AUTHORIZATION.md` §7).

Ten scopes a school may switch on knowingly (CONSULTANT): academic summary, detailed academic results,
student attendance, staff analytics, financial summary, financial details, parent communication, staff
communication, queries, reports.

Three properties are tested rather than assumed: a disabled scope is refused on both list and detail
(`PRM-022`); a scope past its end date is refused and revocation takes effect immediately (`PRM-023`);
administering consultant scope requires `authorization.manage_consultant_scope` `[M][U][R]`.

Two open items: where the consultant end date is stored is not specified — no consultant entity exists in
`../database/ERD.md`, and the nearest field is `PERMISSION_GRANT.expires_at`, which no document links to
consultant scope. And a consultant working for several schools is C-03, with the interim position that one
identity holds separate, independently scoped grants per school with an explicit school switch and no
cross-school aggregate view.

## 7. Restricted categories: designated roles and the three access classes

Safeguarding and health are an isolated restricted category. No shipped role template holds standing
access, including `OWN`, `DIR` and `PRI` (PD-032, ADR-0018 §2, `PRM-030`).

Standing access holders (`../security/PERMISSION-MATRIX.md` §13):

| Permission | Holder |
|---|---|
| `health.view_health_record` `[M][R]`, scope `student` | Designated health lead only, by explicit grant. This is Class C |
| `health.record_health_event` `[M][R]` | Designated health lead only |
| `safeguarding.view_concern`, `safeguarding.record_concern` `[M][R]`, scope `custom` | Named designated safeguarding lead only |
| `safeguarding.manage_access` `[M][U][R]` | Owner, as an explicit audited act |
| `restricted.review_exceptional_access` `[M][R]` | Designated leads |

The three classes (PD-034, ADR-0019). The class is derived from the actor's standing permissions and the
category being accessed. It is not chooseable by the actor, and a submitted class is ignored (`PRM-034`).

| Class | What it is | Friction | Alerting |
|---|---|---|---|
| `C_ordinary_clinical` | The designated health lead doing their normal job | Standing permissioned access | None. Audited at read level, no security event |
| `B_emergency_clinical` | Emergency clinical access by someone without standing access | Typed reason, one student and health category only, minutes-long self-closing expiry, cheapest step-up factor, persistent in-product banner | Security event plus school-configured recipients |
| `A_safeguarding` | Safeguarding exceptional access | Strongest available step-up, reason recorded as a safeguarding-relevant disclosure, mandatory post-hoc review | Immediate high-priority notification, not suppressible by preference or quiet hours |

Class C raising no alert is a security property, not a relaxation: if routine nursing work raises
safeguarding-grade alerts, the alerts become noise and the real one is ignored (`PRM-035`).

Two exclusions that hold regardless of role:

- A Class B grant yields no safeguarding content and does not reveal that a safeguarding record exists
  (ADR-0019 §5, `PRM-037`).
- A staff member named in a concern cannot read it, cannot see that it exists, and cannot invoke Class A
  against it, even holding a designated role. The exclusion is evaluated before the reason field is
  accepted, so the attempt cannot become an oracle (ADR-0018 §7, ADR-0019 §3, `PRM-040`, `PRM-041`).

Holding health does not confer safeguarding, and the reverse (ADR-0018 §3). The exact designated-role
definitions are open as C-02.1 and gate the restricted modules.

## 8. MFA by principal class

`../architecture/04-AUTHENTICATION.md` §4. Note that the spec itself contains no per-role MFA rule; this
table is architecture.

| Principal class | MFA |
|---|---|
| Platform principal | Mandatory, always. No exception path |
| Owner, director, administrator, principal, bursar, HR | Mandatory by default; a school may not disable it for financial or result-publishing roles |
| Teacher, other staff | Configurable per school; strongly recommended; required to hold any sensitive permission |
| Guardian | Optional, encouraged |
| Student | Off by default; age-inappropriate friction |

Underlying rule: any principal holding a permission flagged `is_sensitive` must have MFA enrolled,
checked both at grant time and at use time. Every `[M]` permission is unholdable without MFA
(`PRM-056`), and every `[U]` operation is refused without fresh step-up (`PRM-057`).

## 9. What none of this is yet

Every enforcement statement above is documentation. No permission registry, policy object or test exists,
and `../testing/PERMISSION_TEST_REGISTER.md` states that no test in it exists yet. A role model that is
correct on paper and absent in code protects nobody.
