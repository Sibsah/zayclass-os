# ADR-0003 — Shared-schema multi-tenancy with PostgreSQL RLS

Status: Accepted 2026-09-03 (`../architecture/14-ACCEPTANCE-CRITERIA.md` §7)
Date: 2026-09-02
Traces to: MASTER_PRODUCT_SPEC.md — MULTI-TENANCY, CRITICAL SECURITY PRINCIPLE, TESTING, ARCHITECTURAL HIERARCHY

## Context

"Every tenant-owned object must be associated with the appropriate tenant scope. School A must
never access School B's students, parents, staff, questions, results, documents, chats, files,
financial information, configurations, analytics. Tenant isolation must be enforced server-side.
Consider PostgreSQL Row Level Security for appropriate defense-in-depth in addition to application
authorization." (MULTI-TENANCY)

"School A cannot access School B" is the first mandatory test in the spec (TESTING), and a
cross-tenant breach in a platform holding children's records is an existential business event, not
a bug.

The target scale is thousands of schools on one deployment. That number is what eliminates the
per-tenant isolation options.

## Decision

One database, one schema. Every tenant-owned table carries a non-nullable `school_id`. The School
is the tenant boundary. Isolation is enforced by two independent mechanisms:

1. **Application scoping.** Tenant-owned models inherit a base whose default manager requires a
   bound tenant context and applies the tenant filter automatically. A query with no bound tenant
   raises rather than returning all rows. Writes with a mismatched `school_id` raise.
2. **PostgreSQL Row Level Security.** RLS policies on tenant tables filter on a session variable
   set at connection checkout. The application database role cannot bypass RLS.

Both must fail simultaneously for data to leak. An escape hatch manager exists for platform
aggregation and migrations, restricted to `control_plane` and management commands by an
architecture test, and audited when it reads tenant data.

Details in `../architecture/03-TENANCY.md`.

## Consequences

Positive:

- One migration path, one backup, one connection pool, one set of indexes. Operationally tractable
  at thousands of tenants.
- Platform-wide aggregation for the control plane is a normal query rather than a distributed
  fan-out.
- Defense in depth as the spec requests. A forgotten filter in one selector does not become a
  breach, because RLS still applies.
- New tenant provisioning is a row insert, not a schema or database creation with its own
  migration state.

Negative, and accepted:

- The tenant boundary lives inside the database rather than at a network or schema boundary. This
  is the central residual risk, recorded as TB6 in `../security/THREAT-MODEL.md`.
- Per-tenant restore is harder. Recovering one school requires extraction from an isolated restore
  rather than restoring that school's database (`../deployment/BACKUP-AND-DR.md` §7).
- Noisy neighbours are possible. Mitigated by statement timeouts, pagination caps, per-tenant job
  and storage quotas, and queue isolation.
- Every tenant-scoped index must lead with `school_id` or the query planner will scan across
  tenants. This is an index-design obligation, not an optional optimization.
- RLS adds a small per-query cost and a hard operational requirement: the session variable must be
  set on every connection, including in workers. A connection that fails to set it must fail
  closed.

## Alternatives considered

| Alternative | Rejected because |
|---|---|
| Database per school | Thousands of migration targets, connection pools and backup jobs. Cross-tenant reporting becomes a distributed query problem. Provisioning latency. Operationally unworkable at the stated scale |
| Schema per school | Same migration multiplication in cheaper form. PostgreSQL degrades with very large schema counts. Shared reference data and platform aggregation become awkward |
| Tenant column with no RLS | One forgotten filter is a cross-tenant breach. The spec explicitly asks for defense in depth |
| RLS with no application scoping | A connection that fails to set the session variable, or a policy gap, would silently expose everything. One mechanism is not defense in depth |
| Tenant boundary at Organization | Makes every single-school customer pay for a rare case, and an organization compromise would expose all member schools at once (ADR-0004) |

## Verification

These tests gate release:

- Every tenant-owned model inherits the tenant base and has a non-nullable `school_id`.
- A query with no bound tenant raises.
- A write with a mismatched `school_id` raises.
- With RLS active and the application scoping deliberately disabled in a test harness, cross-tenant
  reads still return nothing. This proves the second layer independently, which is the only way to
  know defense in depth actually exists.
- The application role cannot disable RLS.
- Per-resource isolation tests: for every API resource, School A cannot read or write School B's
  object by id.

## Revisit when

A specific tenant demands physical isolation for contractual or regulatory reasons. The likely
answer then is a separate deployment for that tenant rather than reworking the model, since the
code is tenancy-aware either way.
