# ADR-0019 — Three classes of access to restricted records

Status: Accepted
Date: 2026-09-03
Amends: ADR-0018
Implements: PD-034
Traces to: MASTER_PRODUCT_SPEC.md — HEALTH, SAFEGUARDING, IDENTITY AND ROLES, AUDIT LOGGING, NOTIFICATION CENTER, CRITICAL SECURITY PRINCIPLE

## Context

ADR-0018 established that safeguarding and health form a restricted category with no standing access
in any shipped role template, and that access outside a designated role requires break-glass.

It then used one mechanism for two situations that are not alike, and ADR-0018 §5 and its own
consequences section admitted the strain: "Alerting a designated lead about every break-glass creates
real notification load in a school with frequent medical events. The health side may need a
lower-friction path than the safeguarding side."

The strain has a specific shape:

- A safeguarding concern may name a member of staff. Anyone reaching for that record outside the
  designated role is a potential threat to a child, including a principal. High friction is the point.
- A nurse administering an inhaler to an asthmatic child is doing their job. That is not exceptional
  access, and treating it as break-glass generates alerts nobody can act on.
- A teacher on a field trip with a collapsed child and no nurse present is exceptional access, but the
  friction budget is seconds, not minutes.

Collapsing all three into "break-glass" produces the worst outcome available: the alert stream fills
with routine clinical work, the designated lead stops reading it, and the safeguarding alert that
actually matters arrives in a channel that has been trained into irrelevance. Alert fatigue is not a
usability complaint; it is the failure mode that defeats the control.

## Decision

Access to restricted records is one of three named classes. Each class has its own friction, its own
notification policy and its own audit signature. The class is recorded on every access event, so
"how often does this school use exceptional access" is answerable per class rather than as one number
that means nothing.

1. **Class C — ordinary authorized clinical access.** The designated health lead reading and writing
   health records within their remit. This is standing permissioned access under `health.*`
   (`../security/PERMISSION-MATRIX.md` §13). It is not break-glass, it raises no alert, and it produces
   no security event. It is audited at read level like all restricted access
   (ADR-0018 §9), and its volume is visible to the school on review surfaces rather than pushed as
   notifications. Class C exists so that normal clinical work is normal.

2. **Class B — emergency clinical access.** A staff member without standing health access needs a
   child's health information now. Requirements, all mandatory and none negotiable per school:

   | Requirement | Detail |
   |---|---|
   | Explicit reason | Free-text, typed at the moment of access, not selected from a convenient list |
   | Narrow scope | One student, health category only. It does not open safeguarding and does not open the category |
   | Short expiry | Minutes, self-closing. Configurable within a platform-enforced maximum |
   | Step-up authentication | Required, and deliberately the cheapest factor the account holds, because seconds matter |
   | Clear indication | An unmistakable persistent in-product banner stating that emergency access is in force, on whose authority, over which subject, and when it expires |
   | Complete audit | The grant, every read under it, and its closure, with actor, subject, reason and basis |
   | Security event | A security-classified event is emitted, not merely an audit row |
   | Configured notification | The designated health lead and the recipients the school configured are notified. Notification policy is a school configuration within platform-enforced minimums |

   Class B is deliberately faster to invoke than Class A. It is not quieter after the fact.

3. **Class A — safeguarding exceptional access.** Unchanged from ADR-0018 §4 and made stricter in one
   respect: notification is immediate, high priority, and routed to the designated safeguarding lead
   plus the school's audit administrators, and it is not suppressible by any recipient preference or
   quiet-hours policy (`../architecture/08-NOTIFICATIONS.md` §5). Requirements are those of Class B
   plus:

   - Step-up authentication at the strongest factor the account holds.
   - A reason that is recorded as a safeguarding-relevant disclosure, not merely an access note.
   - Mandatory post-hoc review: the grant is created in a state requiring the designated lead to review
     and record an outcome. An unreviewed Class A grant remains visible as outstanding.
   - Subject-of-concern exclusion applies absolutely and is evaluated before the reason is even
     accepted (ADR-0018 §7). A staff member named in a concern cannot invoke Class A against it.

4. **The class is not chooseable by the actor.** The class is derived from the actor's standing
   permissions and the category being accessed. A user does not select "emergency clinical" to avoid
   safeguarding friction, and a designated health lead does not accidentally invoke Class B for work
   Class C already covers.

5. **Emergency clinical access is not a route into safeguarding.** No Class B grant, and no combination
   of Class B grants, yields any safeguarding content or reveals that a safeguarding record exists.
   The categories remain separately permissioned as ADR-0018 §1 requires.

6. **Every class is auditable at read level, and every exceptional grant is transactional.** The grant,
   its security event and its required notification are written in one database transaction with the
   access itself (ADR-0020). There is no code path that opens exceptional access and then tries to
   record it.

7. **Frequency is a monitored signal per class.** Rising Class B volume means designated health roles
   are configured too narrowly, or a school has one nurse and three sites. Rising Class A volume means
   something else entirely. Reporting them as one number would hide both (AS-14).

## Consequences

Positive:

- Routine clinical work stops generating security alerts, so the safeguarding alert stream stays
  meaningful. This is the whole reason for the split.
- Emergency clinical access is fast enough to use in an actual emergency, which is a safety property,
  not a convenience.
- The three classes make review tractable: a school reviewing exceptional access sees clinical urgency
  separately from safeguarding intrusion.
- Metrics per class expose configuration problems that a single break-glass counter would average away.

Negative, and accepted:

- Three access paths instead of one is more surface to implement, permission, audit and test. Accepted
  because the alternative is a control that gets ignored.
- Class B's lower friction is a real widening compared with ADR-0018 as written. A curious staff member
  reaches health data faster than before. Mitigated by narrow scope, short expiry, unmistakable
  indication, security event, notification and read-level audit — detection rather than prevention, and
  stated plainly rather than hidden in a design note.
- Deriving the class rather than letting the actor choose means the rules must be right. A
  misconfiguration that leaves a designated health lead outside their own remit turns Class C work into
  Class B alerts, which is the alert-fatigue failure re-entering by the back door. Monitored per §7.
- Class A's mandatory post-hoc review creates work for a designated lead who may be the person who
  invoked it. Self-review is permitted only where no other designated holder exists, and it is recorded
  as self-reviewed.
- Schools will ask for Class B to be quieter. The notification recipients are configurable; the security
  event, audit and indication are not.

## Alternatives considered

| Alternative | Rejected because |
|---|---|
| One break-glass mechanism for both categories (ADR-0018 as written) | Alert fatigue defeats the safeguarding alert, which is the control that protects a child from a named adult |
| Give the health lead standing access and leave everything else break-glass, with no Class B | The field-trip case has no path. Pure lockdown is unsafe, which ADR-0018 already accepted |
| Let the actor declare urgency and choose the class | Turns the friction into a menu. The path of least resistance would be selected every time |
| Suppress notification for Class B and rely on periodic review | Detection deferred to whenever someone reads a report. Removes the deterrent from the class that will be used most |
| Per-school configuration of which requirements apply | Schools would disable the reason field first. The minimums are platform-enforced; only recipients are configurable |
| Treat all health access as ordinary and drop Class B entirely | Makes standing health access broad enough to cover emergencies, which re-creates the access problem PD-032 exists to solve |

## Verification

- A designated health lead's routine read is recorded as Class C, emits no alert and no security event,
  and still produces a read-level audit event.
- A staff member without standing health access can obtain Class B access with reason, step-up and
  single-subject scope, and cannot obtain it without any one of them.
- A Class B grant expires automatically within the platform-enforced maximum and cannot be extended by
  reissue beyond a bounded count without escalation.
- A Class B grant yields no safeguarding content and does not reveal the existence of a safeguarding
  record.
- A Class B grant emits a security event and a notification whose in-product component is written in the
  same transaction as the grant (ADR-0020).
- The in-product indication is present for the whole life of a Class B or Class A grant.
- A Class A grant requires the strongest available step-up, notifies the designated safeguarding lead
  and audit administrators, and cannot be suppressed by recipient preference or quiet hours.
- A Class A grant remains flagged outstanding until a designated lead records a review outcome.
- A staff member named in a concern is refused Class A against it before the reason field is accepted.
- The access class on every event is derived, and no request parameter can change it.
- Class A and Class B volumes are reported separately.
