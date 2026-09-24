# ZayClass OS Product Decisions

PD-001
Product name: ZayClass OS
Short name: ZayClass

PD-002
ZayClass is a School Operating System, not merely a school/result portal.

PD-003
School-specific structures are configuration wherever reasonably possible.

PD-004
Classes are not hard-coded.

PD-005
Subjects are school-configurable and assignable to multiple classes.

PD-006
Assessment systems and grading structures are configurable.

PD-007
Numeric and key/rubric-based assessment are supported.

PD-008
Student position is calculated by the authoritative result engine and cannot normally be manually edited.

PD-009
Published result amendments preserve history.

PD-010
Broadsheet and report cards share one calculation engine.

PD-011
School owners receive executive school visibility subject to system/security rules.

PD-012
Expenses are categorized by expenditure purpose and are not artificially allocated to classes.

PD-013
Consultant permissions are determined by each school.

PD-014
A tagged staff member receives access only to the explicitly shared message/thread context rather than the entire private conversation.

PD-015
Parents communicate with school-authorized staff connected to their children plus admin/bursar and other configured channels.

PD-016
ZayClass will use external meeting providers initially rather than building proprietary video infrastructure.

PD-017
ZayClass School Calendar remains the internal source of truth while external calendars are integrations.

PD-018
Question documents can be imported from Word/PDF but require human review before Question Vault approval.

PD-019
DOCX is the recommended rich examination import format.

PD-020
Future/unavailable CBT questions must never be pre-sent to the client and merely hidden.

PD-021
ZayClass SaaS billing is independent from schools' collection of parent/student fees.

PD-022
Platform/programmer access does not imply unrestricted access to school private information.

PD-023
Shared native application branding and school-specific installed icons are different technical concepts.

PD-024
The product begins as a modular Django monolith rather than premature microservices.

PD-025
The architecture is designed for future Organization → School → Campus operation.

PD-026
Future modules and providers should not require school-specific backend code forks.

PD-027
OWASP ASVS Level 2 is the baseline application security verification target, with stronger controls around high-value operations.

PD-028
Production launch requires independent security testing appropriate to the system risk.

PD-029
AI-generated code is not considered trustworthy merely because it compiles or passes superficial tests.

PD-030
The repository—not an AI conversation—is the permanent source of project knowledge.

PD-031
Personal data is never hard-deleted where a statutory or safeguarding obligation applies. Erasure requests are satisfied by restriction and tombstoning, which removes the record from operational use while preserving what must be retained. Audit trails are not pruned until a retention schedule is signed off in writing by legal/DPO authority.
Resolves C-01. Implemented by ADR-0017. Conditional on C-01.1.

PD-032
Safeguarding and health records are an isolated restricted category. General staff have no access by default. Standing access is held only by an explicitly designated role, and any access outside that role requires break-glass entry that is reason-bound, time-limited, alerted and audited.
Resolves C-02. Implemented by ADR-0018. Conditional on C-02.1.

PD-033
The school owner receives broad read visibility within their own school and does not receive the ability to alter results, read staff-to-staff private message content, read restricted safeguarding or health records, or weaken audit logging. Platform and tenant authority remain separate planes per ADR-0016. No owner receives cross-tenant access in V1, including owners of multi-school organizations.
Resolves C-04.

PD-034
Exceptional access to restricted records is not one mechanism. Three distinct access classes exist and must not be collapsed into each other:

- Class A — Safeguarding exceptional access. Very high friction. Immediate high-priority security and leadership notification.
- Class B — Emergency clinical/health exceptional access. Lower friction than Class A, because a child in medical distress cannot wait. Still requires an explicit reason, narrow single-subject scope, short expiry, unmistakable in-product indication that exceptional access is in force, complete audit including reads, a security event, and notification to the recipients the school has configured.
- Class C — Ordinary authorized clinical access. The designated health lead doing their normal job. This is standing permissioned access, not break-glass. It is audited at read level and it does not raise alerts.

Treating routine nurse work as break-glass produces alert fatigue and trains people to ignore the alerts that matter. Amends PD-032. Implemented by ADR-0019.

PD-035
Erasure, restriction and tombstoning may never be used to destroy information the school or the platform is obliged to keep. A Retention Hold is a first-class, reason-bound record that blocks tombstoning and blocks any future destruction path for its subject and scope while it is active. Recognized bases include active safeguarding concern, financial or legal dispute, regulatory retention, audit requirement, litigation or investigation hold, and any other lawful retention obligation.
V1 implements the hold record, its enforcement and its audit trail. V1 does not implement legal case management. Amends PD-031. Implemented by ADR-0021.

PD-036
The platform never claims a notification was delivered unless the channel provided evidence of delivery. Security-significant events and their required notifications are written in the same database transaction as the event they describe, so an in-product security notification cannot be lost because an external provider was unavailable. External dispatch is asynchronous, retried, and reported with the state the provider actually returned.
Corrects an over-claim in the ERD design notes and in the reading of ADR-0018 §5. Implemented by ADR-0020.

PD-037
ZayClass OS does not launch onto infrastructure that cannot provide the security properties the architecture depends on. Production readiness is a gate that fails closed on absent capability, not a checklist that can be waived for price. Development and test environments may use substitutes; production may not.
Storage is classified, and protection is applied by class rather than uniformly, so that expensive immutability is bought where it is needed and not everywhere. Implemented by ADR-0022 and gated by `deployment/PRODUCTION-READINESS.md`.

PD-038
Authentication security events must integrate with the centralized append-only audit mechanism when core audit is activated. Prompt 6 does not activate audit solely for UI/auth completion.

`platform_core.audit` is not installed during Prompt 6, and the applicability baseline is not weakened to make the traceability gate green. Authentication audit-event obligations (login success, safe login failure, logout, session revocation, MFA enrollment confirmation, recovery-code generation and regeneration, factor disable, step-up success and failure, and credential change where implemented) remain SPECIFIED and REQUIRED for the core-audit activation phase. Authentication auditing must not be described as implemented before that phase.

Roadmap dependency: CORE AUDIT must be implemented before production/pilot use of security-sensitive business operations, even if the historical prompt pack numbers full audit later.

Admin-assisted MFA recovery remains deferred to its approved later trigger. 6C-S remains accepted. Decided 2026-09-11, resolving the 6C-A activation conflict.

PD-039
ZayClass is sold to the school/organization, not to parents or individual students. Parents and
individual students do not purchase the ZayClass SaaS subscription. This reaffirms PD-021: the platform's
SaaS billing is completely separate from a school's collection of tuition and fees from parents, and the
two must never be mixed.

Per-student pricing is a licensing calculation, not a per-parent charge. The licensed student quantity
multiplied by the unit price for the billing period determines the school's institutional subscription
amount (for example, 600 licensed students x NGN 1,000 = NGN 600,000). The school may settle that amount
as one institutional or bulk payment. The ZayClass platform operator verifies and records the school's
subscription payment through the approved finance/control-plane workflow.

Prompt 7 subscription architecture must cover: subscription plan; school/organization customer; billing
period; per-student unit price where applicable; licensed student quantity; calculated subscription
amount; amount paid and outstanding; payment verification; subscription start and end; renewal; grace
period; subscription status; enabled modules and entitlements.

Usage. When the Student/Enrollment module exists, the authoritative active-student count must be derived
automatically from authoritative enrollment records. A school must not be able to edit its actual usage
count directly. The platform dashboard must eventually show licensed student quantity, actual active
students, overage/under-license status and subscription/payment status. Prompt 7 must not create fake
Student records to implement usage; it must expose a usage-provider/interface/event boundary through
which Student Enrollment supplies the authoritative active-student count.

Overage. Exceeding the licensed quantity must not automatically disable the entire school. Commercial
handling is configurable: within license -> warning threshold -> overage -> grace -> additional
invoice/license adjustment -> controlled restriction under future policy. The final suspension policy is
not invented here and requires a separate founder decision.

Expiry. Subscription expiry must never delete or corrupt school or student historical data. The exact
read/write restrictions after expiry require a separate product decision.

Pricing flexibility. The initial commercial model may be per-student. The architecture must also permit
future flat school subscription, per-student, enterprise/organization contract, and negotiated/custom
pricing without separate codebases (PD-026).

Platform visibility. The ZayClass operator must eventually be able to see school, plan, licensed
quantity, actual usage when students exist, amount due, amount paid, outstanding amount, number of
periods purchased, subscription start/end, renewal date, status and enabled modules. Billing visibility
does not confer unrestricted access to school private data (PD-022).

Prompt 7 must not begin until the B-07B gate permits it. Prompt 6 does not implement this decision.
Decided 2026-09-12.

PD-040
The repository prompt numbering is authoritative and is not renamed from chat: Prompt 7 is Subscriptions
and Prompt 8 is School Onboarding/Branding. A "Register Your School" request does not renumber them.

School self-service registration is a future approved product direction, not an implemented capability.
When it is built it must not automatically create an active tenant. The target flow is: Register/Request
Your School -> contact verification -> approval/trial/provisioning policy -> tenant provisioning ->
verified owner -> Prompt-8 onboarding. It is not implemented during the current phase.

Tenant registration and onboarding reuse the canonical tenant lifecycle in
`docs/architecture/03-TENANCY.md` section 9 (Provisioned -> Onboarding -> Active, plus the billing
states). A duplicate registration lifecycle must not be created without an explicit product decision.
Decided 2026-09-12.

PD-041
ZayClass supports controlled School Activation Codes associated with approved/provisioned institutional
subscriptions. They bind subscription/payment approval to tenant activation: payment/subscription
approval -> ZayClass operator authorization -> activation code generation -> school activation ->
onboarding. The canonical product and domain term is "School Activation Code". They must not be modelled
or named as authentication keys, API keys or referral keys. Relates to PD-039. Decided 2026-09-12.

PD-042
School Activation Codes are generated server-side by ZayClass only. Authorized ZayClass platform
operators request or generate them through the approved control-plane workflow. A school cannot
manufacture a valid code. A configurable number of codes is permitted per approved
provisioning/subscription context. The initial product may permit up to 10 active/generated codes under
policy, but that limit is configuration and must not be hard-coded throughout business logic.
Decided 2026-09-12.

PD-043
School Activation Codes must be CSPRNG-generated with high entropy and remain human-typeable where
practical. They are single-use by default, expiring, revocable, associated with the intended
provisioning/subscription/school context where practical, rate-limited on verification, and compared
with a safe comparison. They are stored only as a secure keyed hash/digest, never as plaintext;
plaintext is displayed only at generation/issuance where required and is never logged. Verification must
not reveal whether a guessed code belongs to a particular school. Possession of a code is never
equivalent to permanent account authentication. Decided 2026-09-12.

PD-044
Redeeming a valid School Activation Code authorizes only the approved onboarding/provisioning
transition. It does not create platform authority, unrestricted owner authority, or cross-tenant access.
A consumed, revoked or expired code cannot be reused. Concurrent redemption must be atomic, so the same
code can never activate two tenants. The authority created by activation is school-scoped and remains
subject to PD-033 and the platform/tenant plane separation of ADR-0016. Decided 2026-09-12.

PD-045
Authorized ZayClass operators may see a School Activation Code's status, generated time, expiry,
consumed/revoked state and its associated school/subscription/provisioning context. They do not require
permanent access to the original plaintext after issuance. Full activation-code audit integration
activates with the core audit mechanism (PD-038) and must not be described as implemented before then.
Decided 2026-09-12.

PD-046
"Control plane" remains correct internal architecture and security terminology and the architectural
concept is not renamed. Ordinary user-facing ZayClass interfaces must not unnecessarily display technical
terminology such as "Control Plane"; they use professional language such as "ZayClass Administration",
"Platform Administration" or "Administration Dashboard" according to context. Decided 2026-09-12.

PD-047
ZayClass user-facing text uses clear, professional English, initially following appropriate
British/Nigerian conventions while remaining internationalization-ready. User-facing copy is reviewed for
spelling, grammar, punctuation, capitalization, terminology consistency, developer jargon and
accessibility labels. School names, subject names, class names and other tenant-defined terminology are
never automatically rewritten. A ZayClass project dictionary may support automated spell checking later.
Decided 2026-09-12.

PD-048
For Prompt 7, institutional subscription payments are settled by ZayClass operator verification, not by
requiring an online Paystack/Flutterwave checkout now. No existing accepted requirement makes an online
payment provider mandatory at this point, and `docs/architecture/11-SUBSCRIPTIONS.md` section 6 already
supports manual payment recording (bank transfer, cash) as a sensitive, step-up protected, audited action
with a required reference. The chosen flow is:

institutional payment recorded -> authorized ZayClass operator reviews and verifies -> payment becomes
VERIFIED -> subscription activation/extension becomes permitted -> School Activation Code generation
becomes permitted (PD-041 to PD-045).

The verification capability is a platform-plane authority only. A school or tenant can never mark its own
payment VERIFIED; a tenant user, however privileged, cannot obtain the platform verification permission.
Verifier identity and timestamp are recorded. The recorded amount, currency and reference must match the
intended institutional subscription. Verification is idempotent and concurrency-safe: a replayed or
concurrent verification cannot credit, activate or extend a subscription twice. Verification must not
silently alter historical pricing snapshots; issued invoices retain price at transaction time. Reversing or
correcting a verification is a controlled state transition, never a destructive delete. Activation codes
cannot be generated from an unverified payment when payment is required. Client-supplied
`paid=true`/`verified=true` fields are ignored or rejected; browser or client "success" is never payment
truth.

The payment layer is built behind a `PaymentProvider` port so that Paystack, Flutterwave, bank
reconciliation and enterprise/manual settlement can be added later without a school-specific fork
(PD-026, ADR-0003). Manual operator verification is the first implementation of that port; no provider
vendor name may appear in core logic.

This decision does not implement Prompt 7. `SAAS_INVOICE.status` values remain undefined (B-15,
`docs/product/WORKFLOWS.md` section 14), the per-student metering basis remains undecided (C-05, B-14), the
`SAAS_PAYMENT` entity fields for verification are not specified in `docs/database/ERD.md` section 10, and
`docs/security/PERMISSION-MATRIX.md` section 14 defines `platform.record_subscription_payment` but no
separate verification codename. Each must be answered and the B-07B same-pull-request obligation satisfied
before the module is built. Parent/student school-fee payments are out of scope and must not be
implemented. Decided 2026-09-12.

PD-049
The subscription module is built at its canonical control-plane location (`control_plane/subscriptions`),
as required by `docs/architecture/11-SUBSCRIPTIONS.md` section 2 and `docs/database/ERD.md` section 10. It
is a platform-scoped control-plane module, not a tenant-owned business domain, and it is not moved into
`domains/` to activate `B-07B`. Architecture is not amended to satisfy a CI precondition. Because the
first-business-domain trigger of `B-07B` (`ARC-012`, Stages 3 to 5, precondition `no-business-schema`)
keys on a tenant-owned business resource registry and depends on a migration under `domains/`, that
trigger does not apply to control-plane subscriptions: those unrelated tenant-business controls remain
honestly unactivated. Control-plane subscription-specific obligations are still activated according to
their real capability. Decided 2026-09-12.

PD-050
Prompt 7 defers student metering. It knows the licensed student quantity; it does not yet know an
authoritative actual active-student quantity, because no Student/Enrollment domain exists. Actual usage is
represented as unavailable/unknown, never as a fake zero. The approved future usage-provider boundary is
the seam through which Student/Enrollment will later supply authoritative counts; Prompt 7 exposes that
boundary and does not implement it. No maximum, average or end-of-period metering/true-up rule is chosen
now; that requires a later founder decision once Student/Enrollment exists and commercial policy is
validated. For `per_student` pricing the subscription charge uses the agreed licensed quantity
(`licensed_quantity x unit_price_minor`), which is seat/licence pricing and not measured actual
enrollment billing. Decided 2026-09-12.

PD-051
`SAAS_INVOICE.status` takes the values `DRAFT`, `ISSUED`, `PARTIALLY_PAID`, `PAID`, `OVERDUE` and `VOID`,
with explicit valid transitions, resolving B-15 for this module. Clients cannot arbitrarily assign status;
`PAID` and `PARTIALLY_PAID` are derived from authoritative payment allocation and outstanding balance
rather than trusted client input. `VOID` preserves history and does not destructively delete an issued
financial record. Decided 2026-09-12.

PD-052
Recording and verifying a platform subscription payment are distinct platform authorities. The existing
`platform.record_subscription_payment` is kept and `platform.verify_subscription_payment` is added, so a
recorder without the verify permission cannot verify a payment and a verifier may verify an existing
eligible record according to policy. A tenant or school principal can never record or verify a ZayClass
subscription payment. Payment flow: record -> verify -> subscription activation/extension permitted ->
School Activation Code generation permitted where payment is required. Unverified payment can neither
activate/extend a subscription nor authorize activation-code issuance, and concurrent verification is
idempotent and cannot double-credit or double-extend. Decided 2026-09-12.

PD-053
Tenant-isolation CI applicability is scoped per objectively present business domain. `ARC-012` keeps its
relation to `TEN-001`/`TEN-002` and to ADR-0003 two-layer isolation, and the application and database
layers remain independently enforced; this decision does not weaken tenant isolation. A business domain
is present when a package exists under `domains/<domain>/` or a migration exists under
`domains/<domain>/migrations/`, read from the repository rather than declared by hand. A domain that is
not present owes no fabricated evidence; a domain that is present owes its complete applicable resource
set in the same change that makes it present. A live domain may not evade that obligation by omitting
itself from the section 8 registry, by declaring an empty resource mapping, or by deleting a registry
row, and an unknown live domain is a finding. A live domain's declared resource set is not its own
completeness proof: `ARC-012` enumerates the persistent model classes under `domains/<domain>/`, and a
model that neither a section 8 resource nor an explicit, justified section 8.1 non-tenant exemption
accounts for is a finding, so a tenant-owned model omitted from the row fails closed rather than passing
invisible. The classification is explicit rather than inferred, and it distinguishes a model reached
only through a parent from a genuinely global one by requiring the latter to be written down.
`no-business-schema` now means "no business domain is present, by module or by migration", so a module
with no migration still activates `ARC-012` rather than leaving it inert; the absent migration remains a
schema-gate finding and is not an exemption. The stages 3 to 5 deferral is keyed on three separate
prerequisites, one real artifact each: stage 3 on a business domain package, stage 4 on a business
migration, stage 5 on a business service module. No stage's arrival activates or masks another, so the
first business migration does not demand stage 3's suite and a service does not demand a schema; when a
stage's prerequisite holds and no check occupies that stage, `PRE-004` fails it. `PRE-001` and `PRE-004`
remain fail-closed. This refines PD-049's mechanism and preserves its conclusion: control-plane
subscriptions are not a tenant-owned business domain and do not activate these obligations. Decided
2026-09-12.

PD-054
ZayClass School Activation Codes are human-entered codes generated only by appropriately authorized
ZayClass control-plane operators, for approved/provisioned institutional subscription contexts. The code
is 20 significant random characters from the existing unambiguous CSPRNG alphabet (no `I`, `O`, `0` or
`1`), displayed in five groups of four with four presentational hyphen separators: the canonical
human-facing style is `XXXX-XXXX-XXXX-XXXX-XXXX`, which is 24 displayed glyphs but only 20 code
characters. The separators are not code characters and are stripped by the existing normalisation.
Entropy is 100 bits (20 x log2(32)). Generation remains CSPRNG-backed; the plaintext is displayed once at
issuance and stored only as a keyed digest, exactly as established. A code may visually resemble a
product/activation ID but must not be sequential, predictable, derived from school identity or
subscription identifiers, or treated as an API/authentication key, and an operator cannot choose or
compose the code manually. All PD-043 and PD-044 properties are preserved: CSPRNG generation, single use,
expiry, revocation, atomic redemption, generic failure behaviour, and intended-school binding. Possession
of a code proves no human identity and creates no SchoolMembership, owner authority, RoleAssignment, or
platform/tenant standing (ADR-0023). Decided 2026-09-13.

PD-055
ZayClass institutional subscriptions may carry a purchased/approved student-capacity entitlement. The
control plane records the school's licensed number of students (for example 1,000), and the school does
not pay ZayClass again each time an individual student is registered; the charge is the agreed licensed
quantity, not metered per-registration billing (PD-050). The entitlement is a commercial quantity held in
the subscription/provisioning context. It is not tenant authorization, not a replacement for School
scoping, not a reason to weaken row-level security, and not a student record; it does not authorise the
Students domain, and no student record exists in Prompt 8. Appropriately authorized ZayClass
control-plane operators may later increase or correct the licensed capacity so the school can register
additional students. `Subscription.licensed_quantity` is the authoritative CURRENT effective capacity
that future runtime enforcement reads directly; runtime consumers must not be required to sum the
complete adjustment history to discover current capacity. `SUBSCRIPTION_CAPACITY_ADJUSTMENT` is immutable
historical evidence explaining every supported change to that value, sufficient to explain or reconstruct
the authorized changes. A supported capacity-changing operation must atomically lock/validate the
subscription, create the immutable adjustment record, update `licensed_quantity` to the resulting
effective value, and preserve the actor, timestamp, mandatory reason and provisioning/purchase context as
applicable. A purchased capacity addition/extension (for example 1,000 + 300 -> 1,300, recorded as a
delta) and a correction of an erroneous entitlement (for example 1,500 -> 1,400, recorded as a
restatement with a mandatory reason) are distinct and must not be silently reinterpreted as each other; a
correction is never recorded as a purchase. Actual consumption, enforcement and metering are deferred to
the future Student/Enrollment implementation (PD-050); until then actual usage is unknown and must never
be reported as a fabricated zero. A future reduction below actual active usage must never delete,
deactivate, reassign or corrupt existing students; Student/Enrollment enforcement should prevent
additional capacity-consuming registrations until the entitlement/usage is resolved. Decided 2026-09-13.

PD-056
Prompt 8 school branding exposes exactly two principal school colours for now: a primary colour and a
secondary colour, stored independently as tenant values on `SCHOOL_BRAND`. Onboarding accepts each colour
as RGB components (R, G and B integers limited to 0-255) with an immediate visible swatch, and the server
validates them and normalises them losslessly to a canonical six-digit hexadecimal `#rrggbb` for
persistence, CSS, reports and the PWA. School branding is tenant data and must not modify platform or
legal branding. Exact school colours must not force inaccessible foreground/text combinations: rendering
chooses or warns about an accessible foreground treatment and must not silently mutate the school's
stored colours merely to achieve contrast. This is not a general tenant design-token or theme system.
Decided 2026-09-13.

PD-057
A School may have multiple legitimate Owners. Owner is a high-privilege TENANT role and never means
`PLATFORM_PRINCIPAL`; there is no permanent exactly-one-owner model, and ownership is expressed only
through the normal `SchoolMembership` -> `RoleAssignment` -> canonical permissions path, never through an
`is_owner`/`is_admin` flag, Django `is_staff`/`is_superuser`, a role-name comparison, or possession of a
School Activation Code (ADR-0023). Ordinary Administrator role assignment must never be able to create an
Owner: creating a co-owner or transferring ownership is a distinct high-risk governance workflow in which
an existing authorized Owner initiates the change for an intended person, the operation requires MFA and
fresh step-up/recent authentication plus a mandatory reason, the intended incoming Owner verifies their
identity and explicitly accepts, only then does Owner authority become usable, and a durable
audit/security event and the appropriate notifications are produced. Ownership transfer must not be
implemented as an unprotected `assign Owner -> remove old Owner` sequence; the outgoing Owner is demoted
or removed only through an explicit, transactionally safe governance action of that workflow. Once a
School has completed initial owner bootstrap and has at least one active accepted Owner, ordinary tenant
role-management operations must not leave the School with zero active accepted Owners: the last active
Owner cannot revoke their own final Owner assignment, be removed, or be demoted through ordinary Admin
role management unless another accepted active Owner exists. Holding `authorization.manage_roles` through
a custom role is not Owner governance identity, does not make that role an Owner, and does not substitute
for this invariant. During initial PROVISIONED/onboarding bootstrap, ADR-0023 governs the transition from
no established Owner to the first accepted Owner. Exceptional recovery where all legitimate Owners have
lost access is a separate future high-assurance recovery process; ordinary support, support
impersonation, and Activation Code possession are never an automatic ownership-recovery mechanism. An
authorized Owner may delegate the normal Administrator role and permitted operational roles to an
existing appropriate School member, but an Administrator does not automatically receive Owner governance
authority, ownership-transfer authority, `platform.*` authority, ZayClass SaaS entitlement authority,
standing restricted safeguarding/health access, or every high-risk financial permission. Routine tenant
finance operations remain delegable to appropriately authorized Bursar/Accountant/Admin roles according
to the finance permission model; higher-risk finance capabilities - payment/provider/bank configuration,
void/reversal/refund-like actions, high-value expense approval above a configured threshold,
approval-limit changes, and particularly sensitive financial exports - require explicit high-risk
permission and workflow treatment rather than automatic Admin membership. ZayClass SaaS subscription
entitlement stays separate: `platform.adjust_subscription_entitlement` is control-plane authority and can
never be granted by a tenant Owner or Administrator. Sensitive role/permission changes use the
already-specified MFA, fresh step-up/recent-authentication, mandatory-reason, audit/security-evidence and
affected-user/owner notification controls; important `RoleAssignment`s are revoked or ended, never
silently hard-deleted, and historical privilege-change evidence must remain interpretable after a role is
renamed. The delegation ceiling that governs ordinary delegation - target permissions and target scope
must be subsets of both the grantor's effective permissions and the grantor's explicitly delegable
permissions/scope, and the check is evaluated for every permission in a role bundle and never bypassed by
a role name or template - is recorded as a clarification of ADR-0013 in ADR-0024. Role-management runtime
functionality does not exist yet; this decision records the required semantics and does not claim
implementation. Decided 2026-09-15.
Implementation record (not a decision, added 2026-09-22): the ordinary delegation path only - assigning a
non-Owner role bundle inside the ADR-0024 ceiling - is now implemented in the staff identity slice
(`domains/enrollment/delegation.py`); the Owner governance, co-owner creation and ownership-transfer
workflows above remain unimplemented, and an Administrator still cannot create or assign the Owner role.

PD-058
The initial accepted School Owner must be able to operate the School-admin academic configuration that
Prompt 9 delivered, before the later tenant role-management system exists. The Permission Matrix marks
the Prompt 9 academics and enrollment management codenames `O` ("not in the template; commonly enabled
by schools; safe to enable"), and `O` keeps that meaning: this is not a global redefinition of `O` and it
is not an inference that any future `O` codename automatically belongs to the Owner. It is a narrow,
Prompt-9-specific refinement of the seeded owner template only, effected by two additive grant
migrations - one for the five academics management codenames (`manage_session_and_term`, `manage_class`,
`manage_subject`, `manage_department`, `assign_teacher`) and one for the five enrollment management
codenames (`create_student`, `edit_student`, `manage_guardian_relationship`, `withdraw_student`,
`promote_students`) - that add `RolePermission` rows to the existing owner template on top of the Prompt
9 seeds. The same decision grants no `platform.*` authority, no Owner-transfer or Owner-governance
authority (PD-057), no restricted safeguarding or health authority, no future Assessment/Results
authority, and no unrelated Prompt-10 or Prompt-11 capability; the seven read codenames the matrix marks
`Y` are untouched, and the owner template's existing grants are untouched. Prompt 9 ships no
role-administration surface, so without this refinement the delivered configuration UI/API is reachable
by no real principal; a real accepted Owner can henceforth perform representative Prompt 9 configuration,
proven by an integration test that uses the seeded template rather than a test-only role grant, with
negative evidence that an ordinary unauthorized tenant principal is refused. A missing system owner
template remains a provisioning defect, not an authorization failure (ADR-0023 section 4). Decided
2026-09-17.

PD-059
Prompt 10 delivers production-grade Student, Guardian and Staff management, which requires a permission
surface the Permission Matrix did not yet name. The canonical People surface is declared in the new
`PERMISSION-MATRIX.md` section 5.1: `enrollment.view_guardian_profile`, `enrollment.manage_guardian_profile`,
`enrollment.import_students` and `enrollment.export_students`; the foundational staff namespace
`staff.view_directory`, `staff.manage_profile` and `staff.view_sensitive_profile`; and the person-document
pair `documents.view_person_document` and `documents.manage_person_document`. Foundational StaffProfile and
directory management deliberately uses `staff.*` rather than the `hr.*` namespace, which stays reserved for
genuine HR workflows; `hr.*`, `admissions.*` and `pickup.*` are not otherwise reinterpreted. Guardian
profile editing (`manage_guardian_profile`) is distinct from and never implies relationship authority
(`manage_guardian_relationship`, already canonical in section 5), because only a relationship grants or
removes a guardian's access to a child. Person-document authority sits in the already established
`documents` module namespace rather than a new Document Center. Bulk import and bulk export are both
sensitive, MFA-gated, step-up, reason-bound and audited; import always runs
template → upload → validation → preview → explicit confirmation → controlled transactional import, and
export is bounded and tenant-scoped. Following PD-058, the seeded initial Owner template is granted, by
the same Prompt-10 migration over the Prompt-10 seed, the three read/view codenames the Permission Matrix
already marks Owner=`Y` - `enrollment.view_guardian_profile`, `staff.view_directory` and
`documents.view_person_document` - for operational completeness, because the Owner otherwise could not see
the People surface it manages and those codenames did not exist when the matrix was first written. On top
of those, the decision authorises an additive grant of exactly these six Prompt-10 management codenames -
`enrollment.manage_guardian_profile`, `enrollment.import_students`, `enrollment.export_students`,
`staff.manage_profile`, `staff.view_sensitive_profile`, `documents.manage_person_document` - so the
delivered People-management API is reachable before tenant role administration exists. The three view
grants are the existing Owner=`Y` matrix rows seeded in the same migration, not a new authority; the six
management codenames are the explicit PD-059 additive grant. There is no global reinterpretation of `O`,
no `platform.*`, ownership-transfer, safeguarding, health, unrestricted HR or unrelated
finance/results/exam authority, and no future `O` codename is granted automatically. Prompt 10 ships no
role-administration surface, so this is the minimum surface the Owner needs. Decided 2026-09-18,
clarified 2026-09-18 to align the prose with the implementation the review confirmed.

PD-060
The founder-guided onboarding slice and the initial Owner dashboard introduce two product surfaces that
need a recorded basis. First, a school's mission statement is institutional identity and lives on SCHOOL
as `mission_statement`, beside the official contact and address fields, distinct from
`SchoolBrand.motto`, which is presentation branding (ERD.md section 1). Either, both or neither may be
supplied; like the contact fields, the optional value uses the empty string rather than a third null
state, and an empty value clears it. A logo key is never accepted from this field: it holds plain text
only, never a storage key, CSS or markup. Second, the initial Owner dashboard is a composed read that
summarises already-implemented domains: the school profile and brand from the organization domain, the
academics structure behind `academics.view_structure`, and the Students, Guardians and Staff counts from
the enrollment domain behind the same read codenames the individual list services already require
(`enrollment.view_student_list`, `enrollment.view_guardian_profile` and `staff.view_directory`, the last
two also requiring the staff plane). Each metric is authorized independently and omitted when the caller
lacks its codename, rather than refused or fabricated as zero, so one unavailable count cannot fail the
others and a caller is never shown a number it could not read directly; a count that is genuinely zero is
reported as zero. Every value comes from the bound tenant context produced by tenant resolution, so the
dashboard exposes no cross-tenant aggregate and accepts no school id from the request. No new permission
codenames are introduced by either surface, no role-name check is added, and academics configuration
remains optional during onboarding. Decided 2026-09-19.

PD-061
Guided initial onboarding covers only the school's own starting academic structure: the current
AcademicSession, its Terms/periods, Classes, optional Arms/Streams and Subjects. Departments, progression
rules, Subject Offerings, teacher and class-teacher assignments, Students, Guardians, Staff, Results,
Attendance and Finance are deliberately excluded from mandatory onboarding and stay manageable in their
owning surfaces after onboarding, so onboarding is initial setup and never a freeze on later
configuration. All configured concepts remain renameable, extendable and archivable later under the
existing lifecycle rules, and no change rewrites historical Enrollment. "Add another School" means
provisioning another genuine School tenant with an independent tenant boundary, branding, address,
academics, People, permission set and entitlement, never a campus, a branch field, a copied address row
or shared tenant data. A human identity may hold Owner standing in more than one School, but that standing
is established only through the accepted provisioning and Owner-establishment trust model; authority is
never copied automatically from an identity or email, and one School's Owner standing never confers
`platform.provision_tenant` or any platform authority. Tenant-initiated creation of another School is not
authorized in this slice, so no working "Add another School" control is presented; the workflow is
recorded as future product work rather than implemented by a security bypass. Active-school switching
likewise requires an authorized selection mechanism on the accepted session architecture, which does not
exist yet; until it does, multi-School access is reached only through each School's own resolved host, and
no browser-selected school id is ever trusted as authority. Decided 2026-09-19.

PD-062
The Owner command centre is an extension of the PD-060 dashboard, not a new surface or a second source
of truth. Alongside the per-metric counts it presents a derived "needs your attention" list: the absence
of a current AcademicSession, no Classes, no Subjects, and live students with no active placement in the
current session. Each item is computed from an already-implemented domain read, is shown only when the
caller already holds the codename that would let them read the underlying data, proposes no authority of
its own, and links to the delivered surface that owns the fix. The students-without-placement count is a
derived query over Enrollment history, never a stored flag, and is scoped to the bound tenant; a session
id in the request can never reach another school's placements. No new metric is invented and no count is
fabricated: an item absent because it is not permitted is indistinguishable from one absent because it is
already satisfied. Sub-navigation within a module lists only the sections the caller can read, and hiding
a link remains a convenience, never an authorization control. Quick actions link to the owning surface,
including anchored sub-sections where that surface defines them. Decided 2026-09-20.

PD-063
A School's branding is presentation for that School's own tenant application only. The host-resolved
School (its colours, logo, name and motto) is applied to the tenant plane and must never be applied to a
platform, founder, agent or other control-plane page, even when that page is reached on a School's own
host. Platform pages therefore render with platform branding only, and the host's School is dropped from
their context rather than merged into it. This is a presentation rule, not an authority boundary: the API
enforces authorization independently of which branding a page shows. A theme also continues to be
presentation only, so deriving readable foreground, tint and strong variants from the stored canonical
colours never alters the stored colours. Decided 2026-09-20.

PD-064
Founder direction recorded for the owning future slices, not implemented by this one. A School may
eventually offer a QR-assisted Guardian onboarding or claim experience, but possession of a QR code must
never be a permanent bearer credential for a child's data, results, bills or Guardian authority; the
secure shape is a short-lived, single-use, purpose-bound claim capability followed by identity or contact
verification and normal authentication, with Guardian access still derived from an active authorized
GuardianRelationship. ZayClass should eventually support parent notification by SMS, particularly for
families with limited internet access, including result availability, an appropriate result summary and
bills; sending an SMS grants no authority, delivery is never reported as delivered without provider
confirmation (ADR-0020), no provider or privacy detail is decided here, and highly sensitive child
information is not exposed by default before the notification and privacy policy is decided. A Parent
experience showing authorized children, results and bills is direction only: results and finance must come
from their authoritative future domains and no duplicate result or billing store may be invented. Also
recorded as the known gap behind the current Staff surface: staff records are created against an existing
user id because the repository has no tenant staff-invitation or account-establishment workflow; the
smallest missing trust workflow is an authorized, tenant-scoped staff invitation that establishes a User
identity and staff membership without the browser manufacturing a User or authority, and it is required
before a proprietor-friendly Staff creation experience can be built. Decided 2026-09-20.
Implementation record (not a decision, added 2026-09-22): the tenant-scoped staff invitation this entry
requires is now implemented (`domains/enrollment/staff_invitations.py`) - single-use, bound to the
recipient email and the issuing school, granting no authority until a verified acceptance binds the User,
SchoolMembership, StaffProfile and role assignments atomically; the Staff workspace names the recipient by
email and no longer asks for a raw user id.

PD-065
The Student identity foundation is the canonical, private portrait plus the school-bound Student ID card,
and it is a prerequisite for the future Attendance scanner, not the scanner itself. A portrait is SC-2
CONFIDENTIAL tenant data: it is stored under a server-generated, tenant-prefixed key behind a domain-owned
byte port, a client never chooses the key, there is no public or stable image URL, and the only path to
the bytes is an authorized API read that re-checks the caller against that student. Intake uses the same
control as the SC-1 logo path: decode, bound dimensions and pixels, and re-encode through the codec, with
SVG refused because no sanitisation path for it exists. A replaced portrait supersedes the previous row
rather than deleting it (ADR-0017), and a partial-unique constraint keeps exactly one current portrait
per student. A card is identified by a random opaque public id, never a primary key or the admission
number; at most one card is active, and revoke and reissue are non-destructive so a lost card is
invalidated while the record survives. Current class, arm and session printed on the card are derived from
the session-aware Enrollment rows, never from a writable student column. Managing a portrait or a card
requires the existing enrollment.edit_student authority and reading requires the student object rule;
no new permission codename is invented. Decided 2026-09-20.

PD-066
Student ID card codes are an identification aid, never a bearer credential. The QR payload is the card's
opaque public id and nothing else, so scanning a code identifies a card and grants no access to a student's
record, results, bills, Guardian authority, attendance or any permission data. Resolving a scanned code to
a student and marking attendance from it is the future Attendance module's workflow; it must run as an
authenticated staff principal holding the Attendance codename, with its own server-side tenant, object,
workflow and invariant checks, and possession of a code must never substitute for authentication. This
slice deliberately exposes no unauthenticated resolve route, and the full attendance ledger and scanner
are not built here: the attendance model, its states and its registers remain their own future slice.
Decided 2026-09-20.

PD-067
There is exactly one canonical Student portrait, and every authorized output that shows a student's face
consumes that one portrait by reference. The Student ID card already reads it through the single photo
service, and future authorized outputs (report cards and Results documents) must follow the same rule:
reference the canonical portrait by student, never store a second image field, and never copy image bytes
into a Result or another record. A photo is Student identity, owned and managed once from the student
profile; no output surface gets its own separate upload. This is a recorded intent for those later slices
only: it authorizes no Results or report-card implementation here, and it does not couple the portrait's
lifecycle to any document. Decided 2026-09-20.


PD-068
There is exactly one canonical Staff photograph, and it belongs to the Staff person, not to a role or a
teaching post. A StaffProfile (a staff member) has a single portrait that future authorized surfaces -
the staff profile, the staff directory, a Staff ID card and other authorized School outputs - consume by
reference; no surface stores a second image field and no surface copies image bytes. A Staff member who
holds several responsibilities (for example more than one teaching assignment) still has one canonical
photograph, and no Teacher-specific or assignment-specific photograph may be created. Managing a Staff
portrait will use the same SC-2 CONFIDENTIAL controls already defined for the Student portrait:
server-generated tenant-prefixed key behind a domain-owned byte port, decode-and-re-encode intake with
SVG refused, authorized reads only, no public or stable URL, and supersede-not-delete (ADR-0017). This is
a recorded requirement for the immediately following Staff slice only: the Staff photograph is NOT built
in the current founder repair, because that slice will rework Staff identity, invitation and
responsibility design together, and the missing tenant staff-invitation workflow recorded in PD-064
remains the precondition for a proprietor-friendly Staff experience. Decided 2026-09-21.
Implementation record (not a decision, added 2026-09-22): the canonical Staff photograph is now implemented
on the StaffProfile (`domains/enrollment/staff_photos.py`) - one current portrait, server-generated
tenant-prefixed key, decode-and-re-encode with SVG refused, authorized reads only, no public or stable URL,
and supersede-not-delete; the person may update their own and a manager needs `staff.manage_profile`.

PD-069
Daily student attendance is a genuine tenant domain, and its authority is canonical permission codenames,
never a job title or the mere existence of a StaffProfile. The Student-attendance capabilities are
`attendance.view_student_attendance`, `attendance.mark_student_attendance`,
`attendance.edit_student_attendance`, `attendance.close_attendance_register` and
`attendance.view_attendance_summary`; the latter two are added by this decision because the
`PERMISSION-MATRIX.md` section 7 table did not name them: closing a register converts unmarked students to
the school's absent state and is a sensitive `[U]` act kept distinct from marking, and the aggregate
summary is kept separate from reading a named student's record. `attendance.mark_staff_attendance`,
`attendance.view_staff_attendance` and `attendance.configure_attendance_states` are registered canonical
metadata only: this slice is *student* daily attendance, and it builds no staff-attendance table, endpoint
or other evidence. As a shipped default the Secretary template carries the ordinary Student-attendance
operational codenames `attendance.mark_student_attendance` and `attendance.view_student_attendance` - not
correction, not closure, not configuration, and no staff-attendance or platform authority - because the
Secretary is the front-desk scanner the slice describes and `PERMISSION-MATRIX.md` has no Secretary column;
that table is amended to record the default. Attendance states are school-configurable seeded data
(Present, Late, Excused, Absent) carrying server semantic flags (`counts_as_present`, `is_absent`), so a
school relabelling or extending them cannot corrupt authoritative counts or closure behaviour, and UNMARKED
is the absence of a record, never silently recorded as ABSENT except by the explicit closure workflow.
Attendance time is server-authoritative and the academic date is the school's local date; a scanned card's
opaque public id is identification only and never a bearer credential (PD-066). Decided 2026-09-23.

PD-070
The School owner/proprietor template holds the full tenant attendance permission set. ADR-0024's
delegation ceiling lets an owner-governance principal confer only permissions the Owner already holds,
and the shipped Administrator and Teacher templates carry `attendance.mark_student_attendance`,
`attendance.edit_student_attendance`, `attendance.mark_staff_attendance` and
`attendance.configure_attendance_states`. With the Owner template withholding those four - as
`PERMISSION-MATRIX.md` section 7 first drafted, blank or `O` - the Owner could no longer appoint an
Administrator or a Teacher once the attendance permissions existed, which contradicts the Owner's
governance role and the ADR-0024 ceiling at the same time. PD-070 corrects the Owner defaults to `Y` for
those four codenames so the ceiling stays satisfiable; `PERMISSION-MATRIX.md` section 7 is amended
accordingly. This grants tenant-plane attendance codenames only: it confers no platform authority, does
not touch the PD-069 Secretary default, and does not build staff attendance. Decided 2026-09-23.

PD-070 clarification (2026-09-24): "the full tenant attendance permission set" means exactly the eight
`attendance.*` codenames this domain declares, and only those, granted by explicit `role_permission` rows.
It is scoped to the attendance domain: it is not a wildcard, not `authorization.*`, not any other domain's
codename, and not a standing entitlement to every present or future tenant capability. Adding a future
`attendance.*` codename is a new explicit grant, never an automatic owner grant. The Owner remains broad
executive tenant authority and not an unrestricted security bypass, so this decision grants no platform
authority, no unrestricted safeguarding or health access, no alteration of published results, no access to
private staff-message bodies, and no future finance capability.

PD-071 (2026-09-24)
Read-time scope enforcement is the next authorization slice and a pre-pilot gate, and it must not be faked
in the meantime. The kernel currently resolves a principal's permissions to a flat set and discards
`scope_ref`, so holding `attendance.mark_student_attendance` is school-wide today regardless of the
permission's `class` scope kind. Before a real school pilots attendance, runtime role/scope enforcement
must distinguish a legitimate school-wide attendance operator (gate-duty Administrator, Secretary, or an
explicitly assigned staff member) from a staff member whose authority is confined to assigned classes or
students; a generic Teacher responsibility must not become school-wide attendance authority merely because
the kernel is flat, and authority is never derived from a job title. This is the implementation of
ADR-0028 (`docs/decisions/ADR-0028-scope-bound-grants.md`), which is already accepted and binding, and it
is recorded here as high priority so the attendance residual is tracked as a decision rather than left in
a code comment. No scope filtering is claimed as delivered by this recording. Decided 2026-09-24.
