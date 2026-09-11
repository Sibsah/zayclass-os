# 03 — Tenancy Strategy

Status: Proposed
Traces to: MASTER_PRODUCT_SPEC.md — MULTI-TENANCY, ARCHITECTURAL HIERARCHY, CRITICAL SECURITY PRINCIPLE, TESTING

## 1. Requirement

"Every tenant-owned object must be associated with the appropriate tenant scope. School A
must never access School B's students, parents, staff, questions, results, documents,
chats, files, financial information, configurations, analytics. Tenant isolation must be
enforced server-side. Consider PostgreSQL Row Level Security for appropriate defense-in-depth
in addition to application authorization. Never depend solely on frontend hiding."
(MULTI-TENANCY)

The first required test in the spec is "School A cannot access School B" (TESTING).
This is the highest-severity property in the system.

## 2. Isolation model: shared schema, tenant column, plus RLS

Selected: one database, one schema, `school_id` on every tenant-owned table, defended by
both application-level scoping and PostgreSQL Row Level Security. Recorded as ADR-0003.

Rejected alternatives:

| Option | Why rejected |
|---|---|
| Database per school | Thousands of databases means thousands of migration targets, connection pools and backup jobs. Cross-tenant platform reporting becomes a distributed query problem. Operationally unworkable at the stated scale. |
| Schema per school | Same migration multiplication in a slightly cheaper form. PostgreSQL degrades with very large schema counts. Shared reference data and platform aggregation become awkward. |
| Tenant column only, no RLS | One forgotten `.filter(school=...)` is a cross-tenant breach. The spec explicitly asks for defense in depth. |
| RLS only, no application scoping | RLS misconfiguration or a connection that fails to set the session variable would silently expose everything. Two independent mechanisms must both fail before data leaks. |

The chosen model gives one migration path, one backup, one connection pool, feasible
platform aggregation, and two independent enforcement layers.

## 3. Tenant boundary definition

The **School** is the tenant. `school_id` is the isolation key on every tenant-owned row.

- Organization sits above the boundary and is optional (`school.organization_id` nullable).
  Group-level visibility is expressed as a principal holding grants at several schools, not
  as a widened tenant boundary.
- Campus sits below the boundary and is optional (`campus_id` nullable where meaningful).
  Campus is a sub-scope for authorization, never a separate tenant.

```mermaid
graph TB
    P["Platform — above all tenants"]
    O["Organization — optional grouping"]
    S1["School A — TENANT BOUNDARY"]
    S2["School B — TENANT BOUNDARY"]
    C1["Campus A1"]
    C2["Campus A2"]

    P --> O
    O --> S1
    O --> S2
    S1 --> C1
    S1 --> C2

    S1 -.->|"never"| S2
```

Rationale for placing the boundary at School rather than Organization: most customers are
single independent schools. Isolation, subscription, branding, configuration and
authorization all attach naturally to a school. Putting the boundary at Organization would
make every school pay the complexity cost of a rare case, and would mean an organization
compromise exposes every member school at once (ADR-0004).

## 4. Layer one: application-level scoping

Every tenant-owned model inherits from a tenant base:

```text
platform_core.tenancy.models.TenantOwnedModel
    school = FK(School, on_delete=PROTECT, null=False, db_index=True)
    objects = TenantScopedManager()      # requires bound tenant context
    all_tenants = UnscopedManager()      # explicit, audited, restricted use
```

Properties:

1. `objects` raises if no tenant context is bound. A query cannot accidentally run
   untenanted; it fails loudly instead of returning everything.
2. `objects` automatically applies `WHERE school_id = <bound tenant>`. Developers do not
   remember to filter; they cannot avoid it.
3. `all_tenants` exists because platform aggregation and migrations genuinely need it. Its
   use is restricted to `control_plane` and management commands, checked by an architecture
   test, and any tenant-data read through it is audited.
4. Saving a row with a `school_id` different from the bound tenant raises. Write-side
   confusion is as dangerous as read-side.

Tenant context is bound by middleware, stored in a context variable that is safe under
async and threaded execution, and explicitly cleared at request end. Background tasks bind
tenant context from the task payload before touching the ORM; a task that omits it fails
rather than running unscoped (`07-BACKGROUND-JOBS.md` §4).

## 5. Tenant resolution

Resolution order, first match wins:

1. **Host-based**: `<slug>.platformdomain.com` or a verified custom domain such as
   `portal.schooldomain.edu.ng` (DOMAIN STRATEGY, DOMAIN).
2. **Session-based**: the authenticated session's `active_school_id`, for users who belong
   to more than one school and switch explicitly.
3. **Explicit platform scope**: control-plane requests resolve to no tenant and are handled
   by the platform authorization path.

Rules:

- The resolved tenant must be cross-checked against the caller's memberships. A host that
  says School A plus a session that only has membership at School B is rejected, not
  silently reconciled.
- A tenant identifier supplied in a request body or query parameter is never trusted as the
  authorization scope. It may be validated against the bound tenant, never used to replace
  it. This closes the obvious tenant-spoofing vector.
- School switching is an explicit action that rotates the session's active school and is
  audited.

```mermaid
sequenceDiagram
    participant C as Client
    participant M as TenantMiddleware
    participant A as AuthMiddleware
    participant DB as PostgreSQL

    C->>A: request with session
    A->>A: authenticate principal
    A->>M: principal resolved
    M->>M: resolve candidate tenant from host
    M->>DB: verify membership of principal in candidate tenant
    DB-->>M: membership or none
    alt membership valid
        M->>DB: SET LOCAL app.current_school_id
        M->>M: bind tenant context variable
    else no membership
        M-->>C: 404 not found
    end
```

The failure response is deliberately "not found" rather than "forbidden" for cross-tenant
resource access, so the API does not confirm the existence of another school's objects.

## 6. Layer two: PostgreSQL Row Level Security

"Consider PostgreSQL Row Level Security for appropriate defense-in-depth in addition to
application authorization" (MULTI-TENANCY). Adopted.

Design:

- The application connects as a role that is **not** the table owner and does **not** have
  `BYPASSRLS`.
- Every tenant-owned table has `ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY`.
- Policies compare `school_id` against a session setting:

```sql
CREATE POLICY tenant_isolation ON <table>
  USING (school_id = current_setting('app.current_school_id', true)::uuid)
  WITH CHECK (school_id = current_setting('app.current_school_id', true)::uuid);
```

- `USING` protects reads, updates and deletes; `WITH CHECK` protects inserts and updates,
  so a row cannot be written into another tenant.
- The setting is applied with `SET LOCAL` inside the request transaction, so it cannot leak
  across pooled connections.
- When no tenant is bound, `current_setting(..., true)` returns null, the comparison is
  null, and no rows are visible. The safe default is zero access, not total access.

Platform aggregation uses a separate database role holding an explicit bypass policy for
approved read paths, with those paths individually audited. The ordinary application role
never holds it.

Interaction with connection pooling: a transaction-scoped `SET LOCAL` is required. Session-
scoped `SET` combined with a transaction pooler would let one tenant's setting bleed into
another request. This is called out because it is the most likely way an otherwise correct
RLS implementation fails in production.

## 7. What is not tenant-scoped

| Category | Examples | Isolation approach |
|---|---|---|
| Global identity | `User`, credentials, MFA factors | A person may exist at several schools; tenant association lives in `SchoolMembership` |
| Platform configuration | `PlatformBrand`, plans, permission registry | Platform-owned; tenant read-only where exposed |
| Control plane | Subscriptions, tickets, access grants, usage snapshots | Platform-scoped authorization, not tenant scoping |
| Audit | `AuditEvent` | Carries nullable `school_id`; tenant reads are filtered, and no tenant may read platform events |
| Reference data | Currencies, timezones, country codes | Immutable global lookups |

`User` being global is a deliberate decision with a consequence: authentication is
tenant-independent, authorization is tenant-dependent. Logging in proves who you are; it
proves nothing about which school's data you may see (`04-AUTHENTICATION.md`,
`05-AUTHORIZATION.md`).

## 8. Cross-tenant access: the three legitimate cases

Everything else is a bug.

1. **Multi-school person.** A guardian with children at two schools, or a teacher employed
   by two. They hold two memberships and switch active school explicitly. At any moment one
   tenant is bound. There is no combined view that merges two schools' data.
2. **Organization-level principal.** Holds memberships or grants at several schools within
   one organization. Aggregate roll-up is served by a projection built from events, filtered
   to the schools they are actually granted, never by lifting the RLS boundary.
3. **Platform support.** Requires a live `SupportAccessGrant`: reason recorded, scopes
   enumerated, time-limited, MFA-verified, tenant-visible, and every access logged
   (PLATFORM SUPPORT, PD-022). Implementation in `05-AUTHORIZATION.md` §9.

## 9. Tenant lifecycle

| Stage | Behaviour |
|---|---|
| Provisioned | School row created by control plane; no user data; onboarding wizard pending |
| Onboarding | Guided setup collecting the 31 items in SCHOOL ONBOARDING; partial state is resumable |
| Active | Normal operation, subject to subscription entitlements |
| Past due / grace | Full read, restricted write on billing-gated modules; academic continuity preserved |
| Suspended | Interactive access blocked; data retained and recoverable |
| Cancelled | Access blocked; export window offered; retention clock starts |
| Purge | Only after the retention period, by explicit authorized action, fully audited |

Suspension never deletes. Deletion of a school's data is a distinct, deliberate,
irreversible operation requiring platform authorization, step-up authentication and a
recorded reason. It is not a side effect of non-payment
(`11-SUBSCRIPTIONS.md` §7 for what suspension may and may not gate).

Purge is refused entirely while any active retention hold covers any subject in the tenant, and the
refusal is recorded rather than silently downgraded to a partial purge (ADR-0021 §3). A tenant carrying
a litigation hold is not purgeable on a retention timer.

## 10. Testing obligations

`tests/tenancy/` must contain, and CI must enforce:

| Test | Asserts |
|---|---|
| Cross-tenant read | Authenticated user of School A receives not-found for every School B object, across every domain |
| Cross-tenant write | Attempting to create or mutate a row with another school's `school_id` fails |
| Unbound query | Using `objects` with no tenant bound raises rather than returning rows |
| RLS independence | With application scoping deliberately disabled in a test harness, RLS alone still blocks cross-tenant rows |
| Application independence | With RLS disabled in a test harness, application scoping alone still blocks cross-tenant rows |
| Pooled connection leakage | A second request on a reused connection cannot see the previous tenant's rows |
| Model coverage | Every model inheriting the tenant base has non-null `school_id`, a tenant-leading index, and an RLS policy |
| Host and session mismatch | Host tenant conflicting with session membership is rejected |
| Parameter spoofing | A tenant id in a payload cannot override the bound tenant |
| Task scoping | A Celery task lacking tenant context fails rather than running unscoped |
| Export scoping | Bulk exports contain only the bound tenant's rows, and are audited |
| Search scoping | Permission-aware search returns no cross-tenant matches even on exact name match (SEARCH) |
| Support grant expiry | Platform access after grant expiry is denied |
| Privilege escalation | A tenant user cannot acquire platform principal status (PLATFORM SECURITY TEST) |

The two "independence" tests matter most: they prove the layers are genuinely redundant. A
single mechanism dressed up as two provides no defense in depth.

## 11. Known risks

| Risk | Mitigation |
|---|---|
| Raw SQL bypassing both layers | RLS still applies to raw SQL on the application role; a lint rule flags raw SQL for review |
| `all_tenants` misuse | Restricted by architecture test to control plane; audited on tenant-data reads |
| Aggregation leakage | Read models are built per school and filtered by granted schools; never a global scan filtered in Python |
| Cached data crossing tenants | Every cache key is tenant-prefixed; a test asserts the prefix |
| File access crossing tenants | Object keys are tenant-prefixed and every signed URL is issued only after authorization (`06-STORAGE.md`) |
| Background job crossing tenants | Tenant id is part of the task payload and bound before ORM use |
| Log leakage | Structured logs carry tenant id as metadata, never PII in the message body |
| Error messages confirming existence | Cross-tenant access returns not-found, never forbidden |
