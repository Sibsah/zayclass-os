# ADR-0018 — Restricted-category records with break-glass access

Status: Accepted, amended by ADR-0019 and ADR-0020
Date: 2026-09-02
Decides: C-02 (`../architecture/13-CONTRADICTIONS-AND-ASSUMPTIONS.md`)
Implements: PD-032
Traces to: MASTER_PRODUCT_SPEC.md — SAFEGUARDING, HEALTH, IDENTITY AND ROLES, AUDIT LOGGING, CRITICAL SECURITY PRINCIPLE

## Amendments

Two later decisions change this ADR and are authoritative where they differ:

- **ADR-0019** splits the single break-glass mechanism into three named access classes: safeguarding
  exceptional access, emergency clinical access, and ordinary authorized clinical access. §4 and §5
  below describe what is now Class A. A designated health lead's routine work is Class C and raises no
  alert, because treating routine clinical work as break-glass produces the alert fatigue this ADR's own
  consequences section predicted.
- **ADR-0020** replaces the alerting guarantee in §5. The guarantee is now a security notification
  written in the same database transaction as the grant, with delivery states that distinguish provider
  acceptance from confirmed delivery. The `alerted_at` column this ADR relied on is removed.

## Context

"Highly restricted incident module. Do not store safeguarding information in ordinary notes/chat."
(SAFEGUARDING)

The threat model ranks child safeguarding and health records as the highest-value asset in the system,
above exam content and above money, because the consequence of disclosure is physical risk to a child
(`../security/THREAT-MODEL.md` §1).

C-02 asked who may read these records. The answer received is: an isolated restricted role, no access
for general staff by default, and break-glass entry for anything outside that role, with alerting and
audit.

Three properties make this domain different from every other in the platform:

- A safeguarding concern may name a member of staff. So the usual assumption that senior staff should
  see more does not hold: seniority can be the risk. A principal reading a concern about themselves is
  a realistic failure, not a hypothetical.
- Health information can be urgently needed by someone who does not normally hold access. A child
  collapses and the nearest adult needs to know about the allergy. Pure lockdown is unsafe.
- These two pull in opposite directions, which is exactly why break-glass exists rather than either
  broad access or none.

## Decision

Safeguarding and health form a restricted category with its own permissions, its own audit stream, and
a break-glass path that is available but expensive.

1. **Separate modules, separate namespaces.** `safeguarding.*` and `health.*` are distinct domains with
   their own permissions (`../security/PERMISSION-MATRIX.md` §13). No general staff, executive or
   analytics permission grants access to their content.

2. **No access by default, for anyone.** Every shipped role template — including owner, director and
   principal — has zero standing access to restricted content (PD-033). Access is held only by an
   explicitly designated role that a school creates deliberately.

3. **Designated holders only.** Standing access is held by named designated roles: a designated
   safeguarding lead for `safeguarding.*` and a health lead for `health.*`. These are separate roles;
   holding one does not confer the other. The exact role definitions require safeguarding-lead
   confirmation, tracked as condition C-02.1.

4. **Break-glass access for everything else.** A principal who genuinely needs to see a concern, or a
   teacher facing a medical emergency, uses break-glass: a typed reason, step-up authentication, a
   short automatic expiry, single-subject scope, and immediate alerting. It grants read for a bounded
   window and then closes itself.

5. **Break-glass alerts, it does not merely log.** On use, the designated lead and the school's audit
   administrators are notified immediately, and the access appears on the integrity dashboard. Logging
   alone is insufficient: a log nobody reads does not deter, and the deterrent is the control. This
   is the difference between break-glass and a second permission.

6. **Restricted content is excluded from every general surface.** Search, lists, exports, analytics,
   dashboards, report cards, notification payloads and support grants (ADR-0016) all exclude it. A
   platform support grant never reaches restricted content, regardless of platform authority.

7. **Subject-of-concern protection.** Where a concern names a member of staff, that person cannot read
   it, cannot see that it exists, and cannot use break-glass against it, even if they otherwise hold a
   designated role. This is enforced as a policy rule, not left to procedure.

8. **Own-record and guardian access are separate decisions.** A guardian may be granted access to their
   own child's health record by school policy. Guardian access to safeguarding content is not granted
   by any default, since the concern may involve the guardian.

9. **Reads are audited, not just writes.** Every read of restricted content produces an audit event
   with actor, subject, purpose and whether it was standing or break-glass access
   (`../architecture/10-AUDIT.md` §6). "Who has been reading this child's file" must be answerable.

10. **Data cannot leak into unrestricted stores.** The general models offer no free-text field where
    safeguarding content would otherwise be dumped, which is the direct instruction in the spec. Staff
    messaging and student notes are explicitly not valid locations, and the UI must route such input
    into the restricted module rather than accepting it.

11. **Restriction interacts with ADR-0017 through retention.** Safeguarding interest is a valid basis
    for overriding an erasure request, and such records are retained in restricted form rather than
    tombstoned.

    *Amended by ADR-0021.* The override is no longer a field on the restriction. Raising a safeguarding
    concern creates a `RETENTION_HOLD` with basis `safeguarding_concern` automatically, so the retention
    exists before any erasure attempt instead of depending on someone setting it during one. The hold's
    existence is subject to the non-disclosure rules in §6, so an unprivileged actor is refused without
    being told a concern exists (ADR-0021 §7, §8).

## Consequences

Positive:

- The highest-ranked asset gets the strongest control, which is the correct allocation of effort.
- A concern naming a staff member is protected from that staff member, including from a principal or
  owner. This is the case that ordinary role hierarchies get wrong.
- Emergency access exists, so the control does not create a safety hazard of its own.
- Break-glass is visible in real time, so misuse is detected rather than merely recorded.
- Platform staff cannot reach this content at all, which limits insider risk to the school's own
  designated holders.
- Restricted content cannot be recovered from an export or a dashboard, so a broad export is not a
  bypass.

Negative, and accepted:

- Break-glass will be used routinely if the designated roles are configured too narrowly. That is a
  configuration failure that looks like a security event, and it will generate alert fatigue. Requires
  monitoring break-glass frequency as a signal that role design is wrong, not just as an incident feed.
- An owner told they have full visibility will object to being denied. This is deliberate and is
  recorded as a product decision (PD-033) precisely so it is not renegotiated in a support ticket.
- Alerting a designated lead about every break-glass creates real notification load in a school with
  frequent medical events. The health side may need a lower-friction path than the safeguarding side;
  that asymmetry is part of C-02.1.
- Emergency access has an inherent race: the reason field is friction at the moment friction is least
  welcome. Mitigated by making break-glass fast to invoke and reviewed afterwards, rather than
  approved beforehand. Requiring prior approval would make it useless in an emergency.
- Two more modules with their own permission surfaces, audit stream and tests, for functionality
  scheduled after V1. The permissions are reserved now so nothing else absorbs the capability.
- Excluding restricted content from analytics means some legitimate aggregate reporting is
  unavailable. Accepted: aggregate safeguarding statistics can re-identify in a small school.

## Alternatives considered

| Alternative | Rejected because |
|---|---|
| Senior staff see everything | Fails the case where the concern names senior staff, which is a case that actually occurs |
| Designated role only, no break-glass | Unsafe. A medical emergency with the nurse absent leaves nobody able to act |
| Break-glass with prior approval | Unusable in an emergency; the approver is the person who is unavailable |
| Log break-glass without alerting | Detection deferred to whenever someone reads a log. Removes the deterrent, which is most of the control |
| Store restricted data in the general student record with field-level permissions | The spec forbids ordinary notes as a location, and field-level controls leak through exports, search and serializers |
| Separate database or separate deployment for restricted data | Stronger isolation, materially more operational complexity, and it breaks the ability to reference a student consistently. Reconsider only if a regulator requires it |
| Encrypt restricted records under a lead-held key | Loses break-glass entirely, and key loss destroys the record |

## Verification

- No shipped role template grants standing access to `safeguarding.*` or `health.*` content.
- Owner, director and principal templates are refused restricted content without break-glass.
- Break-glass without a reason, without step-up, or after expiry is refused.
- Break-glass triggers immediate notification to the designated lead and audit administrators.
- Break-glass scope is a single subject; it does not open the category.
- A staff member named in a concern cannot read it, cannot see it exists, and cannot break-glass to it.
- Restricted content is absent from search, list, export, analytics and notification payloads.
- A platform support grant cannot reach restricted content.
- Every read produces an audit event distinguishing standing from break-glass access.
- Guardian access to a child's health record is grantable; guardian access to safeguarding is not
  granted by default.
- A safeguarding retention override prevents tombstoning under ADR-0017.
