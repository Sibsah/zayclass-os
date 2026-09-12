# Production Readiness Gate

Status: Proposed
Traces to: MASTER_PRODUCT_SPEC.md — HOSTING, SECURITY, SECURITY STANDARD, BACKUPS, EXAM/CBT SECURITY, AUDIT LOGGING
Implements: PD-037
Decides the verification of: AS-02, AS-03, AS-04 (`../architecture/13-CONTRADICTIONS-AND-ASSUMPTIONS.md` §5)

## 1. Why this document exists

AS-02, AS-03 and AS-04 assert that the chosen host permits non-bypassing RLS roles, key management, and
object storage with signed URLs, versioning and object lock. Those are not facts. They are requirements
the architecture depends on, and marking them verified because the architecture needs them would be
circular reasoning of the most dangerous kind: the assumption would be recorded as satisfied by the
document that assumes it.

They are therefore restated here as a gate. The gate has one behaviour on ambiguity: it fails.

Nothing in this document is satisfied by a provider's marketing page, a support-ticket answer, or an
architect's belief. Each check is an executed test against the actual target environment, producing a
recorded result with a date, an operator and an artifact.

## 2. Environment classes and what each may substitute

| Environment | Purpose | Substitutions permitted |
|---|---|---|
| Local development | Feature work | Filesystem object store, software key wrapper, single database role, no immutability, no off-site backup |
| CI | Automated verification | Ephemeral PostgreSQL with RLS enabled and a non-bypassing role, in-process object store, software key wrapper |
| Staging | Release verification, drills | Must match production capability set. Smaller capacity, shorter retention, synthetic data only |
| Production | Real school data | None. Every required capability must be present and proven |

Staging matching production *capability* is the point of staging. A staging environment with a superuser
application role proves nothing about the production RLS posture, and a drill in such an environment is
theatre.

The gate is evaluated per environment. A pass is specific to one environment, one provider account and
one point in time, and it expires (§9).

## 3. Gate G-01 — PostgreSQL and tenant isolation at the database layer

Verifies AS-02. Depends on ADR-0003 and `../architecture/03-TENANCY.md`.

| # | Check | Pass condition | Severity |
|---|---|---|---|
| G-01.1 | Row-level security is available and enforceable | `ALTER TABLE ... ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY` both succeed on a tenant table | Disqualifying |
| G-01.2 | The application role does not bypass RLS | Connected as the application role, a query for another tenant's rows returns zero rows with the tenant GUC set, and errors or returns zero with it unset. `pg_roles.rolbypassrls` is false for the application role | Disqualifying |
| G-01.3 | The application role is not a superuser and does not own the tables | `usesuper` false; table ownership held by a separate migration role | Disqualifying |
| G-01.4 | A separate migration role exists with DDL authority the application role lacks | Application role is refused `ALTER TABLE`, `CREATE TABLE` and `DROP TABLE` | Disqualifying |
| G-01.5 | Migration credentials are separately held | Migration role credentials are not present in the application runtime environment or image | Disqualifying |
| G-01.6 | Append-only enforcement is possible | Application role is refused `UPDATE` and `DELETE` on `AUDIT_EVENT`, `RESTRICTED_ACCESS_EVENT` and `DESTRUCTION_REFUSAL` | Disqualifying |
| G-01.7 | Point-in-time recovery is available | Continuous WAL archiving configured; a PITR restore to an arbitrary timestamp completes (§6) | Disqualifying |
| G-01.8 | Replication or standby promotion is available | A standby exists and promotion is exercised in a drill | Degrading |
| G-01.9 | Extensions the architecture uses are permitted | Required extensions install; no proprietary extension is required for correctness | Disqualifying |
| G-01.10 | Connection encryption is enforced | Non-TLS connections are refused | Disqualifying |
| G-01.11 | Database is not reachable from the internet | External connection attempt fails at the network layer | Disqualifying |
| G-01.12 | Deferred constraints or triggers are available | A constraint asserting that a `SECURITY_NOTIFICATION` exists for its event can be enforced within the writing transaction (ADR-0020 §3) | Disqualifying |
| G-01.13 | Application-role privileges on every migrated table are deterministic and reproducible | A from-scratch provision runs migrations and grants with no manual step; `has_table_privilege` for the application role on every application table equals the intended set (DML on data tables, no DDL), and re-running provisioning is idempotent | Disqualifying |

G-01.13 exists because the two-role design is only real if the application role can reach the tables the
migration role creates, and only safe if its privileges are the intended set rather than whatever a
person remembered to grant. A manual `GRANT` typed into a development database is not production
evidence: it proves an operator once ran a statement, not that a fresh pilot environment will. Closure is
owned by `B-09` (`BLOCKS_PILOT`), with the provisioning mechanism itself executed under `B-10`
(`BLOCKS_PRODUCTION`). Until both, an installation must not be described as reproducing the privilege
model.

G-01.2 is the single most important check in this document. If it fails, ADR-0003's defence-in-depth
claim collapses to application-only scoping, and the spec's requirement that isolation hold at both
layers is unmet. The correct response is to change host, not to relax the requirement.

## 4. Gate G-02 — Key management

Verifies AS-03. Depends on ADR-0014 and ADR-0022 §5.

| # | Check | Pass condition | Severity |
|---|---|---|---|
| G-02.1 | An external key-management capability exists | A master key can be created and referenced without the key material being retrievable by the application | Disqualifying |
| G-02.2 | Envelope encryption works end to end | A per-object data key is generated, wrapped, stored, unwrapped by an authorized call, and the object decrypts | Disqualifying |
| G-02.3 | Decrypt authority is separately grantable | An identity holding read on the object but not decrypt authority cannot obtain plaintext | Disqualifying |
| G-02.4 | Key scopes are separable | `SC-3` and `SC-4` (ADR-0022 §1) use distinct scopes, and an `SC-3` decrypt authorization fails against an `SC-4` object | Disqualifying |
| G-02.5 | Rotation without object rewrite | A master key rotation re-wraps data keys; objects are not rewritten and remain readable | Disqualifying |
| G-02.6 | Key operations are logged | Decrypt calls appear in an access log outside the application's own audit | Degrading |
| G-02.7 | Application secrets are not in source or images | Secret scan of repository and built image finds nothing; runtime secrets come from a secret store | Disqualifying |
| G-02.8 | Secret rotation is possible without redeploy | A credential can be rotated and picked up without rebuilding the artifact | Degrading |

## 5. Gate G-03 — Object storage

Verifies AS-04. Depends on ADR-0014, ADR-0022 and `../architecture/06-STORAGE.md`.

| # | Check | Pass condition | Severity | Classes |
|---|---|---|---|---|
| G-03.1 | Private by default | Anonymous read of an object returns denied, for every class except `SC-1` | Disqualifying | `SC-2`–`SC-6` |
| G-03.2 | Signed URLs with short expiry | A signed read URL works, and is refused after its TTL and when its method is changed | Disqualifying | `SC-2`–`SC-5` |
| G-03.3 | Signature scope | A signed URL for one object grants nothing for another, including by prefix manipulation | Disqualifying | `SC-2`–`SC-5` |
| G-03.4 | Versioning | Overwriting an object preserves the prior version and it is retrievable | Disqualifying | All |
| G-03.5 | Write-once retention | An object written to `SC-5` or `SC-6` cannot be deleted, overwritten, or have its retention shortened by the production credential within the window | Disqualifying | `SC-5`, `SC-6` |
| G-03.6 | Backup credential separation | The production runtime holds no credential capable of deleting a `SC-6` object | Disqualifying | `SC-6` |
| G-03.7 | Off-site copy | A second copy exists in a different failure domain, and a restore from it succeeds | Disqualifying | `SC-6` |
| G-03.8 | Lifecycle rules per prefix | A lifecycle policy applies to one prefix without affecting another | Degrading | All |
| G-03.9 | Storage access logging | Object access is logged outside the application | Degrading | `SC-3`–`SC-6` |
| G-03.10 | `SC-1` content rules enforced | `SC-1` refuses SVG, refuses non-image content, and refuses unauthenticated writes | Disqualifying | `SC-1` |
| G-03.11 | Storage is not publicly listable | Bucket or container listing is denied anonymously for every class | Disqualifying | All |

G-03.5 is the check that most often fails on inexpensive hosting, and it is the one that decides whether
abuse case A-24 — an attacker with production credentials deleting the backups — has a control or a
hope.

## 6. Gate G-04 — Recovery proven, not configured

Depends on `BACKUP-AND-DR.md`.

| # | Check | Pass condition | Severity |
|---|---|---|---|
| G-04.1 | Full restore drill | A complete database restore into a clean environment succeeds, with row counts and checksums matching | Disqualifying |
| G-04.2 | PITR drill | A restore to a timestamp immediately before a deliberate destructive statement recovers the pre-event state | Disqualifying |
| G-04.3 | Audit chain survives restore | Hash-chain verification passes over the restored audit log | Disqualifying |
| G-04.4 | Object restore drill | An object deleted or corrupted is recovered from a version or the off-site replica | Disqualifying |
| G-04.5 | Single-tenant restore | One school's data is restored without disturbing other tenants (`BACKUP-AND-DR.md` §7) | Disqualifying |
| G-04.6 | Restore from the locked tier | A restore sourced from the immutable tier succeeds, using separate custody credentials | Disqualifying |
| G-04.7 | RPO and RTO measured | Measured values recorded against the targets in `BACKUP-AND-DR.md` §5; unmeasured targets are not quotable to any customer | Disqualifying |
| G-04.8 | Secret store recovery | Secrets can be recovered independently of the database backup | Disqualifying |

A configured backup is not a backup. Until G-04.1, G-04.2 and G-04.6 have passed with a date and an
operator recorded, the platform has an untested restore procedure and should say so internally rather
than describe itself as recoverable.

## 7. Gate G-05 — Network, runtime and observability

| # | Check | Pass condition | Severity |
|---|---|---|---|
| G-05.1 | Data stores unreachable externally | PostgreSQL, Redis, broker and object storage refuse connections from outside the private network | Disqualifying |
| G-05.2 | Parsing worker egress blocked | The document-parsing pool cannot reach the network or read application secrets (ADR-0015) | Disqualifying |
| G-05.3 | TLS and headers | HSTS, CSP and secure cookie flags present; unknown host refused rather than defaulted to a tenant | Disqualifying |
| G-05.4 | Worker processes supported | Long-running background workers and a single-leader scheduler can run. Disqualifies basic shared hosting outright | Disqualifying |
| G-05.5 | Horizontal scaling | Stateless application instances can be added and removed without session loss | Degrading |
| G-05.6 | Log redaction | Sensitive fields are absent from logs under test load | Disqualifying |
| G-05.7 | Alert routing exercised | Every paging alert has been fired once and reached a human | Disqualifying |
| G-05.8 | Security-notification queue isolation | Saturating the reports queue does not delay the security-notification queue (ADR-0020 §9) | Disqualifying |
| G-05.9 | Time source | Server time is synchronized and authoritative; exam timing does not trust the client (A-03) | Disqualifying |

## 8. Gate G-06 — Legal and organizational preconditions

These are not infrastructure and they still block production.

| # | Precondition | State |
|---|---|---|
| G-06.1 | Data residency and region decided | Open — C-13 |
| G-06.2 | Written retention schedule from legal or DPO authority | Open — C-01.1, and audit pruning stays disabled until it exists |
| G-06.3 | Designated safeguarding and health role definitions confirmed | Open — C-02.1, gates the restricted modules |
| G-06.4 | Backup retention durations decided | Open — C-08 |
| G-06.5 | Independent security testing completed | Not started — required by PD-028 |
| G-06.6 | Incident response contacts and escalation path named | Not started |
| G-06.7 | Data-processing position for any third-party OCR or AI service | Not started. Until settled, no confidential exam content leaves the platform (PART 4 SECURITY) |

## 9. How the gate is evaluated and recorded

The gate produces a verdict per environment, and the verdict has a shelf life.

- **A disqualifying check that fails means no production launch on that infrastructure.** Not a risk
  register entry, not a mitigation plan. The response is to obtain the capability or change provider.
- **A degrading check that fails is recorded with its consequence** and an owner, and the affected
  architectural claim is downgraded in the documents that make it.
- **An untested check is a failure.** There is no "presumed satisfied" state, because that state is how
  AS-02 to AS-04 came to look verified in the first place.
- **Every result records** the check id, environment, provider account, date, operator, method, and a
  link to the artifact — a log, a transcript, a screenshot of a denied request, or a test run.
- **Verdicts expire after any infrastructure change** and, absent change, after twelve months. Provider
  defaults change silently; a two-year-old proof that a bucket was private is not a proof.
- **The verdict is stored in the repository**, not in a chat log or a wiki that outlives nobody's
  memory (PD-030).

| Field | Value |
|---|---|
| Environment | |
| Provider account | |
| Date evaluated | |
| Operator | |
| Disqualifying checks failed | |
| Degrading checks failed | |
| Untested checks | |
| Verdict | |
| Expires | |

No verdict has been recorded. Production readiness is therefore currently **failed**, which is the
correct state for a platform with no infrastructure provisioned, and it is stated explicitly so that no
document elsewhere in this repository can be read as implying otherwise.

## 10. Relationship to the assumption register

AS-02, AS-03, AS-04 and AS-16 remain assumptions in
`../architecture/13-CONTRADICTIONS-AND-ASSUMPTIONS.md` §5 and are not marked verified. Their status
changes only when the corresponding gates pass against a real environment:

| Assumption | Verified by | Current state |
|---|---|---|
| AS-02 PostgreSQL permits non-bypassing RLS roles | G-01.1 to G-01.6 | Unverified |
| AS-03 KMS available for envelope encryption | G-02.1 to G-02.5 | Unverified |
| AS-04 Object storage supports signed URLs, versioning, object lock | G-03.1 to G-03.7 | Unverified |
| AS-16 Host provides private-by-default storage, external key management and write-once retention | G-02.1 to G-02.5, G-03.1 to G-03.7 | Unverified |

Recording them as unverified is the accurate position. An architecture that depends on a capability
nobody has tested should say which capability, so that the test happens before provisioning rather than
during an incident.
