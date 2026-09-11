# ADR-0001 — Modular Django monolith, not microservices

Status: Accepted 2026-09-03 (`../architecture/14-ACCEPTANCE-CRITERIA.md` §7)
Date: 2026-09-02
Traces to: MASTER_PRODUCT_SPEC.md — TECHNOLOGY, ENGINEERING APPROACH, GENERAL ENGINEERING PRINCIPLE

## Context

ZayClass OS is a large system: twenty-odd business domains, a control plane, exam delivery,
financial ledgers, document ingestion and analytics. Systems of this surface area frequently get
decomposed into services early, on the theory that size justifies distribution.

The spec forecloses that reasoning: "Use a modular Django monolith initially. Do NOT prematurely
introduce microservices" (TECHNOLOGY) and "Do not recommend microservices merely because the
project is large. Require evidence before increasing architectural complexity"
(ENGINEERING APPROACH).

There is also a business reality. The initial team is small, the first customers are pilot
schools, and distributed systems impose a permanent operational tax — network partitions,
distributed transactions, eventual consistency in places where the domain demands atomicity, and
an order-of-magnitude harder debugging story.

## Decision

Build a single Django deployable containing all domains, with asynchronous workers running the
same codebase, backed by one PostgreSQL cluster.

Modularity is enforced structurally rather than by process boundaries:

- Each domain owns its models and exposes service functions as its only public surface.
- Cross-domain imports are limited to `domains.<x>.services`; importing another domain's models
  or selectors fails an architecture test.
- No cyclic dependencies between domains.
- The kernel (`platform_core`) may not import from `domains`, `control_plane`, `integrations` or
  `api`.
- Provider access happens only through ports, so external systems are already decoupled.

See `../architecture/01-MODULE-BOUNDARIES.md` for the enforcement mechanisms.

## Consequences

Positive:

- Atomic transactions across domains where the domain genuinely requires it. Score change,
  ranking recalculation, audit and outbox write all commit or all fail. Achieving that across
  services would require sagas and compensating transactions for something PostgreSQL does
  correctly in one statement block.
- One deployment, one migration path, one set of dashboards. A small team can operate it.
- Refactoring across boundaries is cheap while the domain model is still being learned. Boundary
  mistakes are recoverable rather than frozen into APIs.

Negative, and accepted:

- A bad deploy affects every tenant. Mitigated by staged rollout, health gating, fast rollback and
  feature flags (`../deployment/DEPLOYMENT-ARCHITECTURE.md` §7), not by decomposition.
- No per-domain independent scaling of the web tier. Partially mitigated by queue isolation, which
  gives independent scaling where the load actually concentrates.
- Boundary discipline depends on enforcement. Without the architecture tests this becomes a
  conventional monolith within a year. The tests are therefore not optional.
- One database means noisy-neighbour risk. Mitigated by statement timeouts, per-tenant quotas and
  index discipline.

## Alternatives considered

| Alternative | Rejected because |
|---|---|
| Microservices per domain | Prohibited by the spec absent evidence; adds distributed-transaction complexity to a domain that needs atomicity for results and finance |
| Separate service for exam delivery | Superficially attractive for isolation, but delivery needs enrollment, eligibility, question bank and audit in the same authorization path. Revisit only with measured evidence |
| Separate service for the control plane | Isolation is achieved by separate identity, permission namespace and hostname (ADR-0016) without a second deployment |
| Distributed monolith via shared database and multiple apps | Worst of both: coupling without transactional clarity |

## Revisit when

Measured evidence exists of a specific bottleneck that co-deployment causes and modular
boundaries cannot solve. Candidates most likely to justify extraction later: document parsing
(already isolated at the worker level, ADR-0015), and analytics read models. Any proposal must
include measurements, not projections.
