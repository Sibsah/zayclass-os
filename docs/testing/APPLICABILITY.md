# Applicability

Status: Binding for the Security Phase — this document describes a CI control, not test coverage
Traces to: `TEST_STRATEGY.md` §5 and §12, `CI_GATES.md` §2.1 and §4, `SECURITY_TEST_REGISTER.md` §8
Canonical map: `../../tools/ci/baseline/applicability.json`
Engine: `../../tools/ci/applicability.py`

## 1. Why this exists

The registers specify every mandatory obligation. Specification is not due-ness, and due-ness is not
evidence. Treating those three as one number is how a kernel draft is asked to produce CBT coverage,
and how a missing identity test is hidden behind hundreds of not-yet-due rows.

This document is the human form of that distinction. The machine form is
`tools/ci/baseline/applicability.json`. `APP-001` refuses a missing, partial or unknown map.
`ARC-014` consults the same map, when it is allowed to run, and only demands evidence for rows that
are currently applicable.

Nothing here marks a register row passing. All applicable rows are evidenced by the protected,
database-free tests in this pull request, but those tests prove application-layer behaviour only; they
prove nothing about PostgreSQL or RLS. `B-08` remains open, narrowed by the applicability map rather
than closed.

## 2. The three states

| State | Meaning | Who decides |
|---|---|---|
| SPECIFIED | A register row exists. It is an obligation. | The registers |
| APPLICABLE | The packages, apps or modules the row is about are present in this tree, so evidence is owed | The canonical map plus the detectors it names |
| EVIDENCED | A live, non-skipped test in a protected directory declares the id, or, for a compound row, the full clause token | `ARC-014`, which reports a verdict over the protected tree |

The transitions are one way for a given commit. A row does not become inapplicable because evidence is
hard. A row does not become evidenced because a document describes the test.

`ARC-014` does not promote SPECIFIED rows to a pass. Not-yet-applicable modules stay SPECIFIED.

### 2.1 Compound rows are clauses

A compound register row carries more than one security property, and they can come due at different
times. The map splits such a row into labelled clauses, each keyed on its own capability. `PRM-056` is
the MFA row: the "a sensitive permission is not held without MFA" clause rests on the policy engine and
is applicable now, while the "it is not granted without MFA" clause rests on grant-time enforcement and
stays SPECIFIED.

There are two rules, and they are what stop a compound row being greened by one test:

- A bare row id never satisfies a clause. The test must cite the full token, for example
  `PRM-059.revoked_or_expired_session_rejected`.
- A tested clause never greens an untested sibling. `ARC-014` reports each due clause separately, so
  `PRM-056.sensitive_permission_not_held_without_mfa` can be evidenced while
  `PRM-056.sensitive_permission_not_granted_without_mfa` stays owed until the grant service exists.

There is no `PARTIALLY EVIDENCED` state. A clause is APPLICABLE and evidenced, or APPLICABLE and owed.

## 3. Fail closed

The map is total over every `TEN`, `PRM`, `INT` and `SEC` id. `ARC` rows are architecture checks, not
applicability rows; they are accounted for by `PRE-004`.

`APP-001` fails the build when any of these hold:

- the canonical map file is missing or not JSON
- a register id has no mapping
- a mapping names an id no register defines
- a mapping names a capability the engine does not know how to detect
- two rules claim the same id
- an evidence reference is not a protected test directory or a documented register path
- a present capability no clause references, which is either a missing mapping or a capability that
  gates nothing
- an applicable clause whose evidence is not a protected test directory; for a compound row this is
  checked per clause, so a document cannot inherit a sibling clause's protection

An unknown capability is not ignored. An unmapped obligation is not treated as not-due. Either would
be a silent exemption.

There is no `DEFERRED` or `ACTIVE` column on a register row. Applicability is derived.

## 4. Detectors

Each capability in the map names a detector. The engine implements only the detectors the map
declares. Adding a detector is a reviewable change to `tools/ci/applicability.py`.

| Detector | Present when |
|---|---|
| `package_substance` | The path is a directory containing a `.py` file other than `__init__.py` |
| `installed_app` | `config/settings/base.py` lists the app in `INSTALLED_APPS` |
| `file` | The path exists as a file |
| `domains_module` | `domains/<name>/` has package substance |
| `schema` | A Django migration module exists |

Draft packages that are only an `__init__.py` do not activate capabilities. Wiring an app into
`INSTALLED_APPS` is what activates `installed_app` capabilities. That is how audit, events and
notification obligations stay SPECIFIED while their draft files exist but are not installed.

## 5. Platform kernel, this checkpoint

`platform_core.tenancy`, `identity`, `authorization` and `common` have substance, so their mapped
rows are APPLICABLE. `platform_core.jobs` and `platform_core.storage` have substance, so `TEN-020`
and `TEN-019` are APPLICABLE, now including the cross-boundary proofs: cache keys cannot collide
between tenants, a background task's tenant is established and cleared explicitly and does not leak
across sequential tasks, and object-storage keys cannot collide between tenants and key knowledge
alone is not authorization. `platform_core/identity/authentication.py` now exists and
`identity.services` exposes the credential-change symbols, so `SEC-014:SEC-018`, `SEC-020`,
`SEC-061:SEC-064` and `PRM-059.credential_change_invalidates_other_sessions` are APPLICABLE and
evidenced. Audit, events, branding, configuration, feature flags, notifications, grants, signed URLs
and role templates are not installed or have no substance, so their rows stay SPECIFIED.

The control plane is no longer wholly absent. Prompt 7 lands control-plane subscription billing under
`control_plane/subscriptions`, installed as `control_plane.subscriptions.apps.SubscriptionsConfig`.
That makes the `control_plane` capability present and `TEN-026` APPLICABLE; its guard test lives in
`tests/architecture/test_all_tenants_reachability.py`. The control-plane subscription obligations are
activated from that real capability, not from a phase label. Support access remains a separate
capability with no service, and its rows stay SPECIFIED (section 6).

`ARC-014` reports a verdict over the protected tree: every applicable clause must be declared by a
live, non-skipped test, and `ARC-015` refuses an orphan test in a protected directory. Most evidence is
application-layer. Where a clause's guarantee lives in the database — single-use reset tokens,
single-use recovery codes, session revocation, credential-change invalidation — the test runs against
the real migration-built schema as the runtime application role inside a rolled-back transaction, so
the database enforces the property rather than a mock. A clause that proves middleware behaviour still
proves nothing about PostgreSQL row-level security. `ARC-011` runs over the migration-built schema and
the two tests permitted to touch the RLS toggle. `ARC-013` now runs over the endpoint set crossed with
the role templates. `ARC-012` reports `INERT` only while no business domain is present, by module
under `domains/` or by migration; once one is present it resolves that domain's complete section 8 row
against the `TEN-001`/`TEN-002` parameterization and enumerates the persistent models under
`domains/<domain>/` so the row cannot prove its own completeness. A model the row does not name and the
section 8.1 non-tenant table does not exempt is a finding, so an omitted tenant-owned model fails
closed. Scoping is per objectively present domain, so a domain that does not exist owes no fabricated
evidence and a domain that does owes all of its own in the change that introduces it. A present domain
missing from the registry, or carrying an empty row, fails rather than passing over an empty set.

Stages 3, 4 and 5 do not share a prerequisite. Stage 3 activates on a business domain package, stage 4
on a business migration and stage 5 on a business service module, so each comes due on its own artifact
and none masks another.

The RLS policy for `role` is split by command: a tenant reads a system-supplied tenant role template
(`school_id IS NULL`) but cannot create, retag or delete one. `ARC-017` and `ARC-018` remain live over
the migration-built schema.

Applicable is not the same as schema-proven, and the map decides applicability from what the code
implements, not from what a test finds convenient to cover.

## 6. Deferred capabilities and their activation triggers

Applicability is derived, so an absent capability is also a record of what becomes due when the
capability appears. The obligations below are SPECIFIED today and must not be described as
implemented or passing. The activation trigger is the artifact, not a date or a phase: the moment the
capability has substance, `APP-001` makes its clauses due and `ARC-014` demands protected evidence.

| Capability | Absent because | Activation trigger | Clauses it will make due |
|---|---|---|---|
| `identity.grants` | no `platform_core/identity/grants.py` | the first grant-issuing service | `TEN-029`, `TEN-030`, `TEN-035`, `PRM-048`, `PRM-050:PRM-055`, `PRM-074` |
| `cache.redis` | no `platform_core/cache/redis.py` | the first cache used for anything but a tenant-prefixed key | `TEN-037` |
| `authorization.role_templates` | no `platform_core/authorization/role_templates.py` | the first role-template mutation service | `PRM-011:PRM-013` |
| `storage.signed_urls`, `storage.classes` | no modules | the first signed-URL issuance or storage-class classification | `SEC-009`, `SEC-022:SEC-027`, `SEC-028:SEC-034`, `SEC-037:SEC-039`, `SEC-041` |
| `jobs.authorization` | no `platform_core/jobs_authorization.py` | the first task that re-checks authorization | `PRM-060` |
| `control_plane` support access | `control_plane/` now has substance through subscription billing, but no support-grant service exists | the first support-grant operation | the support-access rows listed under `identity.grants` |

`TEN-026` is no longer deferred: the `control_plane` capability is present, and the reachability guard
is evidenced. The subscription billing module's own authorization, money-integrity and code-single-use
obligations are PROMPT-7 additions with tests in `tests/authorization/test_subscription_billing.py`;
where they overlap a named register row, the row's evidence is that test.

**Support access is not implemented and carries no tenant access path.** ADR-0016 permits platform
support to act on tenant data only through an explicit, reason-required, time-limited, MFA-protected,
audited and visibly-indicated grant. No such grant entity, service or endpoint exists in Prompt 4, and
the `control_plane` capability is absent, so its authorization, RLS and audit obligations stay
SPECIFIED. When support functionality becomes operational, this map requires that the support grant
does **not** inherit tenant standing: it is represented as an explicit control-plane record, the tenant
action binds the RLS tenant context deliberately for the duration of the grant rather than deriving
authority from the platform session, and every access is audited. That activation is an obligation of
this document, not an optional follow-up, and it must happen in the same change that makes support
operational.

**Role mutation is not implemented.** No service or endpoint creates, retags or deletes `role` rows;
the only mutations in the tree are in tests and migrations. The RLS policy on `role` was nonetheless
hardened so a tenant-bound session cannot mutate a system template even through raw SQL. When a
role-template mutation service is implemented, its permission, scope and audit obligations activate
with it (`PRM-011:PRM-013`).

## 7. What this document is not

It is not permission to drop a register row. It is not a skip marker. It is not a business-module
gate. `PRE-004` continues to require every `ARC` obligation to be implemented or validly deferred.
`ARC-015` does not read this map: an orphan test is an orphan whether or not its id would have been
applicable.
