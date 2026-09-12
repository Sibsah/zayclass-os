# ZayClass OS

The Operating System for Education

ZayClass OS is a configurable, multi-tenant School Operating System designed to provide schools with academic management, finance, communication, learning, administration, analytics and future educational capabilities through one secure platform.

IMPORTANT

This repository represents production commercial software.

Before contributing, read the repository documentation in the order the specification sets out
(MASTER_PRODUCT_SPEC.md, SOURCE OF TRUTH):

1. AGENTS.md
2. docs/MASTER_PRODUCT_SPEC.md
3. docs/product/
4. docs/architecture/
5. docs/decisions/
6. docs/security/
7. docs/database/
8. docs/testing/
9. docs/deployment/
10. docs/roadmap/
11. Relevant source code

## Current state

The architecture baseline is **approved for entry to the Security Phase**, 2026-09-03
(docs/architecture/14-ACCEPTANCE-CRITERIA.md §7). All twenty-two ADRs are now Accepted and binding.

Approval was narrow and deliberately so: it permits specification and security work, not business-module
implementation. Prompt 3 technical foundation lives under `config/` and `api/`; Prompt 4 added the
identity and tenancy primitives under `platform_core/`; Prompt 5 added authorization, MFA and session
work. None is a business module. Prompt 6 has been partially started (`web/`, `platform_core/branding/`)
and is not complete. This tree was reconstructed from an exported snapshot on 2026-09-11, so the
historical baseline tag does not resolve here: the recovered baseline is being established under the
bootstrap sequence in docs/architecture/14-ACCEPTANCE-CRITERIA.md §7, recorded in
docs/architecture/RECOVERY-BASELINE.md, and `B-06` is Open on that requirement until the recovered tag
exists. `B-07` remains Open: `B-07A` is satisfied and does not block that foundation; `B-07B` lands in
the same pull request as the artifact it inspects, and before the first business module.

The current state of every outstanding item is docs/architecture/14-ACCEPTANCE-CRITERIA.md §6. That table
is the authority on project state; anything said here is a summary of it.

Four things are worth knowing before reading further:

- docs/product/ is approved and retained as reading-order item 3. It restates authority held elsewhere and
  decides nothing: it is subordinate to the master specification, the product decisions and the ADRs.
- Register coverage is partial. docs/testing/ contains the strategy and the registers that enumerate every
  mandatory security, tenant-isolation, authorization and integrity obligation. The Prompt-4 applicable
  clauses are evidenced by protected, database-free tests under `tests/tenancy/`, `tests/authorization/`
  and `tests/security/`; the remaining rows are still obligations with nothing behind them, and only a
  clause with its own test may be described as covered. `B-08` is narrowed, not closed.
- The CI pipeline is partially implemented. `B-07` stays Open. `B-07A` is satisfied and does not block
  Prompt 3 technical foundation; `B-07B` gates business-module work and same-PR artifact inspection.
  tools/ci/run.sh runs 42 checks over the documents, registers, ADR obligations and protected tests — 41
  report a verdict, 1 reports INERT — and 257 hostile-change demonstrations assert that the controls refuse
  the changes they exist to refuse. Every check is demonstrated, including `ARC-017` and `ARC-018`, which
  report verdicts over the migration-built schema. What is not covered: the test stages (stages 3, 4 and
  5), the one registered-suite check that remains inert (`ARC-012`), and every host-enforced
  control — protected paths, no self-approval, no direct push to main.
  docs/testing/CI_GATES.md §2.1 draws the boundary. Do not describe the gates as operational, and do not
  describe them as absent.
- Production readiness is failed, because no infrastructure is provisioned
  (docs/deployment/PRODUCTION-READINESS.md §9). Host verification blocks pilot; host provisioning blocks
  production; neither blocks the Security Phase.

No implementation decision should contradict the master specification without a documented and
approved architecture or product decision.
