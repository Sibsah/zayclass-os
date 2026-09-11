# ADR-0020 — Security notifications are transactional; delivery is never assumed

Status: Accepted
Date: 2026-09-03
Amends: ADR-0018 §5, and the `RESTRICTED_ACCESS_GRANT` design note in `../database/ERD.md` §14
Implements: PD-036
Traces to: MASTER_PRODUCT_SPEC.md — NOTIFICATION CENTER, AUDIT LOGGING, EVENT SYSTEM, ACID, SAFEGUARDING, HEALTH, PLATFORM MONITORING

## Context

`../database/ERD.md` §14 claimed a stronger property than the schema can provide:

> **`alerted_at` is not nullable.** A break-glass grant that has not alerted is not a valid grant.
> Making the column mandatory means an unalerted grant cannot be written at all, which is stronger
> than a background job that is supposed to send the alert.

That reasoning does not hold, and it matters because ADR-0018 §5 rests on it: "Break-glass alerts, it
does not merely log... Logging alone is insufficient: a log nobody reads does not deter, and the
deterrent is the control."

A non-null timestamp column proves that a value was written. It does not prove that anything left the
building. Three concrete ways the claim fails:

- The writer can set `alerted_at = now()` before or instead of attempting any dispatch. A NOT NULL
  constraint is satisfied by intent, not by delivery.
- If the code does attempt a synchronous send inside the transaction, then an SMS or email provider
  outage becomes a failure to grant access. In the Class B clinical case that means a child in distress
  and a system refusing to open the record because a third-party API is down. Coupling emergency access
  availability to provider availability is worse than the problem it was trying to solve.
- If the send is attempted and the provider accepts the request, acceptance is still not delivery. SMS
  is carrier-dependent, email is filtered, push is dropped when a token is stale. The platform already
  concedes this elsewhere: "Track: Sent, Delivered where measurable" (NOTIFICATION CENTER), and
  `../architecture/08-NOTIFICATIONS.md` §7 records "what the provider actually said and never fabricates
  certainty."

So the guarantee has to be built where guarantees can be built: in the database transaction. The
platform already owns the correct mechanism (ADR-0006).

## Decision

A security-significant event and its mandatory notification obligations are written atomically with the
change they describe. External dispatch is asynchronous, retried, and reported with the state the
provider actually returned.

1. **One transaction, three writes.** Any security-significant operation writes, atomically:
   the domain change (for example the `RESTRICTED_ACCESS_GRANT`), its audit event, and a
   `SECURITY_NOTIFICATION` row per required recipient plus the outbox event that will drive external
   dispatch. If any of those cannot be written, the operation does not happen.

2. **The in-product notification is the guarantee.** It exists in the database the moment the grant
   exists. It cannot be lost to a provider outage because no provider is involved in creating it. This
   is the same principle the notification architecture already applies: the inbox is the source of
   truth and every external channel is a best-effort projection of it
   (`../architecture/08-NOTIFICATIONS.md` §1).

3. **`alerted_at` is replaced by a derived state.** The column is removed from
   `RESTRICTED_ACCESS_GRANT`. Alert state is a property of the `SECURITY_NOTIFICATION` rows that
   reference the grant, because that is where truthful state can live. The invariant becomes: a grant
   with no security notification rows is a schema violation, enforced by a deferred constraint or a
   trigger within the same transaction rather than by a nullable-column convention.

4. **Delivery states are explicit and honest.** Per recipient, per channel:

   | State | Meaning |
   |---|---|
   | `PENDING` | Written and committed. Not yet handed to any provider |
   | `ATTEMPTED` | Dispatch attempted, outcome not yet known or retryable failure recorded |
   | `ACCEPTED_BY_PROVIDER` | Provider accepted the request. This is not delivery |
   | `DELIVERED` | Provider affirmatively confirmed delivery. Only set where the channel can confirm |
   | `FAILED` | Terminal failure with reason |

   `DELIVERED` is never inferred. A channel that cannot confirm delivery terminates at
   `ACCEPTED_BY_PROVIDER`, and every operator surface displays that distinction rather than flattening
   it into a green tick. Claiming delivery the provider did not confirm is how an organization believes
   an alert was seen when nobody saw it.

5. **Security notifications are not suppressible.** They ignore recipient preferences, quiet hours,
   digesting and coalescing (`../architecture/08-NOTIFICATIONS.md` §5). A recipient may not opt out of
   being told that someone broke glass into a child's record. They are also excluded from cost caps:
   an SMS cap may suppress a fee reminder and may not suppress a Class A safeguarding alert.

6. **Undelivered security notifications escalate rather than expire.** If every external channel for
   every required recipient reaches `FAILED`, the event escalates: it is raised on the school's integrity
   dashboard, surfaced to platform monitoring as a delivery-failure signal
   (PLATFORM MONITORING: "Failed emails, Failed SMS, Failed push"), and remains outstanding. A security
   alert that quietly gave up is indistinguishable from an alert that was never required.

7. **Acknowledgement is tracked separately from delivery.** For Class A safeguarding access
   (ADR-0019 §3), the designated lead's review outcome is the closing state, not the delivery receipt.
   Delivery is the platform's obligation; reading and acting is the school's, and the platform records
   both so it can tell them apart.

8. **This applies to every security-significant event, not only break-glass.** The same pattern governs
   exceptional access under all three classes (ADR-0019), MFA disablement, permission escalation,
   support-grant creation (ADR-0016), audit-configuration change, tombstone approval (ADR-0017), and
   retention-hold release (ADR-0021). Any operation whose whole deterrent value is that somebody finds
   out about it is in scope.

9. **The dispatcher is the existing outbox.** No new delivery machinery. Security notifications ride
   the transactional outbox (ADR-0006) on a dedicated high-priority queue so that a backlog of report
   exports cannot delay a safeguarding alert (`../architecture/07-BACKGROUND-JOBS.md` §2). Backlog age
   on that queue is itself an alerting condition.

## Consequences

Positive:

- The claimed guarantee becomes a real one: the in-product security notification exists or the
  operation did not commit.
- Emergency access no longer depends on an SMS provider being reachable, which removes a safety hazard
  that the previous design would have introduced in exactly the wrong moment.
- Operators can distinguish "nobody was told" from "we cannot prove they were told", which are
  different incidents requiring different responses.
- Reuses a mechanism the architecture already has, so there is no second reliability model to reason
  about.

Negative, and accepted:

- Removing `alerted_at` invalidates a design note and a constraint row that already shipped in the ERD.
  Both are corrected here rather than left as a comfortable but false claim.
- The write path for a break-glass grant grows from one row to several in one transaction, which
  lengthens the transaction slightly at the most latency-sensitive moment in the product. Acceptable:
  these are small inserts on indexed tables, and the alternative is a synchronous provider call, which
  is orders of magnitude worse.
- "Accepted by provider, not confirmed delivered" is a less satisfying status than a green tick, and
  schools will ask why the platform cannot confirm an SMS arrived. The honest answer is that the carrier
  does not tell us, and displaying a certainty we do not have would be a lie with safeguarding
  consequences.
- Non-suppressible security notifications will occasionally wake somebody at night for a Class B
  clinical access that was entirely appropriate. Accepted, and mitigated by the class split in
  ADR-0019, which keeps routine clinical work (Class C) out of this stream entirely.
- Escalation of total delivery failure adds an outstanding-item queue somebody must work. That is the
  intended cost; the alternative is silence.

## Alternatives considered

| Alternative | Rejected because |
|---|---|
| Keep `alerted_at` NOT NULL as the guarantee | Proves a value was written, not that anyone was told. This is the defect being corrected |
| Synchronous provider send inside the transaction | Couples emergency access to third-party availability, and holds a database transaction open across a network call |
| Fire-and-forget alert after commit | Exactly the "background job that is supposed to send the alert" the original note tried to avoid, with no record if it never runs |
| Separate dedicated alerting service | New reliability model, new failure modes, and no better guarantee than an atomic write in the database that already holds the grant |
| Record only `SENT` and treat it as delivery | Fabricates certainty the channel cannot provide, which the notification architecture already refuses |
| Allow recipients to configure security-alert channels off | The recipient with the most reason to silence a break-glass alert is the person misusing break-glass |

## Verification

- A rolled-back exceptional-access transaction leaves no grant, no audit event and no security
  notification. All four vanish together.
- A committed grant always has at least one `SECURITY_NOTIFICATION` row per required recipient, asserted
  by a database-level check rather than by application convention.
- With every external provider unavailable, exceptional access still succeeds and the in-product
  security notification is present, `PENDING`.
- No code path sets `DELIVERED` without a provider confirmation payload recorded alongside it.
- A channel that cannot confirm delivery terminates at `ACCEPTED_BY_PROVIDER`, and no operator surface
  renders that state as delivered.
- Recipient preferences, quiet hours, digesting, coalescing and SMS cost caps do not suppress a security
  notification.
- Total delivery failure across all channels and recipients raises an escalation that stays outstanding
  until worked.
- Security notifications dispatch on their own queue and are not delayed by a saturated reports queue.
- `alerted_at` does not exist on `RESTRICTED_ACCESS_GRANT` in the migrations, and no code references it.
- The audit event, the grant and the notification share one `correlation_id`, so an investigator can
  reconstruct the set.
