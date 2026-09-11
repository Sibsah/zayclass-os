# Backup and Disaster Recovery — ZayClass OS

Status: Proposed
Traces to: MASTER_PRODUCT_SPEC.md — BACKUPS (Part 2), BACKUPS (Part 3), SECURITY STANDARD, HOSTING

## 1. Requirement

Part 2, BACKUPS: "Automated encrypted backups, Off-site backups, Separate credentials, Appropriate
retention, Immutable/locked backup option, Restore testing, Disaster recovery documentation."

Part 3, BACKUPS: "A successful backup job is not sufficient evidence of recoverability. Require
periodic restoration testing. Production compromise should not automatically permit deletion of
all backups."

Those two sentences in Part 3 are the design drivers. Most backup systems fail one of them: they
report green without ever proving a restore, or they hold their own deletion credentials in the
environment that gets compromised.

## 2. What must be recoverable

| Asset | Store | Notes |
|---|---|---|
| Relational data | PostgreSQL | Everything transactional, including audit |
| Audit log and hash chain | PostgreSQL | Must remain verifiable after restore |
| Files: documents, question assets, submissions, exports | Object storage | Large; versioned |
| Configuration and secrets | Secret store | Backed up separately, more tightly controlled |
| Infrastructure definitions | Version control | Rebuild capability |
| Queue state | Redis | Deliberately not backed up; see §9 |
| Cache | Redis | Not backed up; rebuildable |

Consistency between the database and object storage matters. A restored database referencing a
file that no longer exists is a broken record. Object storage uses versioning with a retention
window that comfortably exceeds the database retention window, so a database restored to time T
can still resolve the file versions it referenced at T.

## 3. Backup design

```mermaid
graph LR
    PG[("PostgreSQL primary")] --> BASE["Periodic base backup<br/>encrypted"]
    PG --> WAL["Continuous WAL archiving<br/>encrypted"]
    BASE --> PRIMARY["Primary backup store<br/>separate credentials"]
    WAL --> PRIMARY
    PRIMARY --> OFFSITE["Off-site copy<br/>different region, different account"]
    OFFSITE --> LOCKED["Immutable / object-locked tier<br/>write-once, retention enforced"]
    OBJ[("Object storage")] --> VER["Versioning + lifecycle"]
    VER --> OFFSITE2["Off-site replica"]
    SEC[("Secret store")] --> SECBK["Separate encrypted backup<br/>restricted custody"]
```

| Property | Design |
|---|---|
| Encryption | Encrypted at rest and in transit; keys managed in the secret store, not alongside the backups |
| Automation | Scheduled, no manual step, failure alerts page |
| Point-in-time recovery | Continuous WAL archiving plus periodic base backups |
| Off-site | Different region and different account or provider, so a single-account compromise or regional failure does not take both |
| Credential separation | The production application role cannot delete backups. Backup write credentials are append-only. Deletion requires separate custody |
| Immutability | Object-lock or equivalent write-once retention on the locked tier, so even the backup administrator cannot shorten retention within the lock window |
| Integrity | Checksums recorded and verified; a corrupt backup is a failed backup |
| Inventory | Every backup catalogued with time, size, checksum and verification status |

This is what "Production compromise should not automatically permit deletion of all backups"
requires in practice: the credentials that could destroy the backups are not present in the
environment an attacker would compromise first. Abuse case A-24 in
`../security/THREAT-MODEL.md` is exactly this scenario.

## 4. Retention

| Tier | Frequency | Retention | Purpose |
|---|---|---|---|
| Continuous WAL | Continuous | Rolling window supporting PITR | Fine-grained recovery |
| Daily base | Daily | Several weeks | Recent recovery |
| Weekly | Weekly | Several months | Medium-term |
| Monthly locked | Monthly | Long, immutable | Ransomware and long-tail recovery |
| Object storage versions | Continuous | Window exceeding database retention | File-level recovery and consistency |
| Audit archive | Per retention policy | Longest | Compliance and investigation |

Exact durations are a legal and commercial decision, tied to the retention question already
escalated as item C-08 in `../architecture/13-CONTRADICTIONS-AND-ASSUMPTIONS.md`. The tiering
structure does not change with the numbers.

An active retention hold overrides every expiry in this table for the recovery points needed to
reconstruct the held subject (ADR-0021 §3). This is deliberately awkward: it means a hold can extend
backup cost beyond its normal window. The alternative is discovering that the only copy of held data
aged out of a backup bucket on schedule.

## 5. Objectives

| Scenario | RPO target | RTO target | Basis |
|---|---|---|---|
| Single instance failure | 0 | Seconds to minutes | Load balancer removes the instance; stateless tier |
| Availability zone failure | Near 0 | Under an hour | Standby promotion, workers restarted |
| Database corruption or bad migration | Minutes | Hours | PITR to just before the event |
| Accidental destructive operation in one tenant | Minutes | Hours | Targeted restore, §7 |
| Full region loss | Under an hour | Same-day | Off-site restore into a rebuilt environment |
| Ransomware or credential compromise | Depends on detection time | Multi-day worst case | Locked immutable tier, rebuild from clean state |
| Object storage loss | Near 0 | Hours | Versioning plus off-site replica |

These are targets, not guarantees. They must be validated by drills before being quoted to any
customer. A target that has never been measured is a marketing number, and the spec explicitly
rejects availability promises (HOSTING: "Use resilience rather than making 'never down'
promises").

Timing matters in this domain: term-end result publication and CBT exam windows are the worst
possible moments for an outage, and both are predictable. Change freezes around those windows are
part of the operational calendar rather than an afterthought.

## 6. Restore testing

The core discipline: "A successful backup job is not sufficient evidence of recoverability."

| Drill | Frequency | Success criteria |
|---|---|---|
| Automated restore verification | Every backup cycle | Backup restores into an isolated target and passes structural checks |
| Full production-scale restore | Periodic, scheduled | Complete restore within RTO, with recorded timings |
| Point-in-time restore | Periodic | Restore to a chosen timestamp lands exactly where expected |
| Single-tenant restore | Periodic | One school's data restored without affecting others (§7) |
| Object storage restore | Periodic | Files resolve for a database restored to the same point |
| Secret store restore | Periodic | Environment can be rebuilt from backed-up configuration |
| Full DR failover | Periodic | Environment rebuilt off-site from scratch, from infrastructure as code plus backups |
| Audit chain verification post-restore | Every drill | Hash chain verifies over restored data |

Rules that make drills meaningful:

- Restores go to an isolated environment, never over production.
- Restored production data is treated as production data: same access controls, and destroyed
  after the drill.
- Every drill produces a dated record: what was restored, elapsed time, integrity results,
  problems found, and corrective actions.
- A failed drill is an incident with a corrective action, not a note.
- Drill results are what update the numbers in §5. If a drill shows the RTO is not achievable,
  the target changes or the architecture does.

## 7. Single-tenant recovery

A frequently needed and frequently unplanned-for case: one school suffers accidental bulk damage
while thousands of other tenants are healthy. A full-cluster rollback is unacceptable, since it
would discard every other school's work.

Approach:

1. Restore the relevant backup into an isolated staging database.
2. Extract only that tenant's rows, using tenant scoping, in dependency order.
3. Review the extraction with the school before applying anything.
4. Apply as an explicit, audited, reversible correction operation, not a raw data load.
5. Reconcile referenced files from object storage versions at the same point in time.
6. Record the entire operation in the audit log, including who authorized it.

Consequences accepted, stated honestly: this is slower and more manual than a whole-cluster
restore, and it is a direct cost of shared-schema tenancy (ADR-0003). It is also the only
responsible option in a multi-tenant deployment.

Financial and result records are never silently overwritten by a restore. Corrections follow the
domain's own reversal and amendment mechanisms, so history remains intact
(`../architecture/10-AUDIT.md`, RESULT INTEGRITY).

## 8. Tenant-initiated export and lawful deletion

Distinct from disaster recovery, and related enough to belong here:

- A school may request an export of its own data in a portable format. Permissioned, step-up
  protected, rate-limited, audited. Available even while the subscription is suspended
  (`../architecture/11-SUBSCRIPTIONS.md` §7).
- Lawful deletion requests are honoured through a defined purge path, owner-authorized and
  reason-bound. Purge propagates to backups only as retention windows expire, since immutable
  backups cannot be selectively rewritten. That limitation is documented rather than glossed
  over, because a promise of immediate deletion from immutable backups would be false.

## 9. Deliberate non-goals

| Not backed up | Reason |
|---|---|
| Redis cache | Rebuildable from source data |
| Queue state | Tasks are idempotent and re-derivable from the outbox and domain state; restoring stale tasks would cause duplicate side effects |
| Rendered artifacts and thumbnails | Regenerable from source records |
| Application logs beyond their retention | Volume; audit log is the durable record |

Restoring a stale queue would re-send yesterday's notifications. Not backing it up is a safety
decision, not an omission.

## 10. Runbooks required before launch

Each is a written, rehearsed procedure with an owner, prerequisites, verification steps and a
rollback path. Untested runbooks are not runbooks.

| Runbook | Trigger |
|---|---|
| Database point-in-time restore | Corruption or bad data change |
| Standby promotion | Primary failure |
| Full environment rebuild off-site | Region loss |
| Single-tenant data recovery | Tenant-scoped damage |
| Object storage version recovery | File loss or overwrite |
| Ransomware response and clean rebuild | Credential compromise |
| Bad deploy rollback | Failed release |
| Bad migration recovery | Schema or data damage |
| Secret rotation and compromise response | Leaked credential |
| Audit chain mismatch investigation | Verification failure |
| Exam-window incident procedure | Failure during active CBT |
| Backup failure escalation | Missed or corrupt backup |

Documentation for disaster recovery is itself a spec requirement (BACKUPS: "Disaster recovery
documentation"), and the runbooks are that deliverable.

## 11. Verification obligations

| Check | Asserts |
|---|---|
| Backup automation | Backups run on schedule; failure pages someone |
| Encryption | Backups are encrypted; keys are not stored with them |
| Credential separation | Production application credentials cannot delete backups |
| Immutability | Retention on the locked tier cannot be shortened within the lock window |
| Off-site independence | Off-site copy survives loss of the primary account or region |
| Restore success | Automated restore verification passes each cycle |
| RTO measurement | Full restore drill completes within the stated target, with recorded timings |
| PITR accuracy | Restore to a timestamp lands at the expected state |
| Cross-store consistency | Files referenced by a restored database resolve correctly |
| Audit verifiability | Hash chain verifies after restore |
| Single-tenant isolation | Tenant restore does not alter other tenants |
| Export availability | A suspended school can still export its own data |
| Drill records | Every drill has a dated record with outcomes and follow-up |
