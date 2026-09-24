# Permission Matrix — ZayClass OS

Status: Proposed
Traces to: MASTER_PRODUCT_SPEC.md — IDENTITY AND ROLES, SCHOOL OWNER, CONSULTANT, PARENT COMMUNICATION, STAFF QUERY SYSTEM, PLATFORM/PROGRAMMER DASHBOARD, PLATFORM SUPPORT, CRITICAL SECURITY PRINCIPLE
Companion to: `../architecture/05-AUTHORIZATION.md`

## 1. How to read this document

This is the authoritative catalogue of permission codenames and the **default** contents of the
shipped role templates. It is not a description of what any particular school's roles contain.

"Schools must eventually support custom roles" (IDENTITY AND ROLES). Templates are seed data.
A school may rename, split, merge or create roles freely. Authority always comes from the
permissions a role contains, never from its name — no code branches on a role name
(`../architecture/05-AUTHORIZATION.md` §4).

Cell values:

| Symbol | Meaning |
|---|---|
| `Y` | In the template by default, school-wide |
| `S` | In the template by default, but only within the holder's scope |
| `O` | Not in the template; commonly enabled by schools; safe to enable |
| `C` | Configurable only, default off, requires a deliberate school decision |
| blank | Not granted, and not expected to be granted to this role |

Scope kinds are defined in `../architecture/05-AUTHORIZATION.md` §5:
`none`, `campus`, `department`, `class`, `subject_offering`, `student`, `custom`.

Markers on permissions: **[M]** requires MFA to hold; **[U]** requires step-up authentication to
exercise; **[R]** requires a typed reason recorded in audit.

Tenant role columns:

`OWN` School owner/proprietor · `DIR` Director · `PRI` Principal/head teacher ·
`VP` Vice principal · `ADM` School administrator · `HOD` Head of department · `TCH` Teacher ·
`BUR` Bursar/accountant · `HR` HR · `NAS` Non-academic staff · `CON` Consultant ·
`LIB` Librarian · `NUR` Nurse · `TRN` Transport officer · `PAR` Parent/guardian · `STU` Student

Deny by default is the rule. A blank cell is a real denial, enforced server-side, not a hidden
button (CRITICAL SECURITY PRINCIPLE).

## 2. Organization and configuration

| Permission | Scope | OWN | DIR | PRI | VP | ADM | HOD | TCH | BUR | HR | NAS | CON | PAR | STU |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `organization.view_school_profile` | none | Y | Y | Y | Y | Y | Y | Y | Y | Y | Y | O | | |
| `organization.configure_school` **[M][U]** | none | Y | O | O | | Y | | | | | | | | |
| `organization.manage_campus` **[M][U]** | campus | Y | O | O | | Y | | | | | | | | |
| `organization.manage_branding` **[M][U]** | none | Y | | O | | Y | | | | | | | | |
| `organization.complete_onboarding` **[M][U]** | none | Y | | | | Y | | | | | | | | |
| `configuration.view_configuration` | none | Y | Y | Y | Y | Y | O | | O | O | | O | | |
| `configuration.change_critical_configuration` **[M][U][R]** | none | Y | | O | | Y | | | | | | | | |

Branding note: a school may configure its own branding, and may not alter platform or legal
attribution (PRODUCT IDENTITY). There is deliberately no permission for that; it is not a
grantable capability.

### 2.1 Prompt 8 canonical permissions, and the registry obligation they carry

This subsection is the authoritative declaration of which `organization.*` permissions Prompt 8 (school
onboarding and branding) requires, what each one means, where it belongs in the canonical permission
architecture, and what is still missing. It is a documentation decision recorded 2026-09-12, not an
implementation: **the runtime registry `platform_core/authorization/permissions.py` does not yet contain
these codenames**, and this document must not be read as saying it does. Registering them — with the
scope, sensitivity and step-up metadata declared here — and adding the tests that enforce them are
explicit obligations of the Prompt 8A implementation/remediation pass. Until that code exists, these
rows are *specified and unregistered*, and no check or reviewer may describe them as covered.

The canonical set for Prompt 8 is:

| Codename | Domain | Scope kind | Sensitivity | Meaning |
|---|---|---|---|---|
| `organization.view_school_profile` | organization | none | ordinary | Read the school's institutional identity, contact and branding as configured |
| `organization.configure_school` | organization | none | `[M][U]` | Create or change the school's institutional identity and official contact data (`SCHOOL`: name, which is the single canonical official and display name, official email, official phone, official website, official address) |
| `organization.manage_branding` | organization | none | `[M][U]` | Create or change presentation branding (`SCHOOL_BRAND`: logo, motto, colours) |
| `organization.complete_onboarding` | organization | none | `[M][U]` | Complete the onboarding workflow and transition the school out of its onboarding state |
| `organization.manage_campus` | organization | campus | `[M][U]` | Create or mutate campuses; listed here for completeness of the §2 set, not required by Prompt 8 |

Where these belong. Every codename above is a **tenant** permission in the `organization` domain,
declared in that domain's `permissions.py` and resolved through the registry and policy layer like any
other tenant permission (ADR-0013). None of them is a `platform.*` permission and none may appear in a
platform role template. Provisioning itself remains a control-plane action: the already-registered
`platform.provision_tenant` allows a `PLATFORM_PRINCIPAL` to create the school, and it confers no tenant
data access and no owner authority (`../architecture/05-AUTHORIZATION.md` §9). Establishing the school's
first owner is a separate trust event with its own decision (ADR-0023), and no permission in this table
grants owner authority by itself.

Relationship to §15. This subsection does not weaken §15's rule that the registry is the source of truth
and this document is generated from and diffed against it. It records the gap that rule is meant to
close: the codenames above are the canonical declarations the registry must match once Prompt 8 is
implemented. The matrix's test rows (`PRM-010`, `PRM-011`) and the drift-prevention rows in §15 stay
unsatisfied for these codenames until the Prompt 8A pass registers them.

## 3. Identity, roles and access administration

| Permission | Scope | OWN | DIR | PRI | VP | ADM | HOD | TCH | BUR | HR | NAS | CON | PAR | STU |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `identity.view_user_directory` | none | Y | Y | Y | Y | Y | S | O | O | Y | | C | | |
| `identity.create_user` **[M][U]** | none | O | | O | | Y | | | | O | | | | |
| `identity.deactivate_user` **[M][U][R]** | none | O | | O | | Y | | | | O | | | | |
| `identity.reset_user_password` **[M][U][R]** | none | | | O | | Y | | | | O | | | | |
| `identity.disable_user_mfa` **[M][U][R]** | none | | | | | Y | | | | | | | | |
| `identity.revoke_user_sessions` **[M][U][R]** | none | | | O | | Y | | | | | | | | |
| `authorization.view_roles` | none | Y | Y | Y | O | Y | | | | O | | | | |
| `authorization.manage_roles` **[M][U][R]** | none | Y | | O | | Y | | | | | | | | |
| `authorization.assign_role` **[M][U][R]** | none | Y | | O | | Y | | | | O | | | | |
| `authorization.grant_permission` **[M][U][R]** | none | Y | | | | Y | | | | | | | | |
| `authorization.manage_consultant_scope` **[M][U][R]** | none | Y | | O | | Y | | | | | | | | |

Hard invariant, not expressible as a permission: no principal may grant themselves a permission
they do not already hold, and no principal may grant a permission outside their own scope
(`../architecture/05-AUTHORIZATION.md` §9). Enforced in the grant service and tested.

## 4. Academics

| Permission | Scope | OWN | DIR | PRI | VP | ADM | HOD | TCH | BUR | HR | NAS | CON | PAR | STU |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `academics.view_structure` | none | Y | Y | Y | Y | Y | Y | Y | O | O | O | O | O | O |
| `academics.manage_session_and_term` **[M][U]** | none | O | | Y | O | Y | | | | | | | | |
| `academics.manage_class` **[U]** | campus | O | | Y | Y | Y | | | | | | | | |
| `academics.manage_subject` **[U]** | department | O | | Y | Y | Y | S | | | | | | | |
| `academics.manage_department` **[U]** | none | O | | Y | O | Y | | | | | | | | |
| `academics.assign_teacher` **[U]** | department | O | | Y | Y | Y | S | | | | | | | |
| `academics.view_academic_summary` | none | Y | Y | Y | Y | Y | S | | | | | C | | |
| `academics.view_student_academics` | class | Y | O | Y | Y | O | S | S | | | | C | S | S |
| `academics.manage_timetable` **[U]** | campus | | | Y | Y | Y | S | | | | | | | |
| `academics.view_timetable` | class | Y | Y | Y | Y | Y | Y | S | | | O | O | S | S |

`view_student_academics` for `PAR` and `STU` is scoped to `student`: a guardian's own children
via `GuardianRelationship`, a student to themselves. This is the permission behind the mandatory
test "Parent A cannot access another parent's child" (TESTING).

PD-058 refinement (Prompt 9): the `O` in the OWN column keeps its meaning. For the initial accepted
Owner only, the seeded owner template is additionally granted the five Prompt 9 academics management
codenames delivered by Prompt 9 - `manage_session_and_term`, `manage_class`, `manage_subject`,
`manage_department` and `assign_teacher` - by an additive grant migration over the Prompt 9 seed, so the
delivered configuration UI/API is reachable before the tenant role-management system exists. This is not
a global restatement of `O`, it grants no future `O` codename automatically, and it deliberately does not
grant `academics.manage_timetable`, which Prompt 9 did not deliver. See PD-058.

## 5. Enrollment

| Permission | Scope | OWN | DIR | PRI | VP | ADM | HOD | TCH | BUR | HR | NAS | CON | PAR | STU |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `enrollment.view_student_list` | class | Y | Y | Y | Y | Y | S | S | O | | | C | | |
| `enrollment.view_student_profile` | student | Y | O | Y | Y | Y | S | S | O | | | C | S | S |
| `enrollment.create_student` **[U]** | none | O | | O | | Y | | | | | | | | |
| `enrollment.edit_student` **[U]** | none | O | | O | | Y | | | | | | | | |
| `enrollment.manage_guardian_relationship` **[M][U][R]** | none | O | | O | | Y | | | | | | | | |
| `enrollment.withdraw_student` **[M][U][R]** | none | O | | O | | Y | | | | | | | | |
| `enrollment.promote_students` **[M][U]** | none | O | | Y | O | Y | | | | | | | | |
| `enrollment.view_alumni` | none | Y | Y | Y | O | Y | | | | | | C | | |

Guardian relationship changes are MFA and reason-bound because that relationship is the sole
basis of every parent access decision. Altering it silently would be a direct route to another
family's child data.

PD-058 refinement (Prompt 9): the `O` in the OWN column keeps its meaning. For the initial accepted
Owner only, the seeded owner template is additionally granted the five Prompt 9 enrollment management
codenames delivered by Prompt 9 - `create_student`, `edit_student`, `manage_guardian_relationship`,
`withdraw_student` and `promote_students` - by an additive grant migration over the Prompt 9 seed, so the
enrollment controls that ship with the academic configuration shell are reachable before the tenant
role-management system exists. This is not a global restatement of `O`, grants no future `O` codename
automatically, and touches no other enrollment codename. See PD-058.

## 5.1 People — students, guardians and staff (Prompt 10)

Prompt 10 delivers production-grade Student, Guardian and Staff management. The codenames below were not
present when the matrix was first written; they are declared here as the canonical People permission
surface and follow the PD-058 additive-owner-grant pattern (now PD-059). The reservation of `hr.*`,
`admissions.*` and `pickup.*` for later modules is untouched: foundational StaffProfile/directory
management belongs to a canonical `staff.*` namespace, not to `hr.*`, and `hr.*` remains reserved for
genuine HR workflows. `enrollment.manage_guardian_relationship` already exists in section 5 and is
unchanged; it remains the distinct, stronger authority for linking, unlinking or ending a relationship,
and `enrollment.manage_guardian_profile` never implies it. Person-document authority uses the already
established `documents` module namespace (`docs/architecture/01-MODULE-BOUNDARIES.md`). No codename here grants
access to exam-question files, safeguarding evidence, health records, finance documents, private staff
queries or platform/control-plane data.

| Permission | Scope | OWN | DIR | PRI | VP | ADM | HOD | TCH | BUR | HR | NAS | CON | PAR | STU |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `enrollment.view_guardian_profile` **[M][U]** | student | Y | O | Y | Y | Y | S | S | O | | | C | S | S |
| `enrollment.manage_guardian_profile` **[U]** | none | O | | O | | Y | | | | | | | | |
| `enrollment.import_students` **[M][U][R]** | none | O | | | | Y | | | | | | | | |
| `enrollment.export_students` **[M][U][R]** | none | O | O | O | | O | | | O | O | | | | |
| `staff.view_directory` | none | Y | Y | Y | Y | Y | S | Y | | Y | O | C | | |
| `staff.manage_profile` **[U]** | department | O | | | | Y | | | | Y | | | | |
| `staff.view_sensitive_profile` **[M]** | none | | | | | | | | | Y | | | | |
| `documents.view_person_document` | none | Y | O | Y | Y | Y | S | | O | Y | | C | | |
| `documents.manage_person_document` **[M][U][R]** | none | O | | Y | | Y | | | | O | | | | |

`enrollment.view_guardian_profile` reaches a guardian's own record only for the guardian themselves, and a
staff principal otherwise; that object check is `policies.require_guardian_access`, the same family as
`enrollment.view_student_profile` (section 5). `staff.view_sensitive_profile` is the only codename that
reads the sensitive subset of a `STAFF_PROFILE`; it is deliberately not held by `ADM` and does not extend
to any restricted category. Every export and bulk import is MFA, step-up, reason-bound and audited
(section 12). Prompt 10 ships no role-administration surface, so only the additive Owner grant below is
reachable in the delivered configuration.

## 6. Assessment and results

The highest-integrity area in the product (RESULT SECURITY, RESULT INTEGRITY).

| Permission | Scope | OWN | DIR | PRI | VP | ADM | HOD | TCH | BUR | HR | NAS | CON | PAR | STU |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `assessment.view_scheme` | none | Y | Y | Y | Y | Y | Y | Y | | | | C | | |
| `assessment.manage_scheme` **[M][U]** | none | O | | Y | O | Y | | | | | | | | |
| `assessment.manage_grade_scale` **[M][U]** | none | O | | Y | O | Y | | | | | | | | |
| `assessment.enter_scores` | subject_offering | | | | | | S | S | | | | | | |
| `assessment.edit_own_submitted_scores` **[R]** | subject_offering | | | | | | S | S | | | | | | |
| `assessment.override_score` **[M][U][R]** | class | | | O | | | | | | | | | | |
| `assessment.view_scores` | subject_offering | Y | O | Y | Y | O | S | S | | | | C | | |
| `results.view_draft_results` | class | | O | Y | Y | O | S | S | | | | C | | |
| `results.submit_results` | subject_offering | | | | | | S | S | | | | | | |
| `results.review_results` | class | | | Y | Y | O | S | | | | | | | |
| `results.return_results_for_correction` **[R]** | class | | | Y | Y | O | S | | | | | | | |
| `results.approve_results` **[M][U]** | class | O | | Y | O | | | | | | | C | | |
| `results.revoke_approval` **[M][U][R]** | class | O | | Y | | | | | | | | | | |
| `results.publish_results` **[M][U]** | class | O | | Y | | O | | | | | | | | |
| `results.unpublish_results` **[M][U][R]** | class | | | Y | | | | | | | | | | |
| `results.amend_published_result` **[M][U][R]** | class | | | Y | | | | | | | | | | |
| `results.view_published_result` | student | Y | Y | Y | Y | Y | S | S | | | | C | S | S |
| `results.view_broadsheet` | class | Y | O | Y | Y | O | S | S | | | | C | | |
| `results.trigger_recalculation` **[U][R]** | class | | | Y | | O | | | | | | | | |

Permissions that deliberately do not exist:

- No permission to write a student's rank or overall position. Ranking is derived server-side
  from approved values, and no API accepts it (RESULT SECURITY, PD-008). A permission would
  imply an endpoint.
- No permission to overwrite a published result in place. Publication is immutable; correction
  is an amendment producing a new version with history (RESULT INTEGRITY).
- No permission to delete a result. Ever.

Separation of duty: `results.submit_results` and `results.approve_results` are not in the same
template. A school may combine them, and the architecture should surface that as a warning
during onboarding rather than silently allow a single teacher to submit and approve their own
class.

## 7. Attendance

| Permission | Scope | OWN | DIR | PRI | VP | ADM | HOD | TCH | BUR | HR | NAS | CON | PAR | STU |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `attendance.mark_student_attendance` | class | Y | | | | O | S | S | | | | | | |
| `attendance.edit_student_attendance` **[R]** | class | Y | | Y | Y | O | S | S | | | | | | |
| `attendance.view_student_attendance` | student | Y | Y | Y | Y | Y | S | S | | | | C | S | S |
| `attendance.mark_staff_attendance` | none | Y | | O | O | Y | | | | Y | | | | |
| `attendance.view_staff_attendance` | department | Y | Y | Y | Y | Y | S | | | Y | | C | | |
| `attendance.configure_attendance_states` **[U]** | none | Y | | Y | | Y | | | | | | | | |
| `attendance.close_attendance_register` **[U]** | class | Y | | | | | | | | | | | | |
| `attendance.view_attendance_summary` | none | Y | | | | | | | | | | | | |

### 7.1 Additions and defaults recorded by PD-069

This table names six `attendance.*` codenames. PD-069 adds two the table did not carry -
`attendance.close_attendance_register` (sensitive `[U]`, kept distinct from marking because closure
converts unmarked students to the school's absent state) and `attendance.view_attendance_summary`
(the aggregate counts, kept separate from reading a named student's record) - and gives each the Owner
default shown above. `attendance.mark_staff_attendance` and `attendance.view_staff_attendance` are
registered canonical metadata; the daily student attendance slice builds no staff-attendance table,
endpoint or evidence.

The table has no Secretary column. PD-069 records that the shipped Secretary template carries the
ordinary Student-attendance operational codenames `attendance.mark_student_attendance` and
`attendance.view_student_attendance` - the front-desk scanner the founder-directed slice describes -
and no correction, closure, configuration, staff-attendance or platform authority. Authority is always
the codename through a RoleAssignment or scope, never the job title `Secretary` and never the existence
of a StaffProfile.

The `OWN` cells for `attendance.mark_student_attendance`, `attendance.edit_student_attendance`,
`attendance.mark_staff_attendance` and `attendance.configure_attendance_states` are `Y`, not blank or
`O` as first drafted. PD-070 (2026-09-23) corrects them: ADR-0024's delegation ceiling permits an
owner-governance principal to confer only permissions the Owner already holds, and the shipped
Administrator and Teacher templates carry those four codenames, so an Owner that did not hold them could
not appoint an Administrator or a Teacher - a functional contradiction between this matrix and the
ceiling that only appeared once the attendance permissions existed. The Owner is the school's top
tenant-plane authority and holds the full tenant attendance set; this grants no platform authority and
leaves the PD-069 Secretary default unchanged.

"The full tenant attendance set" is exactly the eight `attendance.*` codenames above, granted by explicit
rows, and nothing else. It is not a wildcard, not `authorization.*`, not any other domain, and not a
standing grant of every present or future tenant capability; a future `attendance.*` codename is a new
explicit grant. PD-070 clarifies this (2026-09-24), so the Owner stays broad executive authority rather
than an unrestricted security bypass with no automatic platform, safeguarding/health, published-result,
private-staff-message or future-finance authority.

## 8. Finance — school fees

School fee money. Distinct from SaaS subscription money in every respect
(`../architecture/11-SUBSCRIPTIONS.md` §2).

| Permission | Scope | OWN | DIR | PRI | VP | ADM | HOD | TCH | BUR | HR | NAS | CON | PAR | STU |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `finance.view_financial_summary` **[M]** | none | Y | Y | O | | O | | | Y | | | C | | |
| `finance.view_financial_details` **[M]** | none | Y | O | | | O | | | Y | | | C | | |
| `finance.manage_fee_structure` **[M][U]** | none | O | | O | | O | | | Y | | | | | |
| `finance.issue_invoice` **[U]** | none | | | | | O | | | Y | | | | | |
| `finance.void_invoice` **[M][U][R]** | none | O | | | | | | | Y | | | | | |
| `finance.record_payment` **[M][U][R]** | none | | | | | O | | | Y | | | | | |
| `finance.verify_payment` **[M][U]** | none | | | | | | | | Y | | | | | |
| `finance.reverse_payment` **[M][U][R]** | none | O | | | | | | | Y | | | | | |
| `finance.apply_discount` **[M][U][R]** | none | O | | O | | O | | | Y | | | | | |
| `finance.view_outstanding_balances` **[M]** | none | Y | Y | O | | Y | | | Y | | | C | | |
| `finance.view_own_invoices` | student | | | | | | | | | | | | S | S |
| `finance.pay_own_invoice` | student | | | | | | | | | | | | S | O |
| `finance.create_expense` | none | | | O | | Y | | | Y | | O | | | |
| `finance.approve_expense_within_threshold` **[M][U]** | none | Y | O | O | | O | | | Y | | | | | |
| `finance.approve_expense_above_threshold` **[M][U][R]** | none | Y | | | | | | | | | | | | |
| `finance.void_expense` **[M][U][R]** | none | O | | | | | | | Y | | | | | |
| `finance.manage_budget` **[M][U]** | none | Y | O | | | | | | Y | | | C | | |
| `finance.export_financial_records` **[M][U][R]** | none | Y | | | | | | | Y | | | C | | |

Notes:

- `finance.pay_own_invoice` never establishes payment truth. Payment is recognized only through
  server-side verification and webhook reconciliation (FINANCE, `../architecture/12-INTEGRATIONS-AND-PROVIDERS.md` §6).
- Expense thresholds are configurable per school (PROCUREMENT/APPROVAL). The split into two
  permissions makes "above my threshold" a distinct capability rather than a bypassable check.
- Every financial view permission is MFA-gated. Financial data is a fraud and phishing target.

## 9. Communication

| Permission | Scope | OWN | DIR | PRI | VP | ADM | HOD | TCH | BUR | HR | NAS | CON | PAR | STU |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `communication.message_staff` | none | Y | Y | Y | Y | Y | Y | Y | Y | Y | Y | C | | |
| `communication.share_message_context` | none | Y | Y | Y | Y | Y | Y | Y | Y | Y | Y | C | | |
| `communication.contact_parents` | class | Y | O | Y | Y | Y | S | S | O | | | C | | |
| `communication.contact_school_staff` | student | | | | | | | | | | | | S | O |
| `communication.view_announcements` | none | Y | Y | Y | Y | Y | Y | Y | Y | Y | Y | O | Y | Y |
| `communication.create_announcement` **[U]** | none | O | | Y | Y | Y | S | | | O | | C | | |
| `communication.send_emergency_announcement` **[M][U][R]** | none | O | | Y | O | Y | | | | | | | | |

The tagging rule is an object-level invariant, not a permission: sharing one message grants
access to that shared context and authorized replies only, never to the enclosing conversation
history (MESSAGING, VERY IMPORTANT SPECIAL REQUIREMENT). No permission can widen it, and
`communication.message_staff` does not imply reading anyone else's threads.

Staff personal telephone numbers are not exposed through parent-facing surfaces at all
(PARENT COMMUNICATION); communication is mediated by the platform.

## 10. Staff query — sensitive employee information

| Permission | Scope | OWN | DIR | PRI | VP | ADM | HOD | TCH | BUR | HR | NAS | CON | PAR | STU |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `staffquery.issue_query` **[M]** | none | Y | O | Y | Y | Y | S | | | Y | | C | | |
| `staffquery.respond_to_query` | none | Y | Y | Y | Y | Y | Y | Y | Y | Y | Y | | | |
| `staffquery.view_disciplinary_query` **[M]** | none | Y | O | Y | O | Y | S | | | Y | | C | | |
| `staffquery.be_cc_recipient` | none | O | O | O | O | O | | | | O | | C | | |
| `staffquery.escalate_query` **[M][R]** | none | Y | O | Y | O | Y | | | | Y | | | | |
| `staffquery.close_query` **[M][R]** | none | Y | | Y | O | Y | | | Y | | | | | |
| `staffquery.configure_query_policy` **[U]** | none | Y | | Y | | Y | | | | O | | | | |

Directional rules the permission alone does not express, enforced in policy: a school
administrator may not issue a query to the owner by default, and may issue to permitted
subordinate roles; the school's policy configuration is authoritative (STAFF QUERY SYSTEM).
A recipient always sees a query issued to them, without needing
`staffquery.view_disciplinary_query`, which governs seeing other people's.

## 11. Learning, examination and question bank

| Permission | Scope | OWN | DIR | PRI | VP | ADM | HOD | TCH | BUR | HR | NAS | CON | PAR | STU |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `learning.manage_course_content` | subject_offering | | | O | O | | S | S | | | | | | |
| `learning.view_course_content` | subject_offering | O | | Y | Y | O | S | S | | | | C | S | S |
| `learning.create_assignment` | subject_offering | | | | | | S | S | | | | | | |
| `learning.grade_assignment` | subject_offering | | | | | | S | S | | | | | | |
| `learning.submit_assignment` | student | | | | | | | | | | | | | S |
| `learning.view_own_submissions` | student | | | | | | | | | | | | S | S |
| `learning.schedule_virtual_class` | subject_offering | | | O | O | O | S | S | | | | | | |
| `examination.configure_exam` **[M][U]** | class | | | Y | Y | O | S | | | | | | | |
| `examination.manage_candidate_eligibility` **[U]** | class | | | Y | Y | Y | S | | | | | | | |
| `examination.monitor_exam` | class | O | | Y | Y | Y | S | S | | | | | | |
| `examination.take_exam` | student | | | | | | | | | | | | | S |
| `examination.mark_manually` | subject_offering | | | | | | S | S | | | | | | |
| `examination.override_mark` **[M][U][R]** | class | | | Y | | | | | | | | | | |
| `questionbank.create_question` | subject_offering | | | O | O | | S | S | | | | | | |
| `questionbank.approve_question` **[U]** | department | | | Y | O | | S | | | | | | | |
| `questionbank.import_questions` | subject_offering | | | O | O | | S | S | | | | | | |
| `questionbank.approve_import` **[U]** | department | | | Y | O | | S | | | | | | | |
| `questionbank.retire_question` **[R]** | department | | | Y | | | S | | | | | | | |

`examination.take_exam` is necessary but nowhere near sufficient. Question delivery requires the
full server-side check of tenant, candidate, eligibility, exam, attempt, trusted server time,
access window and question availability on every question (EXAM SECURITY, PD-020). Holding the
permission does not deliver a single question early.

There is no permission that returns unreleased questions to any client, for any role, including
the owner. Authoring and approval work against the Question Vault, which is a separate surface
from delivery.

## 12. Documents, reporting and export

| Permission | Scope | OWN | DIR | PRI | VP | ADM | HOD | TCH | BUR | HR | NAS | CON | PAR | STU |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `documents.generate_official_document` **[U]** | none | O | | Y | O | Y | | | O | O | | | | |
| `documents.reissue_document` **[U][R]** | none | | | Y | | Y | | | | | | | | |
| `documents.view_own_documents` | student | | | | | | | | | | | | S | S |
| `reporting.view_dashboard` | none | Y | Y | Y | Y | Y | S | S | Y | Y | | C | S | S |
| `reporting.view_analytics` | none | Y | Y | Y | Y | O | S | | O | O | | C | | |
| `reporting.export_records` **[M][U][R]** | none | Y | O | O | | O | | | O | O | | C | | |
| `audit.view_audit_log` **[M]** | none | O | | | | Y | | | | | | C | | |
| `audit.export_audit_log` **[M][U][R]** | none | | | | | Y | | | | | | | | |
| `audit.view_own_security_events` | none | Y | Y | Y | Y | Y | Y | Y | Y | Y | Y | Y | Y | Y |

Every export is MFA-gated, step-up protected, reason-bound, rate-limited and audited. Bulk export
is how a data breach usually leaves a building, and it is listed as an auditable event
(AUDIT LOGGING).

`audit.view_own_security_events` is granted to everyone, including students and guardians. People
should be able to see logins to their own account.

## 13. Restricted domains — separate grants

Health and safeguarding are separately permissioned with their own access grants and audit
stream, and are not readable through general staff or executive permissions
(`../architecture/01-MODULE-BOUNDARIES.md` §5, SAFEGUARDING, HEALTH). Decided as PD-032 and
designed in ADR-0018. The modules are scheduled for a later version; the permissions are
reserved now so nothing else accidentally absorbs the capability.

| Permission | Scope | Default holders |
|---|---|---|
| `health.view_health_record` **[M][R]** | student | Designated health lead only, by explicit grant. This is Class C: standing, audited at read level, no alert |
| `health.record_health_event` **[M][R]** | student | Designated health lead only |
| `health.view_own_child_health_record` | student | Guardian, by school policy |
| `health.emergency_access_health_record` **[M][U][R]** | student | Not in any template; Class B, invocable by staff in an emergency, notified and audited |
| `safeguarding.view_concern` **[M][R]** | custom | Named designated safeguarding lead only |
| `safeguarding.record_concern` **[M][R]** | custom | Named designated safeguarding lead only |
| `safeguarding.exceptional_access_concern` **[M][U][R]** | student | Not in any template; Class A, notified and audited on every use, subject to mandatory post-hoc review |
| `safeguarding.manage_access` **[M][U][R]** | none | Owner, as an explicit, audited act |
| `restricted.review_exceptional_access` **[M][R]** | none | Designated leads; records the outcome that closes an outstanding Class A grant |

Exceptional access is not a permission a school grants in advance in the normal sense. It is a bounded,
single-subject, self-expiring access path whose security notification is written in the same transaction
as the grant (ADR-0019, ADR-0020 §1). It exists because pure lockdown is itself unsafe: a child in
medical distress cannot wait for the nurse to return.

The three classes are distinct and must not be collapsed (PD-034, ADR-0019). Class C is the designated
health lead's ordinary work under `health.view_health_record`: standing access, read-audited, no alert.
Class B is emergency clinical access under `health.emergency_access_health_record`: faster to invoke than
Class A, and not quieter afterwards. Class A is safeguarding exceptional access under
`safeguarding.exceptional_access_concern`: strongest step-up, unsuppressible notification, mandatory
review. The `access_class` recorded on every access event is derived from the actor's standing
permissions and the category, never submitted by the caller (ADR-0019 §4).

No shipped role template holds standing access to any restricted-category content, including
`OWN`, `DIR` and `PRI` (PD-032, PD-033). The owner's broad executive visibility does **not**
extend to safeguarding or health record content (`../architecture/05-AUTHORIZATION.md` §8).
A proprietor reading a child's safeguarding file because they own the school is a serious
privacy failure, not an executive dashboard feature.

Where a concern names a member of staff, that person cannot read it, cannot see that it exists,
and cannot invoke Class A access against it, even while holding a designated role (ADR-0018 §7).
Seniority is not a reason to see a concern; it can be the reason not to. The exclusion is evaluated
before the typed reason is even accepted, so the attempt does not become a way to confirm that a concern
exists (ADR-0019 §3).

Exact designated-role definitions await safeguarding-lead confirmation, tracked as condition
C-02.1 in `../architecture/13-CONTRADICTIONS-AND-ASSUMPTIONS.md`.

Also reserved for later modules, listed so ownership is unambiguous: `library.*`,
`inventory.*`, `transport.*`, `pickup.*`, `hr.*`, `admissions.*`, `consent.*`.
Librarian, Nurse and Transport officer templates ship with directory and announcement access
only until their modules exist; they are not given broad student data access as a placeholder.

## 14. Platform permissions — control plane

A completely separate namespace, on a separate principal type, in a separate plane
(`../architecture/03-TENANCY.md`, `../architecture/05-AUTHORIZATION.md` §9). `PO` Platform owner ·
`PA` Platform administrator · `PS` Platform support.

| Permission | PO | PA | PS |
|---|---|---|---|
| `platform.view_tenant_list` | Y | Y | Y |
| `platform.view_tenant_operational_metadata` | Y | Y | Y |
| `platform.provision_tenant` **[M][U]** | Y | Y | |
| `platform.suspend_tenant` **[M][U][R]** | Y | Y | |
| `platform.cancel_tenant` **[M][U][R]** | Y | | |
| `platform.purge_tenant_data` **[M][U][R]** | Y | | |
| `platform.manage_domains` **[M][U]** | Y | Y | |
| `platform.manage_plans` **[M][U]** | Y | Y | |
| `platform.adjust_subscription_entitlement` **[M][U][R]** | Y | Y | |
| `platform.view_subscription_billing` **[M]** | Y | Y | O |
| `platform.record_subscription_payment` **[M][U][R]** | Y | Y | |
| `platform.verify_subscription_payment` **[M][U]** | Y | Y | |
| `platform.reverse_subscription_payment` **[M][U][R]** | Y | Y | |
| `platform.send_payment_reminder` | Y | Y | Y |
| `platform.manage_feature_flags` **[M][U][R]** | Y | Y | |
| `platform.view_operational_health` | Y | Y | Y |
| `platform.view_integration_failures` | Y | Y | Y |
| `platform.manage_support_ticket` | Y | Y | Y |
| `platform.request_tenant_access_grant` **[M][R]** | Y | Y | Y |
| `platform.approve_tenant_access_grant` **[M][U][R]** | Y | Y | |
| `platform.act_under_access_grant` **[M][R]** | Y | Y | Y |
| `platform.view_platform_audit_log` **[M]** | Y | Y | |
| `platform.manage_platform_users` **[M][U][R]** | Y | | |

The constraints that make this list safe:

1. No platform permission grants tenant business data access. Not one. Tenant data access
   requires an approved, reason-bound, time-limited grant, and every access under it is audited
   and visible to the school (PLATFORM SUPPORT, PD-022).
2. `platform.request_tenant_access_grant` and `platform.approve_tenant_access_grant` are held by
   different people. Self-approval is rejected by the service.
3. `platform.view_subscription_billing` is marked `O` for support because knowing an invoice is
   unpaid is a support need; it still conveys no academic or personal data.
4. `platform.purge_tenant_data` exists for lawful deletion requests only, is owner-only,
   reason-bound, and cannot be reached from a suspension workflow
   (`../architecture/11-SUBSCRIPTIONS.md` §7).
5. A tenant user, however privileged, cannot obtain any permission in this table. That is the
   mandatory test in PLATFORM SECURITY TEST.
6. The `[R]` typed-reason marker is required capture, not bookkeeping, and it is not deferred with the
   audit kernel. `platform_core.audit` is deliberately not installed yet (APPLICABILITY.md section 4),
   so the reason is stored durably on the row it concerns - `saas_payment.recording_reason` for
   `platform.record_subscription_payment`, and `saas_payment.reversal_reason` for
   `platform.reverse_subscription_payment`, which 10-AUDIT.md section 5 names as reason-mandatory. A
   blank reason is refused in the service and by a database check constraint. When the append-only audit
   ledger is installed, these actions must also write their reason to it; until then this document does
   not claim a central audit record exists. `platform.verify_subscription_payment` is not `[R]`: a plain
   verification carries an optional note in `saas_payment.verification_note`, and rejection (also under
   that authority) requires one in the same column as deliberate friction.
7. `platform.adjust_subscription_entitlement` is specified here but is **not yet in the runtime registry**
   `platform_core/authorization/permissions.py`. Registering it (with this scope, sensitivity and step-up
   metadata) and adding its tests are obligations of the implementation pass. It is the only authority
   that changes a school's licensed student capacity (PD-055) and is distinct from `platform.manage_plans`
   (global plan definitions), `platform.manage_feature_flags` (per-school module entitlement overrides)
   and the payment authorities. Ordinary support standing must not hold it; it is reason-mandatory
   because it changes a commercial entitlement that gates a school's ability to register students.

Organization owner, for school groups, is a tenant role and not a platform role. Access to each
member school is granted per school and is not inherited from group ownership (ADR-0004).

## 15. Enforcement and drift prevention

| Mechanism | Purpose |
|---|---|
| Registry as source of truth | Permissions are declared in code; this document is generated from and diffed against the registry |
| Matrix test | An automated test asserts the shipped role templates match this document exactly |
| Unregistered permission test | A permission referenced in a policy but absent from the registry fails CI |
| Unused permission test | A registered permission never enforced anywhere fails CI, since dead permissions create false assurance |
| Sensitivity test | Every `[M]` permission is unholdable without MFA; every `[U]` is unexercisable without fresh step-up |
| Reason test | Every `[R]` permission's operation fails without a recorded reason |
| List/detail parity | A collection endpoint cannot return an object the detail endpoint would deny |
| No role-name branching | Grep test forbidding comparisons against role names |
| Escalation test | No principal can grant a permission they lack, or outside their scope |

Drift between this document and the running system is itself a security defect. The matrix test
is what makes the document trustworthy rather than decorative.
