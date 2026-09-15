# ADR-0013 — Permission registry and policy objects, never role-name checks

Status: Accepted 2026-09-03 (`../architecture/14-ACCEPTANCE-CRITERIA.md` §7), amended by ADR-0024
Date: 2026-09-02
Traces to: MASTER_PRODUCT_SPEC.md — IDENTITY AND ROLES, CRITICAL SECURITY PRINCIPLE, CORE PRODUCT PRINCIPLE, CORE ENGINEERING REQUIREMENTS, CONSULTANTS

## Amendment

**ADR-0024** extends the delegation rule in the Decision below. As written here, "No principal may grant
a permission they do not hold, or outside their own scope" is stated for a single permission. ADR-0024
evaluates it **permission by permission across a whole role bundle** and adds two conditions: the target
permissions must also be a subset of the grantor's explicitly **delegable** permissions, and the target
scope must be a subset of the grantor's authorized/delegable scope. A role name, a shipped template or a
custom role never bypasses the test, and every custom role is subject to exactly the same ceiling.
ADR-0024 also records the owner-governance constraints that implement PD-057 - multiple owners, owner
creation and transfer as a distinct governance workflow, and the last-owner invariant. The reasoning in
this ADR is unchanged and remains legible next to the amendment.

## Context

"Do not derive authorization merely from job-title strings. Permissions must support scopes."
(IDENTITY AND ROLES)

"The platform defines capabilities; the school defines its structure." (CORE PRODUCT PRINCIPLE)
Consultant permissions and management titles are on the list of things that must not be hard-coded.

"Repeating permission logic throughout views" is named as a failure to avoid
(CORE ENGINEERING REQUIREMENTS), and every sensitive operation must validate authentication, tenant,
role, permission, scope, object authorization, workflow state and business invariants
(CRITICAL SECURITY PRINCIPLE).

The failure mode this prevents is specific and extremely common: `if user.role == "Principal"`. Once
that appears, the shipped role names become load-bearing, a school that renames "Principal" to "Head
Teacher" silently loses access, custom roles become impossible, and authorization logic scatters
across views where it cannot be audited or tested coherently.

## Decision

Authorization is expressed through three artifacts and nothing else.

1. **A permission registry.** Every permission is declared in the owning domain's
   `permissions.py` with: stable codename `<domain>.<action_object>`, scope kind, sensitivity
   (whether MFA is required to hold it), step-up requirement, and a human-readable description shown
   in the school's own permission UI. The registry is the single source of truth; the shipped matrix
   in `../security/PERMISSION-MATRIX.md` is generated from and diffed against it.

2. **Roles as bundles.** A `Role` is a school-named collection of permissions. Authority comes from
   the permissions inside it, never from its name. Role templates ship as seed data covering the
   sixteen tenant templates in `../security/PERMISSION-MATRIX.md` §1 and the three platform
   templates in §14. The spec lists twenty names; Organization owner is the remaining tenant name
   and has no short code. Templates exist purely to make onboarding fast. Every school may rename,
   split, merge or create roles.

3. **Policy objects.** Each domain owns `policies.py`. A policy is a function of principal, action and
   object returning allow or deny with a reason. Services call policies. The same policy is used by
   selectors for list filtering, so a collection endpoint cannot return an object the detail endpoint
   would refuse.

Supporting rules:

- No code compares a role name. An architecture test greps for exactly this pattern.
- Scope is derived from real relationships — `TeacherAssignment`, `ClassTeacherAssignment`,
  `GuardianRelationship`, department assignment — never asserted by the client.
- No principal may grant a permission they do not hold, or outside their own scope.
- The API layer may declare a coarse permission for early rejection; the service remains
  authoritative. Deliberate defense in depth, not duplicated logic.
- A permission referenced but unregistered fails CI. A registered permission never enforced anywhere
  also fails CI, because a dead permission creates false assurance in the school's UI.

Details in `../architecture/05-AUTHORIZATION.md`.

## Consequences

Positive:

- Custom roles work by construction, which is a hard product requirement rather than a feature.
- Consultant scope becomes exactly what the spec demands: an explicitly enumerated permission set
  with sensitive scopes off by default (CONSULTANTS).
- Authorization is testable in isolation, without HTTP, because policies are pure with respect to
  their inputs.
- The school's permission screen can be generated from the registry, so what an administrator sees
  matches what the server enforces.
- Renaming a role is a cosmetic operation with no security effect.
- Audit records reference stable codenames, so history stays interpretable even after a school
  reorganizes its roles.

Negative, and accepted:

- More indirection than a role check. Reading the code requires knowing which permission governs an
  operation. Mitigated by the registry being a single readable inventory.
- The permission catalogue is large and must be curated. An over-fragmented catalogue is unusable for
  the administrator who has to configure it; granularity is a design decision per domain, not a
  reflex.
- Role templates still need sensible defaults, and those defaults carry judgement about what a
  Nigerian school probably wants. They are defaults only, and the matrix documents them so they can
  be challenged.
- Scope resolution requires a query per decision. Cached per request, with invalidation on assignment
  changes.

## Alternatives considered

| Alternative | Rejected because |
|---|---|
| Role-name checks | Prohibited by the spec; breaks custom roles and renaming; scatters logic; unauditable |
| Django's built-in permission framework alone | No scoping, no object-level decisions, no sensitivity or step-up metadata, no per-tenant role definitions |
| A generic policy engine with an external policy language | Powerful, and adds a second language and runtime for a system whose authorization is well expressed in typed Python close to the domain |
| Attribute-based access control throughout | Flexible to the point of being hard to reason about or test exhaustively. The registry plus scoped policies covers the required cases with far better testability |
| Permission checks in views only | Bypassable from tasks, commands and other interfaces; exactly the anti-pattern the spec names |

## Verification

- No comparison against a role name anywhere in the codebase.
- Every permission referenced in a policy exists in the registry, and vice versa.
- Shipped role templates match `../security/PERMISSION-MATRIX.md` exactly.
- Sensitive permissions cannot be held without MFA; step-up permissions cannot be exercised without
  fresh step-up.
- List and detail authorization agree for every resource.
- No principal can grant a permission they lack, or outside their scope.
- Renaming a role changes no access.
- "Consultant cannot access disabled scope" (TESTING) passes on both list and detail endpoints.
