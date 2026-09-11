# ADR-0002 — Django Ninja as the API framework

Status: Accepted 2026-09-03 (`../architecture/14-ACCEPTANCE-CRITERIA.md` §7)
Date: 2026-09-02
Traces to: MASTER_PRODUCT_SPEC.md — TECHNOLOGY, CORE ENGINEERING REQUIREMENTS

## Context

"Django REST Framework or Django Ninja" (TECHNOLOGY). The spec permits either, so a choice is
required and must be justified rather than assumed.

Requirements bearing on the choice: type hints, consistent error responses, pagination, versioned
APIs, and APIs usable by future Flutter, React Native or native clients
(CORE ENGINEERING REQUIREMENTS, TECHNOLOGY).

The authorization architecture constrains the choice more than any framework feature. Permission
enforcement lives in service functions and policy objects, not in view-layer classes
(`../architecture/05-AUTHORIZATION.md` §6). A framework whose main authorization idiom is a
view-attached permission class encourages exactly the pattern the spec forbids: "Repeating
permission logic throughout views" (CORE ENGINEERING REQUIREMENTS).

## Decision

Use Django Ninja for both `api/v1/` (tenant plane) and `api/platform/` (control plane).

Consequences for how it is used:

- Request and response schemas are Pydantic models, giving validated, typed contracts.
- OpenAPI is generated from those schemas, which is what future native clients consume.
- Handlers are thin functions: resolve caller, validate input, call exactly one service, render.
  No ORM access, no transactions, no business branching in the handler
  (`../architecture/01-MODULE-BOUNDARIES.md` §8).
- A uniform error envelope is implemented as an exception-handling layer mapping domain errors to
  stable machine-readable codes.
- Pagination is a shared schema applied to every collection endpoint, with an enforced maximum page
  size (LOW BANDWIDTH).
- Route-level permission declarations exist for coarse early rejection only. The service remains
  the authoritative gate. This redundancy is defense in depth, and the test suite verifies the
  service refuses even when the route check is bypassed.

## Consequences

Positive:

- Type hints are load-bearing rather than decorative, and mismatches surface in static checking.
- Function-based handlers make it structurally awkward to accumulate business logic in views,
  which is the failure mode the spec names first.
- Generated OpenAPI keeps mobile clients honest without hand-maintained documentation.
- Async support available if a later requirement needs it.

Negative, and accepted:

- Smaller ecosystem than DRF. Fewer ready-made packages; more code written deliberately. For
  authorization this is an advantage, since generic packages tend to assume view-level
  permissions.
- The team may be more familiar with DRF. Mitigated by the thinness of the interface layer —
  little framework-specific knowledge is needed when handlers are five lines.
- Pydantic schema duplication alongside Django models. Accepted deliberately: the API contract
  should not be a mechanical projection of the database schema, because that couples clients to
  internal structure and leaks fields.

## Alternatives considered

| Alternative | Rejected because |
|---|---|
| Django REST Framework | Viable and permitted. Its serializer and permission-class idioms pull authorization into the view layer, and its ModelSerializer default encourages exposing model shape directly. Both conflict with this architecture |
| Both, per plane | Two idioms, two error envelopes, two documentation generators, no benefit |
| Plain Django views with manual JSON | Loses schema validation and OpenAPI generation for no gain |
| GraphQL | Object-level authorization across an arbitrary query graph is substantially harder to guarantee. In a system holding children's records, exam content and finances, a fixed endpoint surface with explicit per-endpoint authorization is the safer contract |

## Notes

This decision is reversible at moderate cost precisely because handlers are thin and all business
logic sits behind service functions. If DRF later proves necessary, the interface layer is
rewritten and the domains are untouched. That property is worth more than the framework choice
itself.
