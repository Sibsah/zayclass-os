# ADR-0004 — Group membership does not inherit school access

Status: Accepted 2026-09-03 (`../architecture/14-ACCEPTANCE-CRITERIA.md` §7)
Date: 2026-09-02
Traces to: MASTER_PRODUCT_SPEC.md — ARCHITECTURAL HIERARCHY, MULTI-TENANCY, TARGET DOMAIN HIERARCHY, CRITICAL SECURITY PRINCIPLE

## Context

The hierarchy is "Platform → Organization/School Group → School → Campus → ..."
(TARGET DOMAIN HIERARCHY). Some customers are school groups with several member schools and a
proprietor or group executive who legitimately needs a consolidated view.

The tempting implementation is inheritance: a principal with a role at the Organization
automatically has that role at every school beneath it. This reads naturally and is how many
systems model hierarchy.

It is also how a single compromised group account becomes a breach of every member school at once,
and it conflicts with the absolute framing of "School A must never access School B's data"
(MULTI-TENANCY). An organization-level grant is a standing cross-school grant by another name.

## Decision

Access is granted per school. Membership is the unit of access, and there is one membership per
school. Organization membership conveys **no** access to any school's data by itself.

Group-level visibility is expressed as:

1. A principal holding explicit memberships at each school they may see, each with its own
   permissions and scopes.
2. Consolidated group reporting served from permission-filtered aggregates that include only the
   schools where the principal holds the relevant permission. A group executive with access to
   three of five schools sees a total for three, clearly labelled as such rather than silently
   partial.

Granting a group principal access to a member school is an explicit, audited act at that school. A
newly added member school does not automatically become visible to existing group principals.

The tenant boundary stays at School (ADR-0003). Organization is a grouping attribute, optional and
nullable.

## Consequences

Positive:

- A compromised group account is bounded by its explicit grants, not by the size of the group.
- The isolation invariant stays absolute and testable. There is no "except when organizations are
  involved" clause in the tenancy tests, which is exactly the kind of exception that later becomes
  a breach.
- Each school retains visibility into who from the group has access, and can see it in audit.
- Adding a school to a group is not a security event.

Negative, and accepted:

- Administrative overhead for genuine groups. Onboarding a group executive means granting access at
  each school rather than once. Mitigated with a bulk grant operation that creates individual
  audited memberships — convenience in the UI, explicitness in the data.
- Group-wide totals require permission-aware aggregation rather than a simple query. More code, and
  correct behaviour.
- A group owner may find this friction surprising, since they consider all the schools theirs. The
  countervailing consideration is that a member school's staff, parents and children have a
  legitimate interest in access being explicit and visible. That interest wins.

## Alternatives considered

| Alternative | Rejected because |
|---|---|
| Organization role inherits into all schools | One compromised account exposes every member school; contradicts the absolute isolation requirement; new schools silently widen existing access |
| Organization as the tenant boundary | Every single-school customer pays the complexity; blast radius of any defect becomes the whole group; conflicts with per-school subscription, branding and configuration |
| Organization grant with a per-school opt-out | Default-allow with exceptions. The spec's posture is deny by default, and opt-out lists are forgotten |
| No group support at all | Ignores a real market segment the spec explicitly anticipates ("Multi-country institutions", "Multi-campus groups") |

## Verification

- An Organization membership alone yields no access to any school's data, in both list and detail
  endpoints.
- Group aggregate reporting includes only permitted schools and labels the coverage.
- Adding a school to an organization grants nobody new access.
- Granting group access to a school produces an audit record visible to that school.
