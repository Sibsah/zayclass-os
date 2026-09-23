# Architecture Decision Records

Status: **All twenty-eight ADRs are Accepted.** ADR-0001 to ADR-0015 were Accepted on 2026-09-03 at
Architecture Phase sign-off (`../architecture/14-ACCEPTANCE-CRITERIA.md` §7). ADR-0016 to ADR-0022 were
already Accepted, because they implement recorded product decisions PD-031 to PD-037 and did not depend on
the phase gate. ADR-0023 is **Accepted** as explicit founder sign-off (2026-09-12) on the initial-owner
provisioning and invitation trust-bootstrap decision for Prompt 8; it reaffirms ADR-0013 and ADR-0016 and
amends neither. ADR-0024 is **Accepted** as explicit founder sign-off (2026-09-15) on the role-delegation
ceiling and owner-governance decision that implements PD-057; it amends ADR-0013's delegation rule and
reaffirms ADR-0013 and ADR-0023. ADR-0025 is **Accepted** as explicit founder sign-off (2026-09-15) on the
owner-invitation bootstrap context that runs ADR-0023 §1 event 2 before any `SCHOOL_MEMBERSHIP` exists; it
clarifies ADR-0023 and amends neither ADR-0023, ADR-0013 nor ADR-0016.

ADR-0026 is **Accepted** as explicit founder sign-off (2026-09-18) on the operator-only local bootstrap
of the first platform principal and its Platform Owner authority; it reaffirms ADR-0013, ADR-0016 and
ADR-0023 and amends none of them.

ADR-0027 is **Accepted** as explicit founder sign-off (2026-09-22) on the WhatsApp notification channel
and its vendor-neutral, unconfigured-by-default port; it reaffirms ADR-0020, ADR-0006 and the rule that no
vendor name enters the kernel, and it amends none of them.

ADR-0028 is **Accepted** as explicit founder sign-off (2026-09-23) on scope-bound grants: a grant's
`scope_ref` confines the bundle it carries, and the scope layer is enforced at read, not only at
delegation; it reaffirms ADR-0013 and ADR-0024 and amends neither, and it makes PRM-004 and PRM-014 the
register rows it carries.

Accepted means binding: an implementation that contradicts one of these is wrong, and the remedy is a new
superseding ADR rather than a divergent module. What sign-off did *not* do is make anything operational.
The gates are partially implemented and not operational, no test exists, and no host is provisioned —
`B-07` to `B-10` in `../architecture/14-ACCEPTANCE-CRITERIA.md` §6.

## Purpose

An ADR records a decision that was not fully determined by `../MASTER_PRODUCT_SPEC.md`, together
with the reasoning, the alternatives rejected, and the consequences accepted. Where the spec
already decided something, the ADR records the interpretation and the constraints it imposes
rather than pretending a choice existed.

The spec requires this artifact: "Produce ADRs" (DEVELOPMENT RULE, item 3).

## Index

| ADR | Title | Status |
|---|---|---|
| ADR-0001 | Modular Django monolith, not microservices | Accepted 2026-09-03 |
| ADR-0002 | Django Ninja as the API framework | Accepted 2026-09-03 |
| ADR-0003 | Shared-schema multi-tenancy with PostgreSQL RLS | Accepted 2026-09-03 |
| ADR-0004 | Group membership does not inherit school access | Accepted 2026-09-03 |
| ADR-0005 | Money as integer minor units with explicit currency | Accepted 2026-09-03 |
| ADR-0006 | Transactional outbox for domain events | Accepted 2026-09-03 |
| ADR-0007 | Append-only hash-chained audit log | Accepted 2026-09-03 |
| ADR-0008 | Ranking is derived server-side and never writable | Accepted 2026-09-03 |
| ADR-0009 | Immutable result publication with versioned amendments | Accepted 2026-09-03 |
| ADR-0010 | Canonical math representation for question content | Accepted 2026-09-03 |
| ADR-0011 | Per-question server-authorized exam delivery | Accepted 2026-09-03 |
| ADR-0012 | Defer realtime transport to V2 | Accepted 2026-09-03 |
| ADR-0013 | Permission registry and policy objects, never role-name checks | Accepted 2026-09-03 |
| ADR-0014 | Private object storage with short-lived signed URLs | Accepted 2026-09-03, amended by ADR-0022 |
| ADR-0015 | Isolated worker pool for untrusted document parsing | Accepted 2026-09-03 |
| ADR-0016 | Separate control plane identity and permission namespace | Accepted (PD-033) |
| ADR-0017 | Restriction and tombstoning instead of deletion | Accepted (PD-031), amended by ADR-0021 |
| ADR-0018 | Restricted-category records with break-glass access | Accepted (PD-032), amended by ADR-0019 and ADR-0020 |
| ADR-0019 | Three named exceptional-access classes | Accepted (PD-034) |
| ADR-0020 | Transactional security notification with honest delivery state | Accepted (PD-036) |
| ADR-0021 | Retention holds block erasure and destruction | Accepted (PD-035) |
| ADR-0022 | Storage classification and per-class protection | Accepted (PD-037) |
| ADR-0023 | Initial school owner provisioning and invitation trust bootstrap | Accepted (founder sign-off 2026-09-12) |
| ADR-0024 | Role-delegation ceiling and owner governance | Accepted (founder sign-off 2026-09-15); amends ADR-0013 |
| ADR-0025 | Owner-invitation bootstrap context for the pre-membership first owner | Accepted (founder sign-off 2026-09-15); clarifies ADR-0023 |
| ADR-0026 | Operator-only local bootstrap of the first platform principal | Accepted (founder sign-off 2026-09-18) |
| ADR-0027 | WhatsApp is a notification channel behind a vendor-neutral port, unconfigured by default | Accepted (founder sign-off 2026-09-22) |
| ADR-0028 | A grant's scope confines its bundle, and the scope layer is enforced at read | Accepted (founder sign-off 2026-09-23); reaffirms ADR-0013 and ADR-0024 |

ADR-0016 is Accepted, and the contradiction it once carried against `../database/ERD.md` is closed. The
ADR required a separate platform principal type; the ERD had implemented a boolean discriminator, which
ADR-0016 explicitly rejected. That was `C-16` / `B-11`, and it was resolved during the Security Phase in
favour of the ADR: `../database/ERD.md` §1.1 now defines `PLATFORM_PRINCIPAL` as its own entity and
`USER.is_platform_principal` is gone. The ADR was not amended, because it was not the document in error.
Which is the general lesson worth keeping: Accepted status did not make the downstream documents correct,
and it took a reader following the ADR into the ERD to notice.

## Amendment chain

Five accepted ADRs were amended by later accepted ADRs. The amendments are recorded in the amended
documents rather than by silent editing, because the reasoning that was wrong is as instructive as the
correction:

| Amended | By | What changed |
|---|---|---|
| ADR-0017 §4 | ADR-0021 | The retention override moved off the restriction row and became an independently created `RETENTION_HOLD`, enforced at every destruction path |
| ADR-0018 §4, §5 | ADR-0019 | One break-glass mechanism became three named access classes with per-class friction and notification policy |
| ADR-0018 §5 | ADR-0020 | The alerting guarantee became a security notification written in the grant's transaction; `alerted_at` was removed |
| ADR-0014 §2 | ADR-0022 | Bucket-per-purpose became a six-class storage taxonomy with protection applied by class |
| ADR-0013 Decision | ADR-0024 | The delegation rule went from a single permission to a per-permission subset test over a whole role bundle, adding an explicitly delegable set and a scope subset condition; role names and templates never bypass it |

## Decision traceability

Where an ADR implements a recorded product decision, both are stated in its header. The escalated
items those decisions answer are in `../architecture/13-CONTRADICTIONS-AND-ASSUMPTIONS.md`.

| Escalated item | Product decision | ADR |
|---|---|---|
| C-01 record preservation vs erasure | PD-031 | ADR-0017, amended by ADR-0021 |
| C-02 safeguarding and health access | PD-032, PD-034 | ADR-0018, amended by ADR-0019 and ADR-0020 |
| C-04 owner authorization boundary | PD-033 | ADR-0016, plus `../architecture/05-AUTHORIZATION.md` §8 |
| Retention obligations defeating erasure | PD-035 | ADR-0021 |
| Notification delivery over-claim | PD-036 | ADR-0020 |
| Hosting capability as a launch gate | PD-037 | ADR-0022, gated by `../deployment/PRODUCTION-READINESS.md` |
| Multiple owners, owner transfer, last-owner invariant, delegation ceiling | PD-057 | ADR-0024, amending ADR-0013 |
| Pre-membership first-owner bootstrap surface (ADR-0023 §1 event 2) | Founder decision 2026-09-15 (D2); no PD number assigned | ADR-0025, clarifying ADR-0023 |
| First control-plane principal root of trust (not an escalated item) | Founder decision 2026-09-18 (D3); no PD number assigned | ADR-0026, reaffirming ADR-0016 |

Two conditions attached to those approvals remain open: C-01.1, a written retention schedule from
legal/DPO authority, which holds audit pruning disabled until it exists; and C-02.1,
safeguarding-lead confirmation of the designated role definitions. C-02.1 lost one of its four
questions to ADR-0019, which settled whether health access may be lower-friction than safeguarding.

## Format

Each ADR contains: Status, Context, Decision, Consequences (including the negative ones),
Alternatives considered and why they were rejected, and Traces to the spec.

Superseding an ADR requires a new ADR that references it. ADRs are not edited to reflect a
change of mind; the history is the point. An amendment adds a marked note to the amended document
pointing at the amending ADR, and leaves the original reasoning legible. Where an earlier ADR claimed a
property the design could not deliver, the claim stays visible next to the correction, because a
document that quietly rewrites its own errors teaches nothing about how they happened.
