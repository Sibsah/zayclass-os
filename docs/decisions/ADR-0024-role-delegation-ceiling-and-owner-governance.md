# ADR-0024 — Role-delegation ceiling and owner governance

Status: Accepted — founder sign-off 2026-09-15
Date: 2026-09-15
Amends: ADR-0013 (the delegation supporting rule, from a single permission to a role bundle, an
explicitly delegable set, and scope)
Implements: PD-057 (multiple-owner cardinality, co-owner/ownership-transfer governance, last-owner
invariant, exceptional-recovery boundary, delegation ceiling)
Reaffirms: ADR-0013 (permission registry and policy objects, never role-name checks); ADR-0023 (owner
authority is ordinary tenant authorization; provisioning and activation codes create none)
Relates to: PD-011 and PD-033 (owner visibility and boundary), PD-013 (consultant scope), PD-055
(control-plane subscription entitlement)
Traces to: MASTER_PRODUCT_SPEC.md — IDENTITY AND ROLES, CRITICAL SECURITY PRINCIPLE, CORE PRODUCT
PRINCIPLE, CORE ENGINEERING REQUIREMENTS, CONSULTANTS, SCHOOL OWNER, OWNER
Companion to: `../architecture/05-AUTHORIZATION.md` §4, §5 and §8, `../security/PERMISSION-MATRIX.md`
§3, `../testing/PERMISSION_TEST_REGISTER.md` §7.4

## Context

ADR-0013 fixes the rule that authority is a permission registry plus role bundles plus policy objects,
and never a role-name check. One of its supporting rules is deliberately short: "No principal may grant a
permission they do not hold, or outside their own scope" (ADR-0013; CRITICAL SECURITY PRINCIPLE;
`../security/PERMISSION-MATRIX.md` §3). It is stated for a single permission.

That statement is necessary and not sufficient for the delegation a school actually performs. A school
delegates by assigning a **role**, not by granting codenames one at a time - the founder requirement is
explicitly that a non-technical owner selects an existing member and a role or template, never raw
permission names. If the ceiling is enforced only when a single permission is granted, then assigning a
role bundle is the shortest path around it: an assigner who does not hold the bundle's permissions would
still create them in the assignee by assigning the role that contains them. A role name or a shipped
template would then be the thing that bypasses the invariant, which is precisely the failure mode
ADR-0013 exists to prevent.

A second gap is owner governance. PD-057 and the founder decision of 2026-09-15 settle four questions
ADR-0013 and ADR-0023 left open: whether a school may have more than one owner (it may); how an additional
owner is created or ownership is transferred (a distinct high-risk governance workflow, not ordinary role
assignment); what happens when the last owner would otherwise be removed (the last-owner invariant); and
what exceptional recovery is allowed when every legitimate owner has lost access (a separate future
high-assurance process, never an ordinary support or activation-code shortcut). ADR-0023 §6 deferred these
on purpose so they would not be improvised into Prompt 8.

This ADR records the smallest decision that closes both gaps. It clarifies ADR-0013's delegation rule and
records the owner-governance constraints that implement PD-057. It does not supersede ADR-0013, does not
amend ADR-0023, and does not create a competing authorization architecture.

## Decision

### 1. The delegation ceiling is a subset test over every permission in a bundle

Ordinary role or permission delegation is permitted only when **all** of the following hold:

1. the target permissions are a subset of the grantor's **effective** permissions;
2. the target permissions are a subset of the grantor's explicitly **delegable** permissions;
3. the target scope is a subset of the grantor's authorized/delegable scope.

Possessing a permission does not by itself imply the authority to delegate it, which is why condition 2
is separate from condition 1. Assigning a role is evaluated **permission by permission** across the whole
bundle: a role may be assigned only if every permission it contains satisfies the three conditions. A
role name, a shipped template, a system template, or a school-created custom role never bypasses the test;
every one is subject to exactly the same ceiling. Omitting the bundle-level evaluation is a
privilege-escalation defect, not a simplification.

Scope is the scope of the assignment, compared against the grantor's own authorized scope: a grantor may
not confer a broader scope than they hold, and a school-wide assignment may not be created by a grantor
whose own authority is bounded.

### 2. Non-grantable capabilities use a dedicated governance path

Some capabilities must not be grantable through ordinary role assignment at all, whatever the grantor
holds. They are reached only through their own purpose-built, high-friction workflow, or not at all. At
minimum this covers:

- creating or transferring an Owner (this ADR, §3);
- ownership-plus governance authority reserved to Owner and not copied to Administrator (PD-057);
- platform or legal branding (`../security/PERMISSION-MATRIX.md` §2; PRODUCT IDENTITY);
- standing access to restricted safeguarding or health records (ADR-0018);
- `platform.*` authority, including `platform.adjust_subscription_entitlement`, which is control-plane
  authority that a tenant Owner or Administrator can never confer (ADR-0016; PD-055);
- the higher-risk finance capabilities PD-057 names - payment/provider/bank configuration,
  void/reversal/refund-like actions, high-value expense approval above a configured threshold,
  approval-limit changes, and particularly sensitive financial exports.

Routine tenant finance operations remain delegable to appropriately authorized Bursar/Accountant/Admin
roles according to the finance permission model, so finance is not owner-only. The distinction is between
routine, delegable finance and the higher-risk capabilities that need explicit permission and workflow
treatment rather than automatic role membership.

### 3. Creating a co-owner or transferring ownership is a governance workflow

Ownership is a high-privilege tenant role, and an ordinary Administrator role assignment must never be
able to create an Owner. Creating an additional Owner or transferring ownership is a distinct governance
workflow with the following required semantics:

- an existing authorized Owner initiates the change for an intended person;
- the operation requires MFA and fresh step-up/recent authentication, and a mandatory recorded reason;
- the intended incoming Owner verifies their identity and explicitly accepts before any owner authority
  becomes usable;
- a durable audit/security event is written, with the notifications appropriate to an owner-governance
  change.

Ownership transfer must not be implemented as an unprotected `assign Owner -> remove old Owner` sequence.
The outgoing Owner is demoted or removed only through an explicit, transactionally safe governance action
of the workflow, not as a side effect of assigning the incoming Owner.

### 4. The last-owner invariant

Once a school has completed initial owner bootstrap and holds at least one active, accepted Owner,
ordinary tenant role-management operations must not leave the school with zero active accepted Owners. The
last active Owner cannot:

- revoke their own final Owner assignment;
- be removed through ordinary Admin role management;
- be demoted through ordinary role management,

unless another accepted active Owner exists.

Holding `authorization.manage_roles` through a custom role is not Owner governance identity, does not make
that role an Owner, and neither satisfies nor substitutes for the invariant. The invariant is about
accepted Owners, not about which role happens to contain the role-management permission.

During initial PROVISIONED/onboarding bootstrap there is, by design, no established Owner yet; ADR-0023
governs that transition from no established Owner to the first accepted Owner, and this invariant applies
once that bootstrap has completed.

### 5. Owner-to-Administrator and Administrator-to-operational delegation

An authorized Owner may assign the normal Administrator role, and permitted operational roles - Teacher,
Librarian, HOD, Accountant/Bursar and other approved or configured tenant roles - to an existing
appropriate school member, subject to the ceiling in §1. A person may hold more than one such role at once;
multiple simultaneous assignments on one membership are the supported representation, and hard-coded
combination role names are still forbidden.

An Administrator receives the permissions contained in the approved or configured Admin role and does not
automatically receive Owner governance authority, ownership-transfer authority, `platform.*` authority,
ZayClass SaaS entitlement authority, standing restricted safeguarding/health access, or every high-risk
financial permission. The Owner's complete permission set is not copied to Administrator.

Job title remains descriptive school data and never becomes the authorization predicate; delegation
selects a member and a role or template, and authorization resolves to registered codenames through the
policy layer (ADR-0013).

### 6. Owner authority remains ordinary tenant authorization

This ADR adds no parallel owner path. Owner authority is an active `SCHOOL_MEMBERSHIP` carrying a
`ROLE_ASSIGNMENT` of registered permission codenames, resolved through the policy layer exactly as any
other principal (ADR-0023 §4; `../architecture/05-AUTHORIZATION.md` §8). Multiple owners are multiple such
assignments, not a flag, a name comparison, or a special principal type.

### 7. Role changes are sensitive, revocable and interpretable

Sensitive role and permission changes use the controls already specified: MFA to hold a sensitive
permission, fresh step-up to exercise it, a mandatory recorded reason, and durable audit/security
evidence, with notification to the affected user and, where appropriate, to owners
(`../architecture/10-AUDIT.md` §10; `../security/PERMISSION-MATRIX.md` §3). Important `RoleAssignment`s are
revoked or ended rather than silently hard-deleted, and revocation takes effect immediately while the
historical privilege-change evidence remains (ADR-0017; ADR-0007). Audit records reference stable
codenames, so history stays interpretable after a role is renamed (ADR-0013).

### 8. Exceptional recovery is separate and high-assurance

Recovery when every legitimate owner has lost access is a separate future high-assurance process with its
own decision, approver and audit. Ordinary support, support impersonation, and possession of a School
Activation Code are never an automatic ownership-recovery mechanism, and the platform/tenant plane
separation of ADR-0016 is preserved in every case (ADR-0023 §6).

## Consequences

Positive:

- The delegation ceiling is now closed at the level a school actually delegates, so assigning a role is no
  more permissive than granting its permissions one at a time.
- A role name or template can no longer be the mechanism that bypasses the invariant, which keeps custom
  roles safe by construction (ADR-0013).
- Owner cardinality, transfer and the last-owner rule are recorded, so the first implementation has a
  stated basis instead of an improvised one, and ADR-0023 §6's deferral is honoured rather than ignored.
- The separation between routine delegable finance and higher-risk finance is stated, so neither
  "all finance is owner-only" nor "any Admin can configure payment providers" is the default.

Negative, and accepted:

- The three-condition subset test is more work than an owner/adjustor/role-name comparison, and it must be
  enforced in the service layer with evaluated permission sets rather than a view-level check.
- Condition 2 requires an explicit delegable-permission concept distinct from possession, which is another
  registry attribute to curate and test, and an over-broad delegable set would quietly defeat the ceiling.
- The last-owner invariant adds a pre-condition to role revocation that must be evaluated
  transactionally, or two concurrent revocations could each believe another owner remains.
- A distinct ownership-transfer workflow is more than reassigning a role, and the recipient-acceptance
  step means a transfer is not instantaneous.
- This ADR alone does not make any of it operational. The delegation service, the transfer workflow, the
  delegable-permission metadata and their tests do not exist yet; until they do, this document records a
  decision and nothing runs.

## Alternatives considered

| Alternative | Rejected because |
|---|---|
| Keep the ceiling at single permissions only | Assigning a role bundle becomes the shortest escalation path; a role name would be the bypass ADR-0013 exists to prevent |
| Treat possession as implying delegation | Some high-risk capabilities should never be delegable by an ordinary role holder, however senior; possession and delegability are different questions |
| Let an Administrator assign the Owner role | It makes ordinary role management a path to owner authority, which PD-057 and ADR-0023 forbid |
| Model co-owners as a special flag or principal type | Directly contrary to ADR-0013 and ADR-0023 §4; a flag is a parallel authority path and breaks renaming and custom roles |
| Allow deleting a `RoleAssignment` row | Privilege-change history must survive (ADR-0007; ADR-0017); revocation ends the assignment without destroying the record |
| Insert an exactly-one-owner constraint | The founder decision of 2026-09-15 approves multiple legitimate owners; the invariant is "never zero", not "exactly one" |
| Let support or an activation code restore ownership | It makes support or a bearer code the identity authority and collapses the plane separation of ADR-0016 (ADR-0023 §5, §6) |
| Make all finance owner-only | It contradicts the product model and pushes routine work onto the owner; routine finance is delegable, only higher-risk finance is reserved |

## Verification

Register rows citing ADR-0024 in `../testing/` carry the automated obligations; this section states the
properties a reviewer must be able to observe. It is written while the delegation and transfer workflows
are a specification and no test exists, per the honesty rule in `../../AGENTS.md` §5.

- A role may be assigned only when every permission it contains is within the grantor's effective
  permissions, within the grantor's explicitly delegable permissions, and within the grantor's scope; a
  role name or template does not bypass the test (`PRM-078`).
- An Administrator cannot assign the Owner role or any capability reserved to the dedicated governance
  path, and an Owner's full permission set is not copied to Administrator (`PRM-078`; PD-057).
- Creating a co-owner or transferring ownership requires an existing authorized Owner, MFA, fresh
  step-up, a mandatory reason, the incoming Owner's explicit acceptance, and a durable audit event; it is
  not reachable through ordinary role assignment (`PRM-079`).
- Once a school has an accepted active Owner, no ordinary role-management operation leaves it with zero
  accepted active Owners, and a custom role holding `authorization.manage_roles` does not satisfy the
  invariant (`PRM-080`).
- A pending or unaccepted owner invitation, an activation code, support access or support impersonation
  restores no owner authority, and the initial transition from no owner to the first owner remains
  governed by ADR-0023 (`PRM-075`, `PRM-076`, `PRM-077`).
- A `RoleAssignment` is revoked or ended rather than hard-deleted, and audit entries reference stable
  permission codenames so they remain interpretable after a role is renamed (ADR-0007; ADR-0013; ADR-0017).
- No code compares a role name, consults `is_superuser`, or reads an `is_owner`/`is_admin`-shaped attribute
  in an authorization decision (ADR-0013).
