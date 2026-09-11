# ZayClass OS Product Decisions

PD-001
Product name: ZayClass OS
Short name: ZayClass

PD-002
ZayClass is a School Operating System, not merely a school/result portal.

PD-003
School-specific structures are configuration wherever reasonably possible.

PD-004
Classes are not hard-coded.

PD-005
Subjects are school-configurable and assignable to multiple classes.

PD-006
Assessment systems and grading structures are configurable.

PD-007
Numeric and key/rubric-based assessment are supported.

PD-008
Student position is calculated by the authoritative result engine and cannot normally be manually edited.

PD-009
Published result amendments preserve history.

PD-010
Broadsheet and report cards share one calculation engine.

PD-011
School owners receive executive school visibility subject to system/security rules.

PD-012
Expenses are categorized by expenditure purpose and are not artificially allocated to classes.

PD-013
Consultant permissions are determined by each school.

PD-014
A tagged staff member receives access only to the explicitly shared message/thread context rather than the entire private conversation.

PD-015
Parents communicate with school-authorized staff connected to their children plus admin/bursar and other configured channels.

PD-016
ZayClass will use external meeting providers initially rather than building proprietary video infrastructure.

PD-017
ZayClass School Calendar remains the internal source of truth while external calendars are integrations.

PD-018
Question documents can be imported from Word/PDF but require human review before Question Vault approval.

PD-019
DOCX is the recommended rich examination import format.

PD-020
Future/unavailable CBT questions must never be pre-sent to the client and merely hidden.

PD-021
ZayClass SaaS billing is independent from schools' collection of parent/student fees.

PD-022
Platform/programmer access does not imply unrestricted access to school private information.

PD-023
Shared native application branding and school-specific installed icons are different technical concepts.

PD-024
The product begins as a modular Django monolith rather than premature microservices.

PD-025
The architecture is designed for future Organization → School → Campus operation.

PD-026
Future modules and providers should not require school-specific backend code forks.

PD-027
OWASP ASVS Level 2 is the baseline application security verification target, with stronger controls around high-value operations.

PD-028
Production launch requires independent security testing appropriate to the system risk.

PD-029
AI-generated code is not considered trustworthy merely because it compiles or passes superficial tests.

PD-030
The repository—not an AI conversation—is the permanent source of project knowledge.

PD-031
Personal data is never hard-deleted where a statutory or safeguarding obligation applies. Erasure requests are satisfied by restriction and tombstoning, which removes the record from operational use while preserving what must be retained. Audit trails are not pruned until a retention schedule is signed off in writing by legal/DPO authority.
Resolves C-01. Implemented by ADR-0017. Conditional on C-01.1.

PD-032
Safeguarding and health records are an isolated restricted category. General staff have no access by default. Standing access is held only by an explicitly designated role, and any access outside that role requires break-glass entry that is reason-bound, time-limited, alerted and audited.
Resolves C-02. Implemented by ADR-0018. Conditional on C-02.1.

PD-033
The school owner receives broad read visibility within their own school and does not receive the ability to alter results, read staff-to-staff private message content, read restricted safeguarding or health records, or weaken audit logging. Platform and tenant authority remain separate planes per ADR-0016. No owner receives cross-tenant access in V1, including owners of multi-school organizations.
Resolves C-04.

PD-034
Exceptional access to restricted records is not one mechanism. Three distinct access classes exist and must not be collapsed into each other:

- Class A — Safeguarding exceptional access. Very high friction. Immediate high-priority security and leadership notification.
- Class B — Emergency clinical/health exceptional access. Lower friction than Class A, because a child in medical distress cannot wait. Still requires an explicit reason, narrow single-subject scope, short expiry, unmistakable in-product indication that exceptional access is in force, complete audit including reads, a security event, and notification to the recipients the school has configured.
- Class C — Ordinary authorized clinical access. The designated health lead doing their normal job. This is standing permissioned access, not break-glass. It is audited at read level and it does not raise alerts.

Treating routine nurse work as break-glass produces alert fatigue and trains people to ignore the alerts that matter. Amends PD-032. Implemented by ADR-0019.

PD-035
Erasure, restriction and tombstoning may never be used to destroy information the school or the platform is obliged to keep. A Retention Hold is a first-class, reason-bound record that blocks tombstoning and blocks any future destruction path for its subject and scope while it is active. Recognized bases include active safeguarding concern, financial or legal dispute, regulatory retention, audit requirement, litigation or investigation hold, and any other lawful retention obligation.
V1 implements the hold record, its enforcement and its audit trail. V1 does not implement legal case management. Amends PD-031. Implemented by ADR-0021.

PD-036
The platform never claims a notification was delivered unless the channel provided evidence of delivery. Security-significant events and their required notifications are written in the same database transaction as the event they describe, so an in-product security notification cannot be lost because an external provider was unavailable. External dispatch is asynchronous, retried, and reported with the state the provider actually returned.
Corrects an over-claim in the ERD design notes and in the reading of ADR-0018 §5. Implemented by ADR-0020.

PD-037
ZayClass OS does not launch onto infrastructure that cannot provide the security properties the architecture depends on. Production readiness is a gate that fails closed on absent capability, not a checklist that can be waived for price. Development and test environments may use substitutes; production may not.
Storage is classified, and protection is applied by class rather than uniformly, so that expensive immutability is bought where it is needed and not everywhere. Implemented by ADR-0022 and gated by `deployment/PRODUCTION-READINESS.md`.

PD-038
Authentication security events must integrate with the centralized append-only audit mechanism when core audit is activated. Prompt 6 does not activate audit solely for UI/auth completion.

`platform_core.audit` is not installed during Prompt 6, and the applicability baseline is not weakened to make the traceability gate green. Authentication audit-event obligations (login success, safe login failure, logout, session revocation, MFA enrollment confirmation, recovery-code generation and regeneration, factor disable, step-up success and failure, and credential change where implemented) remain SPECIFIED and REQUIRED for the core-audit activation phase. Authentication auditing must not be described as implemented before that phase.

Roadmap dependency: CORE AUDIT must be implemented before production/pilot use of security-sensitive business operations, even if the historical prompt pack numbers full audit later.

Admin-assisted MFA recovery remains deferred to its approved later trigger. 6C-S remains accepted. Decided 2026-09-11, resolving the 6C-A activation conflict.
