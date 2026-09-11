# ADR-0016 — Separate control plane identity and permission namespace

Status: Accepted
Date: 2026-09-02
Decides: C-04 in part, jointly with `../architecture/05-AUTHORIZATION.md` §8
Implements: PD-033
Traces to: MASTER_PRODUCT_SPEC.md — PLATFORM/PROGRAMMER DASHBOARD, PLATFORM SUPPORT, PLATFORM SECURITY TEST, AUDIT LOGGING, CRITICAL SECURITY PRINCIPLE

## Context

"Platform support/programmers must NOT automatically have unrestricted access to customer data."
(PLATFORM/PROGRAMMER DASHBOARD)

"Do NOT make 'programmer' synonymous with 'can secretly read every school's data.'"
(PLATFORM/PROGRAMMER DASHBOARD)

Support access must be "Explicit, Reason-required, Time-limited, MFA protected, Audited, Visibly
indicated when impersonating." (PLATFORM SUPPORT)

And a mandatory test: "A compromised ordinary tenant user must not automatically become a platform
administrator." (PLATFORM SECURITY TEST)

The natural Django implementation — `is_staff` and `is_superuser` on the same user model, with Django
admin as the operator console — fails every one of these requirements. `is_superuser` bypasses
permission checks by design, gives unrestricted read across all tenants with no reason, no time limit
and no visible indication, and puts the operator console on the same authentication surface as a
parent's login. A single privilege-escalation bug in tenant code would then reach the platform.

There is also a converse risk, less often considered: a platform administrator should not be able to
quietly hold tenant-level roles either. Privilege must not flow in either direction by accident.

## Decision

The control plane is a separate identity domain with a separate permission namespace, and tenant access
by platform staff is a deliberate, bounded, audited grant.

Terminology: the principal type this decision names `PlatformUser` is the same concept as
`PlatformPrincipal` / `PLATFORM_PRINCIPAL` in architecture and the ERD. `PlatformPrincipal` is the
canonical name in architecture documents. The type is not a tenant `User`. This note does not amend
the design.

1. **Separate principal type.** A `PlatformPrincipal` (`PlatformUser` in the original wording of this
   decision) is not a tenant `User`. Neither type can hold the other's permissions. There is no
   attribute, group or flag on a tenant user that confers platform authority.
2. **Separate permission namespace.** Platform permissions are `platform.*` and are registered in the
   platform registry, disjoint from tenant permissions (ADR-0013). No tenant role template can
   reference a `platform.*` permission; CI enforces this.
3. **Django superuser is not the operator model.** `is_superuser` is not used as an authorization
   mechanism anywhere. Django admin is not the operator console for customer data; the control plane is
   a purpose-built surface with its own explicit permissions.
4. **Platform authority does not imply tenant data access.** Managing subscriptions, plans,
   provisioning, domains and operational health requires no access to student records, results or exam
   content. These are separate permissions and the default is no customer-data access.
5. **Tenant access is a grant, not a role.** A `SupportAccessGrant` requires: a named target tenant, a
   stated reason, a scope, an expiry, MFA at the time of request, and approval where sensitivity
   requires it. It expires automatically; it is never open-ended.
6. **Impersonation is visibly indicated** in the UI for the duration, and every action taken under a
   grant is audited with both the platform actor and the grant reference, so the audit trail answers
   "who actually did this, and under what authority".
7. **Grants are visible to the school.** The tenant can see that platform access occurred, when, by
   whom in role terms, and why. This is the difference between support access and secret access, and it
   is the point of the requirement.
8. **Highly sensitive actions are excluded from support access.** Result amendment, publication,
   permission grants and financial adjustments are not available under a support grant, regardless of
   platform authority (PLATFORM SUPPORT: "Restrict highly sensitive actions"). Restricted-category
   records are unreachable under any grant (ADR-0018).
9. **Separate authentication surface** — distinct login path, mandatory MFA for all platform users, and
   stricter session policy than tenant sessions.
10. **Cross-plane escalation is structurally impossible.** No code path promotes a tenant user to a
    platform user. Creating a platform user is a platform-permissioned, audited operation.
11. **A support grant is the only cross-tenant read path in V1** (PD-033). No tenant principal has one,
    including an owner of a multi-school organization (`../architecture/05-AUTHORIZATION.md` §8). Keeping
    it to a single, audited, expiring mechanism means cross-tenant access has one implementation to
    review rather than two.

## Consequences

Positive:

- Satisfies the mandatory platform security test structurally: there is no privilege path from a
  compromised tenant account to platform authority.
- Support can do its job without standing access to children's records, which is both the spec's
  requirement and the right default for a system holding data about minors.
- Every platform touch of customer data has a reason, an expiry and an audit record, so a school can be
  told exactly what happened.
- Reduces insider-risk exposure: no individual holds silent access to all tenants.
- Compromise of a platform account still does not yield unrestricted customer data without creating
  visible, audited grants.

Negative, and accepted:

- Two identity systems to build and maintain, including two authentication flows and two permission
  registries. This is the cost of the guarantee, and the spec requires the guarantee.
- Support is slower. An engineer diagnosing a live problem must request access with a reason and wait
  for expiry-bounded approval where required. During an outage affecting a paying customer this will
  feel like an obstacle, and there must be a defined break-glass path that is itself audited,
  time-boxed and reviewed after the fact — not an unlogged bypass.
- Debugging tenant-specific issues without standing data access requires better observability: good
  structured logs and error reporting that do not themselves leak the customer data the grant system
  is protecting. That is a real design constraint on logging.
- Losing Django admin as a general-purpose operator tool means building control plane screens
  deliberately. This is a benefit for safety and a cost in effort.
- Platform staff cannot also hold tenant roles on the same account, so an operator who is genuinely
  also a school user needs two accounts. Correct, and occasionally inconvenient.

## Alternatives considered

| Alternative | Rejected because |
|---|---|
| `is_superuser` on the tenant user model | Bypasses all permission checks; no reason, expiry, visibility or scoping; shared authentication surface with parents. Fails the mandatory test |
| A "platform admin" tenant role | Puts platform authority in the tenant permission space, so a tenant-side escalation bug reaches the platform |
| Same user model with a plane discriminator | One bug in the discriminator check collapses the boundary. Separate types make the boundary a type error rather than a logic error |
| Standing read-only access to all tenants for support | Directly contradicts "Do NOT make 'programmer' synonymous with 'can secretly read every school's data'". Read access to a child's record is not innocuous |
| Database-level access for support instead of application access | No audit, no tenant visibility, no scoping, and bypasses RLS. Strictly worse |
| Django admin as the control plane | Not designed for scoped, reason-bound, time-limited cross-tenant access; too easy to expose more than intended |

## Verification

These gate release:

- "A compromised ordinary tenant user must not automatically become a platform administrator"
  (PLATFORM SECURITY TEST) — no attribute change on a tenant user grants platform authority.
- No tenant role template references a `platform.*` permission.
- `is_superuser` is not consulted in any authorization decision.
- A platform user without a grant cannot read tenant student, result or exam data.
- A grant without a reason, without MFA, or without an expiry cannot be created.
- An expired grant denies access immediately.
- Actions under a grant are audited with actor, grant reference and reason.
- The affected school can see that access occurred.
- Restricted sensitive actions are refused under a support grant even for the highest platform
  authority.
- Safeguarding and health content is unreachable under any support grant (ADR-0018).
- Impersonation is visibly indicated throughout its duration.
- No tenant principal, including an owner holding roles in two schools, can read across tenants
  (PD-033).
