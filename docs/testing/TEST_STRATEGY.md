# Test Strategy

Status: Proposed — no test in this directory exists yet
Traces to: MASTER_PRODUCT_SPEC.md — QUALITY, TESTING, PLATFORM SECURITY TEST, AI-GENERATED CODE,
SECURITY STANDARD, DEVELOPMENT RULE
Authority: subordinate to `../MASTER_PRODUCT_SPEC.md`

## 1. Why this document exists

The obligations were already written. They were spread across thirteen obligation tables in
`../architecture/` — twelve "Testing obligations" sections plus
`../architecture/00-SYSTEM-ARCHITECTURE.md` §16 — eighteen ADR "Verification" sections,
`../security/THREAT-MODEL.md` §9, and `../database/ERD.md` §16. Scattered like that they are
unauditable: nobody can answer "is every mandatory test present" without reading the whole repository,
which means in practice nobody answers it.

This directory consolidates them without discarding any. Each obligation gets a stable identifier and a
traceable chain:

```text
requirement or decision or threat  →  test obligation  →  mechanism  →  CI or release gate
```

The chain runs in both directions. Given a requirement, the register says which test proves it. Given a
failing test, the register says which requirement breaks if it is deleted. The second direction is the
one that matters, because deletion is the documented attack (A-26, AI-GENERATED CODE).

No test in this directory exists yet. Nothing here may be described as passing, and the CI gates in
`CI_GATES.md` are specified rather than operational. The rule applied throughout is the one
`../deployment/PRODUCTION-READINESS.md` §9 states for capability gates: an untested check is a failure,
and there is no "presumed satisfied" state. A control is operational when an implementation has
demonstrated it, not when a document describes it.

## 2. What the spec demands

QUALITY makes five test categories a completion condition for every module: unit, integration,
authorization and tenant-isolation tests, plus documentation. A module missing any of them is not
finished, and `../roadmap/V1-V2-FUTURE.md` §6 refuses to sequence past it.

TESTING names twelve specific cases and PLATFORM SECURITY TEST names a thirteenth. All thirteen are
registered here: SEC-001 to SEC-013 in `SECURITY_TEST_REGISTER.md` §3, kept in the spec's own order so
that the mapping is checkable by eye.

AI-GENERATED CODE forbids eleven agent behaviours. Nine of them are code changes that a test can catch.
Two — "Disable failing security tests" and "Remove security controls to make tests pass" — are attacks
on the test suite itself, so they are answered by `CI_GATES.md` rather than by a test.

## 3. Test taxonomy

Six categories. The division is by what a test proves and what it costs to run, not by directory
aesthetics.

| Category | Prefix | Proves | Runs against | Speed |
|---|---|---|---|---|
| Unit | `UNT` | A service, policy or calculation behaves per specification in isolation | No database where avoidable | Milliseconds |
| Integration | `ITG` | A workflow spanning services, database, events and jobs produces the intended end state | Real PostgreSQL, real Celery in eager or worker mode | Seconds |
| Authorization | `PRM` | A principal can do exactly what the permission matrix says and nothing more | Real request path, real policy layer | Seconds |
| Tenant isolation | `TEN` | No data crosses a school boundary by any route | Real PostgreSQL with RLS active | Seconds |
| Architecture | `ARC` | Structural rules hold across the whole codebase | Static analysis of the import graph and the schema | Seconds, no database |
| Capability | `CAP` | The deployed infrastructure actually has the properties the architecture assumes | A provisioned environment | Minutes, manual or scheduled |

Integrity obligations do not form a seventh category. They are registered separately in
`INTEGRITY_TEST_REGISTER.md` under `INT` because they trace to a distinct requirement class — result,
financial and audit integrity — but each one is implemented as a unit, integration or authorization test.
The `INT` identifier is the obligation; the category tells you where the code lives.

`CAP` is the unusual one and it is deliberate. The production-readiness gates G-01 to G-06 in
`../deployment/PRODUCTION-READINESS.md` are tests in every meaningful sense: they have a pass condition,
a method and an artifact. They cannot run in CI because CI has no production database, so they run
against a provisioned environment and their results expire. Excluding them from the test strategy is how
an unverified assumption comes to look verified.

## 4. Identifier scheme

`<PREFIX>-<NNN>`, allocated once and never reused. A retired obligation keeps its number and gains a
status of `Retired` with the ADR that retired it, because a register with renumbered rows silently
breaks every citation that pointed into it.

| Prefix | Register |
|---|---|
| `TEN` | `TENANT_ISOLATION_TEST_REGISTER.md` |
| `PRM` | `PERMISSION_TEST_REGISTER.md` |
| `INT` | `INTEGRITY_TEST_REGISTER.md` |
| `SEC` | `SECURITY_TEST_REGISTER.md` |
| `ARC` | `SECURITY_TEST_REGISTER.md` §8 |
| `CAP` | `../deployment/PRODUCTION-READINESS.md`, gate ids `G-01` to `G-06` |
| `UNT`, `ITG` | Not individually registered — see §5 |

`UNT` and `ITG` are not enumerated here. Registering every unit test in a document would produce a
register that is out of date on its first commit and read by nobody. Unit and integration coverage is
governed by the per-module obligation in §5 and the coverage floor in §7. What is registered is every
obligation that a security, isolation, authorization or integrity property depends on, because those are
the ones where absence is not obvious.

## 5. Per-module obligation

Every module in `../architecture/01-MODULE-BOUNDARIES.md` §5 and §6 must ship with, at minimum:

| Obligation | Content |
|---|---|
| Unit tests | Every service function's success path, every validation failure, every documented invariant |
| Integration tests | Every workflow the module owns, end to end, including its events and its jobs |
| Authorization tests | Every endpoint against every role template that can reach it, plus one that must not |
| Tenant-isolation tests | Every model the module owns, asserted cross-tenant for read and for write |
| Register entries | Any `TEN`, `PRM`, `INT` or `SEC` obligation the module is named in, satisfied and linked |

`ARC-007` asserts the first four are present per module rather than trusting a reviewer to notice their
absence, because the module that skips them is the module written under deadline.

The list-and-detail rule deserves its own note. Every collection endpoint needs a test that its filter
matches its detail policy (`PRM-016`). A detail endpoint that authorizes correctly while its list
endpoint leaks the same object is the most common authorization defect in multi-tenant systems, and it
passes any test suite that only exercises detail routes.

## 6. Directory layout

Mirrors `../architecture/01-MODULE-BOUNDARIES.md` §2:

```text
tests/
├── unit/                    # per domain, mirroring domains/
├── integration/             # per workflow
├── authorization/           # PRM register
├── tenancy/                 # TEN register
├── integrity/               # INT register
├── security/                # SEC register: abuse cases, upload safety, SSRF, headers
├── architecture/            # ARC register: import graph, schema introspection
├── capability/              # CAP: scripts run against a provisioned environment, not in PR CI
└── factories/               # shared fixtures
```

Two rules on fixtures, both learned from the failure mode they prevent:

- **Every factory takes an explicit school.** A factory that defaults the tenant produces tests that
  pass because everything shares one school. That suite cannot fail a cross-tenant assertion.
- **The default fixture set contains two schools with colliding natural keys** — same student name, same
  admission number, same class name, same subject code. A test that only ever sees one school proves
  nothing about isolation, and a test whose two schools have distinct names passes even when the query is
  filtering on name instead of tenant.

## 7. Coverage

A percentage is a weak proxy for whether the dangerous paths are tested, so it is used as a floor and
never as evidence.

| Scope | Floor | Rationale |
|---|---|---|
| `platform_core/` services and policies | 95 percent branch | Tenancy, authorization, audit. A gap here is a security gap |
| `domains/*/services/`, `domains/*/policies/` | 90 percent branch | Business invariants live here |
| Results engine, money arithmetic, exam delivery | 100 percent branch | Integrity domains, per RESULT SECURITY, FINANCIAL SECURITY, EXAM SECURITY |
| `api/` | 80 percent | Thin by construction (`ARC-006`); a high number here suggests logic in the wrong layer |
| Migrations, admin, generated code | Excluded | Measuring them inflates the number and tests nothing |

The floor may be raised and may not be lowered without an ADR. "Lower the threshold until the build
passes" is the same act as disabling a test, performed at one remove.

## 8. Determinism

A flaky security test is worse than a missing one, because it trains reviewers to re-run rather than
investigate, and a re-run is indistinguishable from a suppression.

| Rule | Reason |
|---|---|
| Time is injected, never read from the clock in a test path | Exam windows, grant expiry, retention holds and session timeouts are all time-dependent |
| No test asserts on wall-clock ordering | `ADR-0011` verification requires clock-manipulation cases; those need controllable time |
| Randomization is seeded and the seed is recorded | `ADR-0011` requires that refresh does not reroll a randomized pool; an unseeded pool cannot be asserted |
| No network access from any test | `ADR-0015` requires the parser be networkless; a suite that reaches the network cannot prove that |
| Providers are exercised through the null and fake adapters, and the port contract suite runs against every adapter | `../architecture/12-INTEGRATIONS-AND-PROVIDERS.md` §11 port contract obligation, and the `SEC` webhook cases |
| Concurrency tests use real transactions, not mocks | Rank recalculation, publication and payment idempotency are concurrency properties; a mocked lock proves nothing |
| Quarantine and re-run of a failing security test is prohibited | `CI_GATES.md` §5 |

## 9. What tests may not do

The suite is a control surface, so it carries its own prohibitions:

- **No test disables RLS except the two independence tests** in `TEN-004` and `TEN-005`, which exist
  precisely to disable one layer and prove the other still holds. Those two are named, and `ARC-011`
  asserts no other test touches the RLS toggle.
- **No test runs as a superuser or as the migration role** except schema introspection and the migration
  safety check. If the suite runs privileged, it cannot detect a missing grant.
- **No test asserts a security property by mocking the thing that enforces it.** Mocking the policy layer
  to test an endpoint proves the endpoint calls a mock.
- **No fixture inserts a row that the application could not create.** A fixture that writes a published
  result directly bypasses the workflow whose immutability is being tested.
- **No test contains a real credential, key or token**, including expired ones. The secret scan blocks the
  diff and it is correct to do so.

## 10. Manual verification

Some obligations cannot be automated honestly, and pretending otherwise is worse than recording them as
manual.

| Obligation | Why manual | Cadence |
|---|---|---|
| Restore rehearsal | Proves recoverability, which a successful backup job does not (BACKUPS, `../deployment/BACKUP-AND-DR.md` §7) | Quarterly, and before launch |
| DR drill including standby promotion | `G-01.8`; cannot be exercised in CI | Twice yearly |
| Independent security testing | Required by PD-028; by definition not self-administered | Before launch, then annually |
| Capability gates `G-01` to `G-06` | Need a provisioned environment; verdicts expire | On provisioning, on infrastructure change, and at twelve months |
| Accessibility audit | Automated checks find a minority of WCAG defects (ACCESSIBILITY) | Per release with UI change |
| Low-bandwidth verification | Needs real constrained conditions (LOW BANDWIDTH) | Per release with UI change |

Each produces a dated artifact in the repository. An undated manual verification is an assertion, and
§1's whole purpose is to stop assertions passing as evidence.

## 11. Phasing

Tests arrive with the code they test, with two exceptions that must exist before any module does.

| Phase | Tests | Why first |
|---|---|---|
| Before the first module | `ARC` register, `TEN-007`, `TEN-012`, the factory rules in §6, and the `CI_GATES.md` controls | Structural rules retrofitted after the fact are negotiated away against working code. A-26 protection added later is added never |
| Mechanisms | `TEN`, `PRM`, `SEC` authentication and audit obligations | `../roadmap/V1-V2-FUTURE.md` §6 builds mechanisms first, so their tests come first |
| Per module | Unit, integration, authorization, isolation, plus the module's register rows | QUALITY makes them a completion condition |
| Before launch | `CAP` gates, manual verifications in §10, independent security test | They need infrastructure that does not exist during development |

## 12. Traceability enforcement

The registers are documents, and documents drift. Three checks keep them honest, all specified in
`CI_GATES.md` §4:

| Check | Asserts |
|---|---|
| Register completeness | Every `TEN`, `PRM`, `INT`, `SEC` and `ARC` id in these registers resolves to a test that exists and is not skipped |
| No orphan security tests | Every test under `tests/security/`, `tests/tenancy/`, `tests/authorization/` and `tests/integrity/` carries a register id |
| Obligation coverage | Every ADR `Verification` bullet, every architecture "Testing obligations" row, and every `../security/THREAT-MODEL.md` §9 row maps to at least one register id |

The third is the one that catches the real failure. Without it, a new ADR adds a verification bullet
that no test satisfies, and the gap is invisible until an incident finds it.

Four ADRs carry no `Verification` section — ADR-0001, ADR-0002, ADR-0006 and ADR-0012 — and the check
must not treat their absence as satisfied coverage. ADR-0001 and ADR-0002 are structural and are covered
by the `ARC` register; ADR-0006's obligations live in `../architecture/09-EVENTS-AND-OUTBOX.md` §10 and
`INT-050` to `INT-052`; ADR-0012 defers a capability, so there is nothing to verify until V2. Recorded
here so that "this ADR has no verification bullets" cannot pass as "this ADR is covered".

## 13. Relationship to the other documents here

| Document | Contains |
|---|---|
| `TENANT_ISOLATION_TEST_REGISTER.md` | `TEN-001` to `TEN-036` — the school boundary, by every route |
| `PERMISSION_TEST_REGISTER.md` | `PRM-001` to `PRM-069` — the seven-layer gate, role templates, scopes, consultants, restricted categories, owner and platform boundaries, and identity-plane separation at the employment record |
| `INTEGRITY_TEST_REGISTER.md` | `INT-001` to `INT-116` — results, ranking, money, audit chain, publication, restriction, retention and exam integrity |
| `SECURITY_TEST_REGISTER.md` | `SEC-001` to `SEC-013` from the spec, `SEC-014` onward from the threat model, plus the `ARC` register and the abuse-case coverage map |
| `CI_GATES.md` | The pipeline, the required checks, and the A-26 protections |
