# Security Phase Exit Criteria

Status: Proposed
Traces to: MASTER_PRODUCT_SPEC.md — SECURITY, SECURITY STANDARD, CRITICAL SECURITY PRINCIPLE, DEVELOPMENT RULE, REVIEW SEVERITY, AI-GENERATED CODE, TESTING, PLATFORM SECURITY TEST
Authority: subordinate to `../MASTER_PRODUCT_SPEC.md`, `../PRODUCT_DECISIONS.md` and the accepted ADRs
Companion to: `THREAT-MODEL.md`, `PERMISSION-MATRIX.md`, `ASSUME-BREACH.md`, `../architecture/14-ACCEPTANCE-CRITERIA.md` §6, `../testing/CI_GATES.md` §2.1

## 1. Why this document exists

Architecture baseline approval (`../architecture/14-ACCEPTANCE-CRITERIA.md` §7) authorised entry to
the Security Phase. It did not define when that phase may end. This document does.

It is the gate between security-architecture work and Prompt 3 technical foundation. It is not a
production-readiness verdict, not a penetration-test report, and not a claim that any register row
is implemented.

## 2. What exit means

Security Phase exit means only:

**Security architecture is sufficiently defined to begin technical foundation implementation.**

That sentence is the whole claim. Everything else in this file is evidence for or against it.

Prompt 3 technical foundation is not a business module. `B-07` remains Open. `B-07A` is satisfied and
does not block that foundation. `B-07B` lands in the same pull request as the artifact it inspects,
never after, and before the first business module (`../testing/CI_GATES.md` §2.1,
`../architecture/14-ACCEPTANCE-CRITERIA.md` §6).

## 3. What exit does not mean

Exit does **not** mean any of the following, and no document may cite this file as evidence of them:

- production ready
- penetration tested
- impossible to hack
- all controls implemented
- all register obligations executable or passing
- ASVS certified
- `B-07` Closed
- `B-08` Closed
- a host selected or provisioned
- business modules authorised

`INERT` is not `PASS`. Nothing in `../testing/` may be described as passing. Host-enforced controls
are unimplementable here (`B-10`).

## 4. Exit conditions

All of the following must hold. A single failure is a `NOT_READY_FOR_PROMPT_3` verdict.

| # | Condition | Evidence |
|---|---|---|
| E-01 | Baseline provenance resolves | `refs/tags/zayclass-pre-code-baseline-v1` peels to `7ae58c58`; `PRV-001` reports a verdict; the tag is not moved (`../architecture/14-ACCEPTANCE-CRITERIA.md` §7) |
| E-02 | `B-07A` is satisfied | `../architecture/14-ACCEPTANCE-CRITERIA.md` §6; `../testing/CI_GATES.md` §2.1 |
| E-03 | Threat model exists | `THREAT-MODEL.md` |
| E-04 | Authorization and tenant-security architecture are sufficiently defined | `../architecture/03-TENANCY.md`, `../architecture/04-AUTHENTICATION.md`, `../architecture/05-AUTHORIZATION.md`, ADR-0003, ADR-0013, ADR-0016, `PERMISSION-MATRIX.md`, `../database/ERD.md` §1 and §1.1 |
| E-05 | Assume-Breach review is complete | `ASSUME-BREACH.md` |
| E-06 | Prompt 3 security requirements are traceable | `ASSUME-BREACH.md` §14 and the register rows it cites |
| E-07 | Applicable pre-code pipeline has 0 FAIL | `tools/ci/run.sh`; 4 checks remain `INERT` (`ARC-014`, `ARC-015`, `ARC-017`, `ARC-018`) and are not described as `PASS` |
| E-08 | No unresolved BLOCKER or CRITICAL specifically blocks Prompt 3 | §8 of this document; `../architecture/14-ACCEPTANCE-CRITERIA.md` §6 |
| E-09 | Later-phase controls are assigned to explicit future gates | §7 of this document; `B-07B`, `B-08` to `B-15` |

## 5. Evidence against each condition

| # | State | Note |
|---|---|---|
| E-01 | Met | Tag object recorded in §7; `PRV-001` must never require `tag == HEAD` |
| E-02 | Met | Document, register, obligation, toolchain and self-verification controls run |
| E-03 | Met | Fifty original abuse cases plus the Assume-Breach additions in `THREAT-MODEL.md` §6 |
| E-04 | Met | Seven-layer authorization, RLS, separate `PLATFORM_PRINCIPAL`, no role-name checks |
| E-05 | Met | `ASSUME-BREACH.md` |
| E-06 | Met | Each Prompt 3 requirement in `ASSUME-BREACH.md` §14 names a register id or an explicit later gate |
| E-07 | Met | `tools/ci/run.sh`: 0 FAIL; the test-tree and schema checks report INERT rather than PASS, as `B-08` records |
| E-08 | Met as architecture | No Prompt 3 BLOCKER or CRITICAL remains after the B-07A/B split. `B-07B` is not a Prompt 3 ban |
| E-09 | Met | §7 and §8 |

## 6. Prompt 3 boundary

In scope for Prompt 3 technical foundation, once this document's verdict is `READY_FOR_PROMPT_3`:

- repository layout, toolchain, settings skeleton, and CI wiring that does not inspect missing artifacts
- identity and tenancy *schema and ports* only to the extent the architecture already specifies them
- no business module, no domain package under `domains/` without `ARC-001` to `ARC-013` in the same pull request (`B-07B`)
- no test tree without `ARC-014` and `ARC-015` leaving `INERT` (`PRE-001`, `PRE-004`)
- no migration without `ARC-017` and `ARC-018` leaving `INERT`

Out of scope, and still forbidden:

- Django models, migrations, endpoints or UI for a business module
- closing `ARC-017` or `ARC-018` by invention
- implementing `ARC-001` to `ARC-013` before a domain package exists
- selecting a host, configuring a remote, moving the baseline tag
- resolving `B-12` or `B-13` without safeguarding-lead or DPO authority
- inventing `B-14` or `B-15` product decisions

## 7. Later-phase controls

Assigned so they cannot silently re-block Prompt 3, and cannot remain deferred after their
prerequisite arrives.

| Control | Gate | Prerequisite |
|---|---|---|
| `ARC-001` to `ARC-013` | `B-07B`, same PR as first `domains/` or `platform_core/` package | `no-domain-package` |
| Stages 3 to 5; `ARC-014`, `ARC-015` | `B-07B` / `B-08` | `no-tests` |
| `ARC-017`, `ARC-018`, migration safety | `B-07B` | `no-migrations` |
| Protected paths, no self-approval, no direct push to main | `B-10` | host |
| Executable register coverage | `B-08`, `BLOCKS_PILOT` | application code |
| Host capability verification | `B-09`, `BLOCKS_PILOT` | a candidate host |
| Host provisioning, residency, retention schedule | `B-10`, `B-13`, C-08, C-13; `BLOCKS_PRODUCTION` | legal and operational decisions |
| Restricted-module designated roles | `B-12`; restricted modules only | safeguarding lead |
| Per-module enums, attendance table, C-14, C-15 | `B-14`, `B-15`; the named module | product decisions |
| Independent security testing, DAST, restore drills | Launch / `CAP` | provisioned environment |
| WAF, DDoS, bot edge, SBOM, artifact signing | Production / operations | host and release engineering |

`PRE-001` and `PRE-004` keep watching the `B-07B` transitions.

## 8. B-08 through B-15

Canonical states remain `../architecture/14-ACCEPTANCE-CRITERIA.md` §6. Restated here only to
prevent later-module, legal or hosting work from being misread as a Prompt 3 ban.

| ID | Blocks | Prompt 3? |
|---|---|---|
| `B-07` | Open. `B-07A` satisfied; `B-07B` same-PR as artifacts, before first business module | No, provided `B-07A` stays satisfied |
| `B-08` | `BLOCKS_PILOT` | No |
| `B-09` | `BLOCKS_PILOT` | No |
| `B-10` | `BLOCKS_PRODUCTION` | No |
| `B-11` | Closed. Identity module is not blocked on C-16 | No |
| `B-12` | Restricted modules only | No |
| `B-13` | `BLOCKS_PRODUCTION` | No |
| `B-14` | Per named module; C-08 and C-13 are `BLOCKS_PRODUCTION` | No |
| `B-15` | Per named module (`../product/WORKFLOWS.md` §14) | No |

## 9. Verdict

`READY_FOR_PROMPT_3`. Recorded after `tools/ci/run.sh` reported 0 FAIL.

| Field | Value |
|---|---|
| Claim | Security architecture is sufficiently defined to begin technical foundation implementation |
| Prompt 3 | Permitted as technical foundation only, not as business modules |
| `B-07` | Remains Open |
| Production | Not asserted |

Independent penetration testing and production security review remain later gates. The implemented
test suite does not exist yet (`B-08`). `INERT` is not `PASS`.
