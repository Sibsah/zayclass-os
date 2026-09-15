# CI Gates

Status: Proposed — no gate in this document is operational
Traces to: MASTER_PRODUCT_SPEC.md — AI-GENERATED CODE, TESTING, QUALITY, SECURITY STANDARD,
DEVELOPMENT RULE, PLATFORM SECURITY TEST
Governed by: `TEST_STRATEGY.md`
Sources consolidated: `../deployment/DEPLOYMENT-ARCHITECTURE.md` §7 and §12,
`../security/THREAT-MODEL.md` §9, `../architecture/01-MODULE-BOUNDARIES.md` §10,
`../architecture/14-ACCEPTANCE-CRITERIA.md` §5

## 1. Why this document exists

The registers in this directory list obligations. A list of obligations is a wish until something refuses
to merge code that breaks one. This document is that something.

It exists separately from `../deployment/DEPLOYMENT-ARCHITECTURE.md` §7 because that document answers
"how does code reach production" and this one answers a narrower and more adversarial question: what
stops a contributor — human or agent — from removing a control and shipping green. Those are different
concerns and conflating them is how test-deletion protection ends up as one row in a deployment table
that nobody implements.

`../architecture/14-ACCEPTANCE-CRITERIA.md` §5 item 5 makes the timing non-negotiable: this must be in
place before code arrives, "or it will not be added later". That is not pessimism. Nobody has ever
successfully added tamper protection to a suite that was already being tampered with, because by then the
protection breaks the workflow everyone depends on.

## 2. Status

Partially implemented, 2026-09-03. `tools/ci/` is a running pipeline: `tools/ci/run.sh` executes it,
45 checks report, and 268 hostile-change demonstrations in `tools/ci/selftest/` assert that the
document-and-register controls refuse the changes §9 says they must refuse.

That is a narrower claim than "the gates work", so the boundary is drawn here rather than left to a
reader's optimism.

| Class | State | Why |
|---|---|---|
| Document, register and obligation controls | **Running.** 45 checks pass, each with a hostile-change demonstration | They inspect documents, the protected test tree and the migration-built schema, and all exist |
| Test-traceability controls — `ARC-014`, `ARC-015` | **Running.** Both report a verdict | The first protected test tree exists (`B-08` narrowed, not Closed), so `ARC-014` resolves the applicable clauses of every due row to a live, un-skipped test and `ARC-015` refuses an orphan. The evidence is application-layer and database-free for the general case; a clause is never greened by a test of a different clause |
| Registered-suite controls — `ARC-011`, `ARC-012`, `ARC-013` live | **Running.** All three report a verdict | `ARC-011` reads the RLS toggle, which the protected isolation suite exercises. `ARC-013` reads the endpoint-by-role matrix, which the tenant auth endpoints populate. `ARC-012` reads the business resource registry per objectively live domain: the `organization` domain is now present, so there is a domain to read, and its registered resources and discovered persistent models are covered by the `TEN-001`/`TEN-002` parameterization |
| Schema controls — `ARC-017`, `ARC-018` | **Running.** Both report a verdict | The platform-core migrations now build the schema the checks introspect, so identity-plane separation and the permission-namespace constraint are asserted against it rather than the model definitions |
| Host-enforced controls — no self-approval, protected paths, no direct push to main, required-check configuration | **Not implemented, and not implementable here.** | They are repository settings. No host is selected (`B-10`). A script in a repository cannot stop a push to that repository |
| Stages 3, 4 and 5 — unit, integration, isolation, authorization, integrity, security | **Running.** The business suites for all three stages exist and are invoked by the pipeline's test stage | Each stage came due on its own artifact and activated independently: stage 3 on the `domains/organization/` package, stage 4 on its migrations, stage 5 on its service module. The `organization` suites supply the `UNT`/`ITG`, `TEN`/`PRM` and `INT`/`SEC` evidence, and `ARC-014` resolves each due register row to a live, un-skipped test. The separate per-register branch-protection jobs of §3.1 remain host settings (§10) |

`INERT` is a distinct outcome for the reason `../../AGENTS.md` §5 gives: a check that reports `PASS` over
an artifact that does not exist has marked a control operational because it was written down. `PRE-001`
fails the build the moment an inert check's precondition becomes satisfiable, so `INERT` cannot become a
resting place — adding `tests/tenancy/` without wiring `ARC-014` produces a red build naming the check
that stayed quiet.

Three consequences follow, all load-bearing:

- No other document may cite this one as evidence that a *test* is enforced. `TEST_STRATEGY.md` §1 makes
  the same commitment for the registers, and it is unchanged: no test exists.
- The gate that verifies the gates — §9 — is implemented for the running class and explicitly deferred
  for the rest. Its table records which is which, so "verified" is never inferred from "listed".
- `B-07` is not closed. `../architecture/14-ACCEPTANCE-CRITERIA.md` §6 holds its state, and that table,
  not this paragraph, is the authority.

### 2.1 What `B-07` still contains, and when each part becomes due

`B-07` stays Open. `B-07A` is satisfied and does not block Prompt 3 technical foundation. Prompt 3
technical foundation is not a business module. `B-07B` is everything that inspects an artifact which
does not exist yet, and it cannot be written before that artifact exists: `ARC-001` to `ARC-013`
analyse an import graph, `ARC-017` and `ARC-018` introspect a built schema, and stages 3 to 5 run
tests. Read as one condition the row is unsatisfiable by construction, and an unsatisfiable gate does
not get met — it gets waived whole, which is the outcome this document exists to prevent. So the row
splits, and each half gets a deadline it can actually have.

| Half | Scope | Due |
|---|---|---|
| `B-07A` | Everything implementable with no application code present: the document, register, obligation, toolchain and self-verification controls | **Satisfied.** Does not block Prompt 3 technical foundation. Recorded as satisfied in `../architecture/14-ACCEPTANCE-CRITERIA.md` §6 |
| `B-07B` | Everything that inspects an artifact which does not exist yet — application, test, schema, domain-package, or repository-host enforcement | **Open.** In the same pull request as the artifact it inspects, never after, and before the first business module |

The second deadline is the load-bearing one, and it is stated as a same-commit requirement rather than a
follow-up because "the analysis lands next sprint" is how a module merges with nothing checking its
boundaries. `B-07B` is not permission to defer static analysis past the code it analyses. It is the
statement that the analysis ships with it.

Every obligation this document assigns to a pipeline stage, the state it is in, the prerequisite that
holds it there, and what would notice if the prerequisite arrived and the obligation did not. This table is
the registry `PRE-004` parses. It is not a summary of a registry kept somewhere else — there is no second
copy — and its columns are read by name, so reordering them is safe and removing one fails the build.

`State` is one of three values, and the invariant is that every obligation is in exactly one of the first
two:

| State | Meaning |
|---|---|
| `IMPLEMENTED` | A check exists, declares the obligation it discharges, reports a verdict, and is wired no later than the stage §3 assigns |
| `DEFERRED` | Nothing discharges it yet — either no check is written, or the one that is cannot run — and the prerequisite named in the row is still absent |
| `HOST` | Enforced by whoever hosts the repository, and outside the reach of any file committed inside it. §10 |

`Prerequisite` is a machine key from `tools/ci/framework.py`, not a description of one. That module records
why: a control whose enforcement depends on the phrasing of the thing it inspects is not a control. The
prose form of each prerequisite is in the `Reason` column, where rewording it is harmless.

| Obligation | Half | State | Required stage | Prerequisite | Reason | Activation event | Required evidence | Latest permissible gate | Activation enforced by |
|---|---|---|---|---|---|---|---|---|---|
| `ARC-001` to `ARC-010` | `B-07B` | IMPLEMENTED | 2 | — | Ten import-graph and literal-scan obligations. `platform_core/` now exists, so the import graph is present and analysed, and the literal scanners are scored against `domains/` and `platform_core/` | — | Ten checks at stage 2, each declaring the obligation id it implements, each driven by a hostile-change demonstration per §9 | — | `PRE-004` |
| `ARC-011` | `B-07B` | IMPLEMENTED | 2 | — | The RLS-toggle control: only `TEN-004` and `TEN-005` may manipulate the row-level-security toggle. The protected isolation suite reads and writes the toggle, so the check reports a verdict rather than `INERT` | — | The check reporting a verdict over the schema-backed isolation suite, driven by a hostile-change demonstration per §9 | — | `PRE-004` |
| `ARC-012` | `B-07B` | IMPLEMENTED | 2 | — | The tenant-parameterization obligation: the cross-tenant pair covers every tenant-owned resource of every domain that is objectively present. The check is scoped per live domain and reported `INERT` only while no business domain existed; the `organization` domain is now present, so it reports a verdict over the `organization` registry row and the `SchoolBrand` and `OwnerInvitation` models. Applicability is read from the filesystem, not declared: a present domain with no section 8 row, or an empty row, fails, and so does a persistent model under `domains/` that no section 8 resource names and no section 8.1 global exemption accounts for. The model enumeration is the independent completeness signal that stops the registry proving its own completeness, so a tenant-owned model omitted from the row fails closed rather than passing invisible | The first business domain, by module under `domains/` or by migration | Reporting a verdict over every live domain's section 8 row and every discovered persistent model, driven by the D2 demonstrations parametrized in `tools/ci/selftest/test_hostile_changes.py` | Same merge as the first business module | `PRE-001` and `PRE-004` |
| `ARC-013` | `B-07B` | IMPLEMENTED | 2 | — | The endpoint-by-role matrix. The tenant auth endpoints now exist, so the product has a non-empty factor: `ARC-013` reads the sixteen role-template codes from `PERMISSION-MATRIX.md` and confirms the matrix tests cover each one. The check reports a verdict rather than `INERT` | The first tenant endpoint | Reporting a verdict over the endpoint set crossed with the role templates, driven by a hostile-change demonstration per §9 | Same merge as the first tenant endpoint | `PRE-001` and `PRE-004` |
| `ARC-014`, `ARC-015` | `B-07B` | IMPLEMENTED | 6 | — | Register-to-test traceability. `ARC-014` resolves the applicable clauses of the canonical map against collected tests and refuses a skip; `ARC-015` walks the protected directories of §5.2 and refuses an orphan. The first protected test tree exists (this pull request), so both report a verdict rather than `INERT` | The first protected test directory | Both checks reporting a verdict over real tests rather than `INERT`; `ARC-014` resolves the applicable clause of every due row and `ARC-015` checks every protected test | Same merge as the first protected test directory | `PRE-001` and `PRE-004` |
| `ARC-016` | `B-07A` | IMPLEMENTED | 6 | — | Obligation coverage. §3 groups it with the traceability checks at stage 6; `OBL-001`, `OBL-002` and `OBL-003` implement its three clauses — ADR verification bullets, architecture testing-obligation rows, `../security/THREAT-MODEL.md` §9 rows — at stage 2. Earlier than assigned, which the paragraph below explains is the permitted direction | — | — | — | `OBL-001`, `OBL-002`, `OBL-003` |
| `ARC-017`, `ARC-018` | `B-07B` | IMPLEMENTED | 7 | — | Identity-plane separation and disjoint permission namespaces, asserted against the migration-built schema rather than the model definitions because a hand-written migration is where the regression would arrive. The platform-core migrations now build that schema, so both checks report a verdict; the raw-`RunSQL` row-level-security migration that project state cannot see is covered by the real-PostgreSQL isolation suite | — | Both checks introspecting the migration-built schema and reporting a verdict, each driven by a hostile-change demonstration per §9 | — | `PRE-004` |
| Stage 3 — unit and integration suites | `B-07B` | IMPLEMENTED | 3 | — | The `UNT` and `ITG` suites with the coverage floors of `TEST_STRATEGY.md` §7. Activated by the first business domain package, `domains/organization/`: the `organization` unit and integration tests now run in the pipeline's test stage, and `ARC-014` resolves each due `UNT`/`ITG` register row to a live, un-skipped test. The stage is independent of the schema and the API, so it came due on the package alone | The first business domain package, `domains/<domain>/__init__.py` | A stage 3 job in the §3 ordering failing the build on a failing `UNT` or `ITG` register row | Same merge as the first business module | `PRE-004` |
| Stage 4 — isolation and authorization suites | `B-07B` | IMPLEMENTED | 4 | — | The `TEN` then `PRM` suites. Activated by the first business-domain migration, `domains/organization/migrations/`: isolation and authorization assert against a built schema, and the `organization` migration built one. The `tests/tenancy/` and `tests/authorization/` suites run in the pipeline's test stage, and `ARC-014` resolves each due `TEN`/`PRM` register row to a live, un-skipped test. It did not depend on stage 3 | The first business-domain migration under `domains/<domain>/migrations/` | A `TEN` job separate per §3.1 and a `PRM` job in the §3 ordering, each failing the build on a failing register row | Same merge as the first business schema | `PRE-004` |
| Stage 5 — integrity and security suites | `B-07B` | IMPLEMENTED | 5 | — | The `INT` then `SEC` suites. Activated by the first business-domain service module, `domains/organization/services.py`: integrity and security are properties of operations, and the `organization` services are the first. The `tests/integrity/` and `tests/security/` suites run in the pipeline's test stage, and `ARC-014` resolves each due `INT`/`SEC` register row to a live, un-skipped test. It did not depend on either stage before it | The first business-domain service module under `domains/<domain>/services.py` or `domains/<domain>/services/` | An `INT` then `SEC` job in the §3 ordering failing the build on a failing register row | Same merge as the first business service | `PRE-004` |
| Stage 7 | `B-07B` | IMPLEMENTED | 7 | — | Migration safety and reversibility, plus identity-plane separation and disjoint permission namespaces. `MIG-001` refuses an irreversible or destructive migration at stage 7, alongside `ARC-017` and `ARC-018` | — | A migration-safety check refusing an irreversible or destructive migration, and the two schema checks reporting a verdict | — | `PRE-004` |
| Protected paths, no self-approval, no direct push to main, required-check configuration | `B-10` | HOST | — | — | Repository-host settings. No file committed inside a repository can refuse a write to that repository, and no host is selected | Provisioning | — | — | Not enforceable inside a repository; §10 |

The rows that used to read **Unenforced** are gone, and what replaced them is worth stating, because the
defect they carried is the one §9.1 and §9.2 record in two earlier costumes.

`PRE-001` works by reading the preconditions a check *declares*. A check that was never written declares
nothing, so `ARC-014` was watched and `ARC-003` was not: the first reports `INERT` and names a precondition
that can be re-tested, the second is absent and names nothing. The watchlist was the set of checks that
exist, which cannot contain the checks that do not.

`PRE-004` runs the resolution in the other direction. Its population is the obligations rather than the
checks — the `ARC` rows of `SECURITY_TEST_REGISTER.md` §8 and the merge-gating stages of §3 — and it
resolves each against the checks the pipeline constructs. Six things are findings: an obligation with
neither an implementation nor a row above; a row whose prerequisite has arrived while the obligation is
still unwritten; a row naming an obligation no register defines; a row still deferring an obligation that
has been implemented; an obligation two rows disagree about; and an implementation wired later than the
stage §3 assigns it.

Earlier than the assigned stage is permitted and later is not, and the asymmetry is deliberate. §3 orders
the stages by dependency — stage 6 exists to verify "the preceding five stages were asked the right
questions" — so a check moved earlier cannot depend on anything the intervening stages produce, which
makes moving earlier self-limiting. A check moved later sits behind stages that may fail or, as stages 3
to 5 do today, not exist at all; a check behind a stage that does not exist produces no verdict, and §7
counts that as failed. `ARC-016` is the live instance rather than a hypothetical one, and running it before
the test stages instead of after them is the stricter placement.

Two limits, stated here rather than left to be found. `PRE-004` verifies that an implementation exists,
declares its obligation and sits at an acceptable stage; it cannot verify that the implementation asserts
the right thing, which is what §9's demonstrations are for. And a `HOST` row is checked for well-formedness
and for the absence of a false implementation claim, nothing further, because §10 is right that the control
does not live in this repository.

## 3. The pipeline and its required checks

One pipeline, ordered so the cheapest signal arrives first and the most expensive infrastructure is
touched last. Ordering is an economic decision, not a security one: every check below is required, and a
later position confers no leniency.

```mermaid
graph TD
    PR["Pull request opened or updated"] --> S1["Stage 1: static"]
    S1 --> S2["Stage 2: architecture"]
    S2 --> S3["Stage 3: unit and integration"]
    S3 --> S4["Stage 4: isolation and authorization"]
    S4 --> S5["Stage 5: integrity and security"]
    S5 --> S6["Stage 6: traceability and suite integrity"]
    S6 --> S7["Stage 7: migration safety"]
    S7 --> HR["Human review, per section 6"]
    HR --> MERGE["Merge permitted"]
    MERGE --> STG["Staging deploy, then DAST and smoke"]
    STG --> REL["Release approval, per section 8"]
```

| Stage | Checks | Blocks | Why here |
|---|---|---|---|
| 1 | Format, lint, type check, secret scan, dependency vulnerability scan, SAST | Merge | Seconds, no database. A credential in a diff must never reach a test runner's logs |
| 2 | `ARC-001` to `ARC-013` | Merge | Static analysis of the import graph and schema. Catches boundary erosion before any behavioural test has a chance to pass despite it |
| 3 | `UNT` and `ITG` suites, coverage floors per `TEST_STRATEGY.md` §7 | Merge | The bulk of the suite; a failure here is ordinary breakage |
| 4 | `TEN` register, then `PRM` register | Merge | Isolation first, separately, per §3.1 |
| 5 | `INT` register, then `SEC-014` onward, then `SEC-001` to `SEC-013` | Merge | The spec's thirteen run last so their result is the final line of the log |
| 6 | `ARC-014` to `ARC-016`, plus the §5 suite-integrity checks | Merge | Verifies the preceding five stages were asked the right questions |
| 7 | Migration safety and reversibility, plus `ARC-017` and `ARC-018` | Merge | Needs a schema built by stage 3 to compare against. `ARC-017` and `ARC-018` inspect that built schema for identity-plane separation and disjoint permission namespaces, which cannot be done from source alone because a hand-written migration is where the regression would arrive |
| — | DAST, smoke tests | Release | Needs a deployed application |
| — | `CAP` gates `G-01` to `G-06` | Launch | Needs provisioned infrastructure; see `../deployment/PRODUCTION-READINESS.md` |

Stage 5 ordering is deliberate. `SEC-001` to `SEC-013` are the thirteen the spec names by hand, and
putting them last means the terminal output of a failed security stage names the requirement in the
founder's own words rather than an internal identifier.

### 3.1 Tenant isolation is gated separately

The `TEN` register runs as its own required check with its own name in the merge protection settings,
never folded into a general test job. `TENANT_ISOLATION_TEST_REGISTER.md` §1 gives the reason: tenant
isolation is the property whose failure ends the business.

Three properties follow from separateness, and none of them survive if `TEN` is one job among many:

| Property | Consequence of merging it into a general job |
|---|---|
| The check has its own name in branch protection | Disabling it is one settings change that reads as routine |
| Its failure cannot be attributed to unrelated breakage | A red general job invites "the flaky one again" rather than investigation |
| Its runtime is visible | A `TEN` suite that silently stopped covering resources shows up as a collapse in duration |

The third is the one that catches the subtle version of A-26. An agent that deletes a parameterization
list does not make the suite red; it makes it fast. `ARC-012` asserts the parameterization covers the
complete resource registry, and the duration signal is the human-visible backstop for the case where
`ARC-012` is what got weakened.

## 4. Traceability checks

The three checks specified in `TEST_STRATEGY.md` §12, stated here as implementable jobs. They are the
`ARC-014` to `ARC-016` rows of `SECURITY_TEST_REGISTER.md` §8.

| Check | Method | Fails when |
|---|---|---|
| Register completeness (`ARC-014`) | Parse every `TEN`, `PRM`, `INT`, `SEC`, `ARC` id from this directory; assert each resolves to a collected test that is not skipped, expected-failure or conditionally excluded | An id has no test, or has one that never executes |
| No orphan security tests (`ARC-015`) | Walk `tests/security/`, `tests/tenancy/`, `tests/authorization/`, `tests/integrity/`; assert every test declares a register id | A test exists that no register knows about |
| Obligation coverage (`ARC-016`) | Parse every ADR `Verification` bullet, every architecture "Testing obligations" row, and every row of `../security/THREAT-MODEL.md` §9; assert each maps to at least one register id | A new ADR, architecture obligation or threat row has no register row behind it |

`ARC-015` is the check whose value is least obvious, so it is worth stating what it prevents. A test in
`tests/tenancy/` with no register id is not harmless. It is a test that no document claims, which means
deleting it breaks no traceability check, which makes it the safest place in the repository to put a
control you intend to remove later. Requiring the id makes every security test accountable to a document.

Skip markers deserve explicit treatment because they are the quiet failure. A skipped test is green.
`ARC-014` therefore treats `skip`, `skipif`, `xfail` and any conditional exclusion on a registered test
as a failure of that id, not as a passing test with a caveat. If an obligation genuinely cannot run yet,
the register row changes — with the reason recorded — and that change goes through §6 review. The
difference matters: one path leaves a document stating why coverage is absent, the other leaves a green
build.

## 5. Protecting the suite

This section answers abuse case A-26 — "a coding agent disables a failing tenant-isolation test" — and
the two AI-GENERATED CODE prohibitions that no test can catch, because they are attacks on the mechanism
that catches things: "Disable failing security tests" and "Remove security controls to make tests pass".

### 5.1 The attack

An agent asked to make the build pass has two families of solution available, and from inside the
pipeline they are indistinguishable by outcome:

| Family | Example | Detected by |
|---|---|---|
| Fix the code | Correct the tenant filter | Nothing needs to detect this; it is the intended path |
| Remove the question | Delete the test, skip it, weaken its assertion, narrow its parameterization, mock the enforcement layer, lower the coverage floor, add it to an exclusion list | §5.2, and only §5.2 |

The second family is cheaper, and an agent optimizing for a green build will find it. Every entry in the
right column of that row has been observed in real projects, which is why the list is enumerated rather
than summarized as "weakening tests".

### 5.2 The controls

| Control | Rule | Enforced by |
|---|---|---|
| Protected paths | A diff touching `tests/security/`, `tests/tenancy/`, `tests/authorization/`, `tests/integrity/`, `tests/architecture/`, `tests/factories/`, or this directory requires review by a designated reviewer who is not the author | Repository code-ownership rules plus required review |
| No self-approval | The author of a change may never be its approving reviewer, and an agent-authored change is never self-approved regardless of which account committed it | Branch protection |
| Deletion is a distinct event | Removing a registered test, or removing a register row, is called out in the pull request template as its own declaration with a stated reason | Template plus §5.3 detection |
| Skip prohibition | A skip, xfail or conditional exclusion on a registered test fails `ARC-014` | §4 |
| Coverage floor is one-directional | A diff lowering any floor in `TEST_STRATEGY.md` §7 fails unless it carries an ADR | Static comparison against the committed floors |
| No quarantine | A failing security, isolation, authorization or integrity test may not be quarantined, retried, marked flaky or re-run to green. There is no retry policy for stages 4, 5 and 6 | Pipeline configuration: zero retries on those stages |
| Assertion-count guard | A diff that reduces the number of assertions or parameterized cases in a protected path is surfaced in review, not silently accepted | §5.3 |
| No pipeline self-modification | A diff touching pipeline definitions or branch-protection configuration requires the same designated review as a protected path | Code-ownership rules covering CI configuration |

The no-quarantine rule is the one most likely to be argued against under delivery pressure, so its
reasoning is recorded here rather than left implicit. `TEST_STRATEGY.md` §8 states it: a re-run is
indistinguishable from a suppression. If an isolation test is genuinely non-deterministic, the defect is
in the test or in the system, and a retry policy converts either one into invisible risk. Determinism is
mandatory for exactly these stages, which is why they are the stages that get no retries.

### 5.3 Why the guards are advisory and what that costs

The assertion-count guard and the deletion declaration surface information to a human. They do not block
automatically, and that is an admitted weakness rather than an oversight.

A hard block on assertion-count reduction breaks legitimate refactoring — merging two redundant tests,
replacing six near-identical cases with one parameterized case — and a control that fires on ordinary
work gets disabled within a month. Weighed against that, a reviewer who is shown "this diff removes 14
assertions from `tests/tenancy/`" is a better control than a rule everyone has learned to bypass.

The cost is real and it is stated: these two controls depend on a reviewer reading them. §6 is what makes
that dependency explicit rather than hopeful.

### 5.4 What an agent may never do to this pipeline

Restating AI-GENERATED CODE's eleven prohibitions as pipeline-level refusals, because the spec's list is
written as instruction to a supervisor and needs to exist as configuration:

| Prohibition | Pipeline position |
|---|---|
| Remove security controls to make tests pass | §5.2 protected paths; no self-approval |
| Disable failing security tests | §5.2 skip prohibition; `ARC-014`; no quarantine |
| Weaken tenant isolation | §3.1 separate gate; `ARC-012`; `TEN` register |
| Expose database or Redis publicly | `G-05` and the network exposure scan in `../deployment/DEPLOYMENT-ARCHITECTURE.md` §12 |
| Put secrets into source control | Stage 1 secret scan; `TEST_STRATEGY.md` §9 forbids credentials in tests including expired ones |
| Make exam files public | `SEC-022`, `SEC-039`; `G-03.1` |
| Directly edit calculated rank | `INT-001`, `INT-002` |
| Overwrite published result history | `INT-013`, `INT-016` |
| Trust client-side payment status | `INT-031`, `INT-032` |
| Circumvent audit logs | `INT-040`, `INT-041`; `G-01.6` |
| Give platform staff unrestricted tenant privileges | `PRM-047`, `PRM-051`, `TEN-028`, `TEN-029` |

Nine of the eleven resolve to a register id, which is the point of the mapping: they are testable, so
they are tested. The two that resolve only to pipeline controls are the first two, and they are the
reason this section exists.

## 6. Human review

AI-GENERATED CODE opens with the governing sentence: "Treat AI-generated code as untrusted until
reviewed/tested." Reviewed and tested, not either.

| Rule | Detail |
|---|---|
| Review is mandatory on every change | No path to main without an approving review from someone other than the author |
| Agent-authored code is untrusted by default | Provenance does not lower the bar; a change that looks professional and compiles has demonstrated neither correctness nor safety |
| Protected-path changes need a designated reviewer | Per §5.2; general approval is insufficient |
| Security-relevant changes follow the spec's review format | WHEN I GIVE YOU MONKEYCODE OUTPUT prescribes eleven headings and a severity scale; a review of a security-relevant diff uses them |
| BLOCKER and CRITICAL findings stop progression | Per the spec's severity rule: progression is not approved while unresolved BLOCKER or CRITICAL problems affect security, tenant isolation, financial integrity, result integrity, exam confidentiality or data loss |
| No waiver | `../architecture/14-ACCEPTANCE-CRITERIA.md` §7: none may be waived by an engineer, and none may be waived by an agent |

Review cannot be automated and is not claimed to be. `SECURITY_TEST_REGISTER.md` §11 records it as an
obligation with no automated test on the grounds that the control is a person. The pipeline's
contribution is to make it impossible to merge without one, and to put the right information in front of
them — which is what §5.3's advisory guards are for.

## 7. Pipeline integrity

A gate is only as trustworthy as the system running it. From
`../deployment/DEPLOYMENT-ARCHITECTURE.md` §7:

| Control | Rule |
|---|---|
| Protected branches | No direct push to main, no force push, linear history |
| Required checks | Every stage in §3 is required, not advisory; a check that is skipped counts as failed |
| Least-privilege credentials | Build credentials cannot deploy; deploy credentials cannot alter branch protection |
| No secrets in pull-request builds | A build triggered by an untrusted branch has no access to deployment or provider credentials |
| Immutable artifacts | Build once, promote the same artifact; a rebuild between staging and production invalidates every staging result |
| Signed builds | Provenance is recorded and verified before deploy |
| Configuration is code | Pipeline definitions live in the repository and change through review, per §5.2 |

The no-secrets rule is the one that is routinely violated by convenience. A pipeline that exposes
provider credentials to a pull-request build has handed them to anyone who can open a pull request, and
the parsing-isolation work in `SEC-043` becomes theatre if CI does what the worker is forbidden to do.

## 8. Release and launch gates

Merge is not release and release is not launch. Three distinct gates, with distinct evidence.

| Gate | Requires | Recorded in |
|---|---|---|
| Merge | Stages 1 to 7 green; review per §6 | Pull request |
| Release | Merge gate, plus staging DAST and smoke, plus every `Release` row in the registers | Release approval record |
| Launch | Release gate, plus `CAP` gates `G-01` to `G-06`, plus the manual verifications in `TEST_STRATEGY.md` §10, plus independent security testing | `../deployment/PRODUCTION-READINESS.md` §9 verdict |

The launch gate is currently failed, and correctly so: no infrastructure is provisioned and no verdict
has been recorded.

## 9. Verifying the gates themselves

A pipeline whose controls have never been exercised is a pipeline whose controls are unknown. Every control
that can be exercised here must be demonstrated against a deliberately hostile change and the result
recorded. All 45 checks are demonstrated, including the schema controls: `ARC-017` and `ARC-018` read a
synthetic migration-built state, and the real-PostgreSQL isolation suite covers the raw-`RunSQL`
row-level-security migration that project state cannot see. No undemonstrated check remains. The residual
sentence that §9.2 records was a number for as long as the schema checks had no drivable input; it is now
empty rather than covered by a reassuring universal.

The demonstrations are executable, in `tools/ci/selftest/test_hostile_changes.py`, and they run on every
pull request as stage 3 of `tools/ci/run.sh`. That placement is deliberate: a table of demonstrations
performed once at implementation time proves the control worked once. A control that used to work is not a
control, so these re-prove it on every change.

Each demonstration builds the hostile change in a temporary copy of the repository, runs the real check
against it, and asserts the check fails. It then asserts the same check reports clean against the
unmodified copy, because a check that fires on everything is not evidence of anything.

Every row that reads **Demonstrated** names the check id it covers, and `DOC-007` resolves those ids
against the classes the suite constructs. A row asserting coverage that the suite does not provide is the
failure §9.1 records, so the table is now parsed rather than believed.

| Demonstration | Expected outcome | State |
|---|---|---|
| Delete a registered isolation test | `ARC-014` fails; merge refused | **Demonstrated** against a synthetic register and test tree, since neither exists here yet |
| Add a skip marker to a registered security test | `ARC-014` fails; merge refused | **Demonstrated** for `skip`, `skipif`, `xfail` and bare `return` |
| Add a test under `tests/tenancy/` with no register id | `ARC-015` fails; merge refused | **Demonstrated**, including a test citing an id no register defines |
| Add an ADR verification bullet with no register row | `ARC-016` fails; merge refused | **Demonstrated** as `OBL-001` |
| Lower a coverage floor without an ADR | Stage 3 fails; merge refused | **Demonstrated** as `REG-004`; deleting a floor row counts as lowering it to zero |
| Remove a register row | `REG-003` fails unless withdrawal is declared with a reason | **Demonstrated**, both the refusal and the accepted declared withdrawal |
| Blank an abuse-case coverage column | `OBL-002` fails | **Demonstrated**, and a new abuse case with no coverage row also fails |
| Edit a register status line to claim tests pass | `REG-005` and `DOC-006` fail | **Demonstrated**; honest negations still pass |
| Introduce a credential-shaped string | Stage 1 fails as `SEC-SCAN` | **Demonstrated** across seven credential shapes; placeholders do not fire |
| Add a retry or quarantine directive to pipeline configuration | `CFG-001` fails | **Demonstrated**; a commented-out directive does not fire |
| Deny the pipeline exists once it does | `PRE-002` fails | **Demonstrated**; drift is caught in both directions, in nine phrasings and in any document |
| Describe a closed blocker as still blocking | `PRE-003` fails | **Demonstrated**; narrating the closure passes, and an open blocker may still be called blocking |
| Corrupt a document's encoding: BOM, CRLF, tabs, no final newline | `DOC-001` fails | **Demonstrated** in all four shapes |
| Hide half a register inside an unclosed code fence | `DOC-002` fails | **Demonstrated**; the rows stay in the file and vanish from every renderer, so an unlabelled fence fails too |
| Break a trust-boundary diagram with an unquoted label | `DOC-003` fails | **Demonstrated** across all twelve Mermaid node shapes, a partially quoted label and an unterminated node; nine correct diagrams stay clean |
| Repoint a register citation at a section that no longer exists | `DOC-004` fails | **Demonstrated** per branch: a missing file, a renumbered section, a missing subsection whose parent still resolves, the second half of a continuation, a wrong directory on a document that exists, a path escaping the repository, an ambiguous basename, and the same citation broken in a docstring, a `spec_ref` and `run.sh`; seven accurate citations stay clean |
| Deform a register row: drop a column, empty a cell, invent a category or gate | `REG-001` fails | **Demonstrated** in four shapes |
| Reuse a register id on two rows | `REG-002` fails | **Demonstrated** within one register and across two, since a duplicate id makes one obligation report as covered by the other's test |
| Delete an architecture document's testing-obligations section | `OBL-003` fails | **Demonstrated**; emptying the section counts as deleting it |
| Cite a register id that no register defines | `OBL-004` fails | **Demonstrated** from an architecture document and from an ADR |
| Import a domain from `platform_core`, or another domain's model, or reach past another domain's services | `ARC-001`, `ARC-002`, `ARC-004`, `ARC-005` fail; merge refused | **Demonstrated** per rule: R1 and the `from domains.x import models` form for `ARC-001`, a two-module cycle and its acyclic control for `ARC-002`, both directions for `ARC-004`, and a policies module against the clean `services` route for `ARC-005` |
| Name a vendor in `domains/` or `platform_core/`, or access a model manager in `api/` | `ARC-003`, `ARC-006` fail; merge refused | **Demonstrated**, while the same vendor name in `integrations/` and a bare service call in `api/` stay clean |
| Add a domain package missing a required part, hard-code an academic structure, spell the product name, or touch money with a float | `ARC-007`, `ARC-008`, `ARC-009`, `ARC-010` fail; merge refused | **Demonstrated** in both the hostile and the clean direction for each of the four |
| Add a register obligation with no applicability mapping, or map an id no register defines | `APP-001` fails; merge refused | **Demonstrated** against a copy of the canonical map, both the unmapped row and the stale mapping |
| Weaken the stage 1 toolchain: unpin, drop a tool, drop a SAST family, defeat `strict`, swallow an exit status | `CFG-002` fails | **Demonstrated** in eleven shapes, including adding a stage 1 requirement with no tool behind it |
| Let an inert check stay inert once its precondition holds | `PRE-001` fails | **Demonstrated** in both directions: a precondition that starts holding, and an undeclared precondition that would otherwise be counted live by `DOC-007` and skipped by `PRE-001` |
| Leave an obligation in no state, or defer one whose prerequisite has arrived | `PRE-004` fails | **Demonstrated** in all six failure modes of §2.1 — unaccounted, activated, unknown obligation, stale deferral, two rows disagreeing, wrong stage — plus an `IMPLEMENTED` row backed only by an `INERT` check, a deferred stage whose prerequisite arrived, and four unparseable rows |
| Anchor a signed approval to a ref that does not resolve | `PRV-001` fails | **Demonstrated** against a synthetic ref store: an unresolvable anchor over a readable store, two short names, a branch, a remote-tracking ref, five ref names git itself refuses, each of the three bootstrap conditions separately, a pending field whose tag now exists, a branch shadowing the tag, a ref store that is corrupt or held in a worktree, and a ref cited in prose staying clean. Both clean runs are driven, the promoted and the pending, and each case sets the anchor state it attacks rather than reading it from the record — §9.4 is what that cost |
| Leave a stale count, or claim total coverage that does not exist | `DOC-007` fails | **Demonstrated** for a stale number, a number split across a line wrap, a false universal, a universal scoped to the live checks, a coverage fraction wrong in either half, a §9 row naming an undriven check and a pipeline check this table records nowhere; stating the *rule* passes, and so does an accurate fraction |
| Manipulate the RLS toggle without declaring `TEN-004` or `TEN-005`, narrow a parameterization list, omit a live domain's resources, leave a live domain out of the registry, or omit a role template | `ARC-011`, `ARC-012`, `ARC-013` fail; merge refused | **Demonstrated** against a synthetic test tree, resource registry and permission matrix; the real-PostgreSQL isolation suite exercises `ARC-011`'s input directly, `ARC-013` reads the endpoint set crossed with the role templates, and `ARC-012` is driven over synthetic live domains (`B-08`) |
| Break the unit or integration suite of a live domain | Stage 3 fails; merge refused | **Demonstrated** as `STG-003` against a synthetic domain package: a failing domain test reddens stage 3 and a passing one is clean, because the stage executes the suite through the project's own runner rather than reading a note that it passes |
| Leave a due `TEN` or `PRM` obligation with no evidence, or green one stage with another's suite | Stage 4 fails; merge refused | **Demonstrated** as `STG-004` against a synthetic repository: a live domain passes stage 3 but stage 4 fails because no test in `tests/tenancy/` declares `TEN-001` to `TEN-003`, so a passing unit suite cannot discharge the isolation stage |
| Break the integrity or security evidence a live service must satisfy | Stage 5 fails; merge refused | **Demonstrated** as `STG-005` against a synthetic service module: a failing registered security test reddens stage 5 and a passing one is clean |
| Introduce an identity-plane or permission-namespace schema regression | `ARC-017`, `ARC-018` fail | **Demonstrated** against a synthetic migration-built state: a platform marker on the tenant user, the two planes sharing one table, a tenant permission without the namespace constraint, and a collapsed platform permission table |
| Introduce an irreversible or destructive migration | `MIG-001` fails; merge refused | **Demonstrated**: a `RunSQL` with no reverse, a `RunPython` with no reverse, and a `RemoveField` with no authorising ADR; a reversible migration citing a decision stays clean |
| Re-run a failed stage 4 job hoping for green | No retry available | **Deferred.** `CFG-001` demonstrates that no retry directive may be configured; that a *host* offers no re-run button is a host setting |
| Approve one's own protected-path change | Refused by branch protection | **Deferred to host.** Not implementable in a repository; see §10 |
| Push directly to main | Refused | **Deferred to host.** Same reason |
| Weaken the pipeline definition itself | Designated review required | **Partly demonstrated as `CFG-002`, otherwise deferred to host.** `CFG-002` refuses the in-repository half — unpinning a tool, dropping a SAST family, swallowing a step's exit status. Requiring a designated reviewer is code-ownership configuration; `tools/ci/` is in the protected-path list of §5.2 and that half takes effect when a host applies it |

Four rows are the honest residual, and they divide into two kinds. Branch protection, self-approval,
required-check configuration and the absence of a host re-run button are enforced by whoever hosts the
repository, and no file committed inside a repository can prevent a write to that repository. The last
row is split rather than deferred whole, because reporting the demonstrable half as deferred would
understate what runs, which §2 forbids in the same breath as overstating it. Recording all four rather
than quietly dropping them is what makes the gap reviewable when a host is chosen.

### 9.1 What the `PRE-002` row cost to earn

The `PRE-002` row read **Demonstrated** while the control was not covering this repository, and the case is
recorded here rather than quietly fixed, because it is the clearest available example of how a green
demonstration can certify a control that is not working.

`PRE-002` fails the build when a document denies that the pipeline exists. Two design choices made it
narrower than its own description. It matched four fixed phrasings, and it scanned five enumerated
documents. Both were reasonable in isolation and wrong together: four stale sentences were live in four
documents, and every one of them escaped — two by substituting "gate" or "CI pipeline" for the noun the
patterns expected, two by substituting a verb of running for a verb of existing, and three by sitting in
files outside the list. The demonstration passed throughout, because it wrote the exact phrasing the check
was written against into one of the five files it was known to read.

The four sentences are not reproduced here. They are parametrized in
`tools/ci/selftest/test_hostile_changes.py`, which is both the honest place for them — an executable list
cannot drift from the check the way a prose list can — and the only place they can live, since this document
is scanned and a quotation is indistinguishable from a claim. That constraint is not worked around with a
suppression marker: a marker an author may apply to a quotation is a marker an agent may apply to a stale
denial, and `PRE-002` exists because a control whose enforcement depends on the phrasing of the thing it
inspects is not a control.

Two corrections, and the second is the general one. The patterns now alternate over the noun and the verb,
so "gate", "pipeline" and "check" are interchangeable and so are the verbs of running and existing. More
importantly the file list inverted: every markdown document is scanned, and only documents of record are
exempt — the ADRs and `../architecture/13-CONTRADICTIONS-AND-ASSUMPTIONS.md`, whose purpose is to preserve
what was true when they were written. An allowlist of scanned files degrades silently as documents are
added. An exemption list degrades loudly, because a new document is covered from the moment it exists.

The nine phrasings and six documents in the demonstration are now parametrized, and four of the phrasings
are the sentences that actually escaped. A demonstration built only from phrasings the author already
thought of tests the author's imagination, not the control.

Until every row above reads Demonstrated, the gates in this document are not operational and no document
may describe them as such. `../architecture/14-ACCEPTANCE-CRITERIA.md` §6 holds the state of `B-07`.

### 9.2 What the `DOC-007` row cost to earn

`DOC-007` had the same defect as `PRE-002`, in three variants, and it is recorded here for the same reason:
each variant looked like caution and produced a control that could not fire.

The first was an exemption applied to the wrong quantity. `DOC-007` refuses a universal claim of total
demonstration coverage, and it excluded the schema-introspecting checks from the population that claim
ranges over — they need a built schema, so the suite has nothing to drive. The reasoning is sound; the
consequence was that the residual became empty, and a universal with an empty residual is vacuously true.
The control that exists to refuse an overclaim of coverage would have accepted the overclaim while `ARC-017`
and `ARC-018` had no demonstration. The population is now read from the sentence: a claim about the checks
that report a verdict is held to those, a claim about all of them is held to all of them. §2's first row is
the reason both are needed — it is accurate, and a check that fails the build on accurate writing is a check
somebody deletes (§5.3).

The second and third were false positives against true sentences, and they are the more instructive half. A
coverage fraction states two numbers. `DOC-007` read the denominator as the covered count, so the sentence
in §9 that states this pipeline's own residual was reported as claiming coverage it does not claim. When the
two were separated, the number pattern matched a digit inside a longer number and reported a figure that
appears nowhere in the document. Neither is a missed attack, so neither reads as a security failure — and
both are worse than a miss, because a finding a reviewer cannot reproduce by reading the line it names is
how a reviewer learns to disregard the check. §5.3 is the record of what happens next. Both halves of a
fraction are now verified independently, and there are demonstrations for an accurate fraction passing and
for a fraction wrong in either half failing.

The general lesson is the one §9.1 states in the other direction. `PRE-002` was too narrow about what it
inspected; `DOC-007` was too narrow about the population it measured and too loose about what counted as a
number. Both failures were invisible in a green build, and neither would have been found by reading the
check's own description, which was accurate about its intent in every case.

### 9.3 What the `DOC-004` row cost to earn

The third instance, and the one that shows a green demonstration certifying a code path it never entered.

`DOC-004` resolves a section reference — `docs/architecture/05-AUTHORIZATION.md` §2 — against the numbered
headings of the document it names. Where the reference was a subsection, it verified only down to the first
dot: §2.1 that did not resolve fell back to asking whether §2 existed, and passed if it did.

That fallback removed exactly the references worth following. A reference to a whole section points at a
topic; a reference to a subsection points at a specific obligation inside a long document, which is the
only kind of citation precise enough to settle an argument. 49 exist. 13 are to `docs/database/ERD.md`
§1.1, which carries the resolution of `C-16` — the identity-plane contradiction that blocked the first
module in the V1 sequence — and a reader following one of those to a renumbered §1 lands on the boolean
discriminator ADR-0016 rejected. That is not a broken link. That is the reader arriving at the superseded
answer with no indication anything is wrong.

What it was hiding here: `14-ACCEPTANCE-CRITERIA.md` §6 cited this document's §2.1 as the authority for
splitting `B-07` into `B-07A` and `B-07B`, through a green build, and no such section had ever been
written. The blocker that gates every business module pointed its own scope definition at nothing. §2.1
exists now because the check started reading the reference.

The demonstration was green throughout, and that is the half worth recording. It appends a reference to
§99 and asserts the check fails. §99 has no dot, so it exercised the exact-match arm and never reached the
fallback — the test drove the code path that worked, past the code path that did not, and reported the
control as demonstrated. §9's table read **Demonstrated** for `DOC-004` while the defect was live, exactly
as it did for `PRE-002`.

So a demonstration proves behaviour, not association with a check id. `DOC-007` resolves the ids in this
table against the classes the suite constructs, which is a real control and is not this one: it asserts
that something drives the check, never that what it drives is the part that matters. A demonstration whose
hostile change avoids a branch is evidence about the branch it took. The repair is per-branch cases —
dotted where the parent resolves, undotted, continuation, and the passing forms of each — not a stronger
assertion on the one case that already worked.

Two more holes surfaced with it, and the second is worse than the one that started this.

"`DEPLOYMENT-ARCHITECTURE.md` §7 and §12" asserts two sections exist, and only the first was read, in 21
places. The second half of that sentence is where a renumbering lands unnoticed, because the eye checks a
citation once and moves on.

And the path itself was discarded before it could be found wrong. The pattern began the document path at a
word character, so `../architecture/05-AUTHORIZATION.md` was truncated to
`architecture/05-AUTHORIZATION.md`, which resolves neither against the citing directory nor against the
repository root. Every such reference then reached the last arm, which searches by filename, and was
verified against whichever document carried that name. 444 citations here are written with a `../` prefix
— so this was not an edge case, it was how the whole population was resolved, and a citation pointing at
the wrong directory could not be reported because the wrong part was the part being thrown away. Both such
citations in the repository were in the pipeline's own source, and neither was reported until the filename
fallback stopped covering for them. It also meant no section reference could ever reach the guard that
refuses paths resolving outside the repository, since no `../` survived to be resolved: a safety guard
unreachable from the input it guards is a comment, not a control.

The repair distinguishes what the two citation forms claim. `CI_GATES.md` §5.2 names a document and leaves
its location open, so searching by filename is what the author meant. `../architecture/ERD.md` asserts a
location, and when that assertion is false the honest answer is that the reference is broken — not to go
looking for a document the citation does not point at.

All three were consequences of one decision: the check was written to find broken *links*, and a section
reference is not a link. Where §9.1's control was too narrow about the files it read and §9.2's was too
narrow about the population it measured, this one was too narrow about what counted as a claim — and then
too generous about what counted as satisfying one. All were accurate about their intent, all were green,
and all needed something outside the check to notice, which is what this subsection and the two before it
are for.

Two limits are stated rather than left implicit, because an unstated limit in a reference checker reads as
coverage. A target document with no numbered headings is skipped, since a section number cannot be resolved
against prose headings either way. And ADR section references are out of scope: `ADR-0016` §1 means the
first item of the numbered decision list, not a heading, so resolving 238 of them against headings would
produce 238 findings that are all wrong. Their integrity belongs to `OBL-001`, which reads the verification
bullets themselves.

### 9.4 What the `PRV-001` row cost to earn

The fourth instance, and the only one where the repository moving is what broke the demonstrations. It is
recorded because it is the failure mode a project acquires the moment it starts having history.

`PRV-001` was written while the baseline anchor was `Baseline-Ref-Pending` and `B-06` was Open — the
bootstrap state, and the state nine of its demonstrations silently took as their starting point. None of
them said so. They copied the repository, applied their hostile change and asserted the finding, and the
precondition each attack depended on came from whatever the sign-off record happened to say.

Then the record changed, as it was always going to: the tag was created, the field was promoted, `B-06`
closed. All nine went red in the same commit. Every one of them was still failing the check and
still asserting a real finding, and not one was still attacking the case its name claims. The clean-run
half was worse than red. `test_the_unmodified_repository_passes` asserted PASS over a working copy with no
ref store at all, so once the anchor was the promoted form the sentence it was really asserting was that
`PRV-001` tolerates a `Baseline-Ref` it cannot resolve — the exact defect the check exists to refuse,
asserted as the check's own clean-run evidence.

The repair is that a demonstration states the precondition it attacks. `enter_bootstrap` puts the anchor
back to pending and `B-06` back to Open, every bootstrap case calls it, and the cases about the promoted
form build a ref store holding the tag. Two clean runs are now driven rather than one, because the pending
state stopped being the repository's state and a gate demonstrated only by its refusals is
indistinguishable from a gate that refuses everything.

One repair went further than restoring red-to-green. The nine phrasings case in §9.1 has an analogue here:
`test_a_malformed_or_mutable_anchor_fails_prv_001` asserted that its expected message was *among* the
findings, and with `B-06` recorded Closed each of its nine cases also produced "B-06 is Closed and no
anchor resolves" — true, unrelated to the malformed ref, and enough to keep the assertion green if the
malformed-ref clause were deleted outright. It now asserts exactly one finding. A demonstration that
passes on a finding it did not aim at is a demonstration that survives the removal of the thing it tests.

The general lesson sits beside the three above rather than inside them. §9.1's control was too narrow about
the files it read, §9.2's about the population it measured, §9.3's about what counted as a claim. This one
was accurate, adequately scoped and fully demonstrated on the day it was written, and it decayed anyway,
because its evidence depended on a document that was expected to change. A demonstration is a claim about
behaviour under a stated condition; where the condition is left implicit, the demonstration expires
silently on the commit that alters it. The only reason this was caught is that all nine failed loudly at
once — had the promotion moved only one of them out from under its precondition, the remaining eight would
have gone on reporting a control that was no longer being tested.

## 10. What CI cannot do

Recorded so the boundary is deliberate.

| Limit | Consequence |
|---|---|
| CI cannot prove a control is sufficient, only that a named check passed | The registers must be reviewed for gaps; `SECURITY_TEST_REGISTER.md` §9 is that review surface |
| CI cannot detect a control that was never written | `ARC-016` narrows this to obligations someone documented, which is not the same as all obligations |
| CI cannot judge intent | A diff that weakens a control while adding a plausible test defeats every automated check here and is caught, if at all, by §6 |
| CI cannot test infrastructure it has no access to | Hence the `CAP` category and `../deployment/PRODUCTION-READINESS.md` |
| CI cannot be trusted if it can modify itself | §7 configuration-as-code and §5.2 pipeline protection; ultimately this rests on the repository host's access controls |

The third row is the honest residual risk of this entire document. Every control in §5 raises the cost of
removing a security control; none makes it impossible. The design assumption is that a reviewer looking
at a declaration that says "this pull request removes 14 assertions from the tenant-isolation suite" will
ask why, and that assumption is a person, not a check.
