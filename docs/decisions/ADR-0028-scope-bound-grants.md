# ADR-0028 — A grant's scope confines its bundle, and the scope layer is enforced at read

Status: Accepted — founder sign-off 2026-09-23
Date: 2026-09-23
Decides: how a scope attached to a role assignment or permission grant confines the authority it carries,
and where the scope layer of the seven-layer check is enforced
Reaffirms: ADR-0013 (authority is registered codenames with scopes, never a role name); ADR-0024 (the
delegation ceiling, whose condition 3 already refuses to widen a scoped grant); the CRITICAL SECURITY
PRINCIPLE (seven layers validated server-side); ADR-0003 (tenant boundary at application *and* database)
Relates to: `../architecture/05-AUTHORIZATION.md` section 2 (layers) and section 5 (scope kinds);
`domains/enrollment/permissions.py` (the recorded residual that the kernel does not yet filter by
class/student scope); `../security/PERMISSION-MATRIX.md` section 1 (the `S` cell: in the template by
default, but only within the holder's scope)
Traces to: MASTER_PRODUCT_SPEC.md — IDENTITY AND ROLES, CRITICAL SECURITY PRINCIPLE, MULTI-TENANCY
Companion to: `../testing/PERMISSION_TEST_REGISTER.md` PRM-004 and PRM-014

## Context

The seven-layer check is declared, and six of its layers are enforced by `evaluate_layers`
(`platform_core/authorization/policies.py`): authentication, tenant, role, permission, object-school and
workflow. The fifth layer, **scope**, is declared but not enforced on read. `PermissionSpec.scope_kind`
names the object a permission acts on (`none`, `class`, `student`, `department`, `campus`,
`subject_offering`, `custom`), and `../security/PERMISSION-MATRIX.md` marks a scoped default with `S`, but
`load_tenant_permissions` flattens every assignment to a `frozenset[str]` and discards `scope_ref`. A
principal who holds a permission only within one class therefore reads as if they held it school-wide.

The primitive already exists and is already trusted elsewhere. `RoleAssignment.scope_ref` and
`PermissionGrant.scope_ref` are nullable UUIDs. The delegation ceiling reads them: `_unscoped_codenames`
(`domains/enrollment/delegation.py`) treats `scope_ref IS NULL` as school-wide, and `evaluate_delegation`
condition 3 refuses to delegate a scope-kind permission the grantor does not hold unscoped. So the write
path already refuses to *widen* a scoped grant; the read path is where the scope is lost. That asymmetry
is the defect this ADR closes.

Concretely, `domains/enrollment/permissions.py` records the residual: `enrollment.view_student_list`
(`scope_kind="class"`) and `enrollment.view_student_profile` (`scope_kind="student"`) are declarative
only, and a teacher holding them reaches every student. The founder's requirement is that a teacher sees
their own class, their colleagues and the proprietor — the last delivered by the Teacher template's new
`staff.view_directory` grant (migration `authorization/0005_teacher_directory_grant`).

## Decision

### 1. A grant carries its scope on `scope_ref`

`RoleAssignment.scope_ref` and `PermissionGrant.scope_ref` are the scope binding. `NULL` means
school-wide. A non-null value names one scope object by id; the *meaning* of that id is the permission's
`scope_kind`, resolved by the owning domain, never by the kernel.

### 2. Authority stays additive, and scoping only narrows

A codename held by any unscoped grant is school-wide. A codename held *only* by scoped grants is confined
to the union of their scope objects. Holding the same codename both unscoped and scoped is school-wide: an
extra scoped grant never removes an unscoped one. A scoped grant can therefore only narrow authority, never
widen it, which is the read-side counterpart of the delegation ceiling's condition 3.

### 3. The principal carries the confinement as `scoped_permissions`

`Principal` gains `scoped_permissions: Mapping[str, frozenset[UUID]]`, containing only the codenames the
principal holds *solely* within scopes, mapped to their scope object ids. `Principal.permissions` remains
the flat union of every held codename, so existing callers and the security-context payload are unchanged;
a codename absent from `scoped_permissions` is school-wide. `load_tenant_permissions` keeps its signature;
a sibling `load_tenant_authorization` resolves both sets from the same rows so the two can never disagree.

### 4. The scope layer is checked in `evaluate_layers`

`evaluate_layers` gains `scope_object_id: UUID | None = None`. For a codename absent from
`scoped_permissions` the check is unchanged. For a scoped-only codename it is allowed only when
`scope_object_id` is one of its scope objects; a missing or non-matching object is refused as the
non-disclosing not-found, so the check cannot be used to probe for objects outside the scope.

A collection read (list, search, export) is not a single-object check. Its caller passes
`scope_object_id=None` with an explicit `allow_scoped=True`, and must then restrict the queryset to the
scope objects it read from the principal. A caller that neither names a scope object nor opts into
filtering is refused, so forgetting the filter fails closed rather than open.

### 5. The domain owns the scope-kind to object mapping

The kernel never maps a student to a class, a class to a campus, or a permission to an object kind. For
`enrollment.view_student_list` (`class`) the enrollment domain filters placements by the scope ids and
narrows `view_student_profile` for a scoped staff principal to students enrolled in a scoped class.
`scope_kind` stays the declaration; the domain resolves ids.

## Alternatives considered

* **A domain-only class-scope codename** (for example `enrollment.view_class_students` granted to Teacher):
  rejected. It diverges from the `class` scope the registry and the matrix already declare, and it does not
  generalise to campus, department or subject-offering scopes that other modules will need.
* **Unscoped means no authority** (a scoped-only principal is denied outright): rejected. It breaks the
  additive rule, strands every existing unscoped assignment, and contradicts the delegation layer, which
  already treats `scope_ref IS NULL` as school-wide.
* **Enforcing the scope in each service by hand, with no kernel layer**: rejected. It is the same defect
  again in a different place — a layer that lives in prose and per-service guesses rather than one
  enforced decision.

## Consequences

* A school can now bind a grant to a class, and the confinement is enforced on every read, not just at
  delegation. PRM-004 and PRM-014 become testable and are the register rows this ADR carries.
* The assignment and invitation flows must be able to *set* `scope_ref`; `assign_responsibility` and the
  staff-invitation acceptance path currently always write `scope_ref = NULL`, so a teacher is school-wide
  until that path carries a scope. That is a named follow-up, not a claim this ADR makes.
* Consultant-scope rows PRM-022, PRM-023 and SEC-004 stay gated on the consultant module
  (`authorization.scope`), which is not part of this decision; this ADR must not be read as covering them.
* Nothing here is operational until the kernel change and the domain wiring land with passing tests. Until
  then, and while `B-08` is narrowed, no reviewer or document may describe scope enforcement as satisfied.

## Verification

The register rows below carry the automated obligations; this section states the properties a reviewer
must observe once the kernel change and the domain wiring land. Until then they are obligations, not
claims, and PRM-004 and PRM-014 stay inert while the `authorization.scope` capability is absent.

- A codename held only within a scope is refused when the operation names no matching scope object, and
  allowed only when it names one of its scope objects (PRM-004).
- A role assignment carrying a scope confines every permission in its bundle to that scope; the same
  bundle assigned with no scope stays school-wide (PRM-014).
- A scoped grant never widens an unscoped one: authority is the union, and a scoped assignment only
  narrows it (PRM-014; ADR-0024 section 1).
- A collection read by a scoped-only holder fails closed when the caller does not apply the scope filter
  (PRM-004).
