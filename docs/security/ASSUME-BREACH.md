# Assume-Breach Review — Compromise Containment

Status: Proposed
Traces to: MASTER_PRODUCT_SPEC.md — SECURITY, SECURITY STANDARD, CRITICAL SECURITY PRINCIPLE, PLATFORM SECURITY TEST, AI-GENERATED CODE, BACKUPS, HOSTING
Authority: subordinate to `../MASTER_PRODUCT_SPEC.md`, `../PRODUCT_DECISIONS.md` and the accepted ADRs
Companion to: `THREAT-MODEL.md`, `PERMISSION-MATRIX.md`, `SECURITY-PHASE-EXIT.md`, `../architecture/04-AUTHENTICATION.md`, `../architecture/05-AUTHORIZATION.md`, `../architecture/03-TENANCY.md`, `../architecture/06-STORAGE.md`, `../deployment/BACKUP-AND-DR.md`

## 1. Why this document exists

`THREAT-MODEL.md` answers what is worth attacking and which control must defeat each named abuse.
This document answers the next question: what still holds after a control has already failed.

The method is PREVENT, CONTAIN, DETECT, RESPOND, RECOVER, LEARN. Prevention is not assumed to
succeed. Containment is the property that stops one compromised identity or system from becoming
every school's breach.

This is a security-architecture review. It does not claim the platform is unhackable, production
ready, penetration tested or that any register row is implemented. Register rows cited here are
specified obligations (`B-08`), not passing tests.

## 2. Method

Each identity, system and attack class is judged against four questions:

1. What can the compromised principal or system reach.
2. What must remain unreachable even then.
3. How the blast is detected, revoked and recovered from.
4. Which implementation phase owns the control.

A finding is a `BLOCKS_PROMPT_3` BLOCKER or CRITICAL only when technical foundation work would
encode an unsafe design. HIGH and MEDIUM findings that belong to identity, domain, pilot,
production or operations are recorded with that activation phase. They do not stop Prompt 3.

## 3. Verdict

**Assume-Breach overall: contained at architecture, not operational.**

No unresolved BLOCKER or CRITICAL specifically blocks Prompt 3 technical foundation. The
invariants in §4 are already designed. The executable proofs are `B-08`. Host, WAF, DDoS, restore
drills, SBOM and artifact signing are later gates (`B-09`, `B-10`, launch, operations).

Residual risk that cannot be designed away is restated in §16 and in `THREAT-MODEL.md` §8:
malicious insiders with legitimate access, compromised endpoints, human exam leakage, volumetric
DoS, and shared-schema tenancy (ADR-0003).

## 4. Blast-radius invariants

These must survive the compromise of any single identity or any single system below the data-tier
admin credential. A design that violates one is a BLOCKER.

| ID | Invariant | Primary evidence |
|---|---|---|
| BR-01 | School A data is unreachable from School B's principal, session, cache key, object key, job or webhook | ADR-0003, `../architecture/03-TENANCY.md`, TEN-001 to TEN-025 |
| BR-02 | A tenant principal cannot become a platform principal by any attribute, role or `StaffProfile` change | ADR-0016, SEC-013, PRM-047, PRM-066 to PRM-073, TEN-028 |
| BR-03 | Default platform authority is zero tenant data access; a support grant is scoped, timed, reason-bound, MFA-gated, tenant-visible and individually audited | ADR-0016, `../architecture/05-AUTHORIZATION.md` §9, PRM-050 to PRM-055 |
| BR-04 | Safeguarding and health content is unreachable under any support grant and under every shipped role template | ADR-0018, ADR-0016 §8, PRM-030, PRM-051, PRM-052 |
| BR-05 | Rank is not writable; a published result is immutable; money is integer minor units; payment status is never client-supplied | ADR-0008, ADR-0009, ADR-0005, INT-001, INT-013, INT-031 |
| BR-06 | Audit is append-only and hash-chained; the application role cannot update or delete it | ADR-0007, INT-040, INT-041 |
| BR-07 | Production credentials cannot destroy every recovery copy | ADR-0022, `../deployment/BACKUP-AND-DR.md` §3, A-24, SEC-032, SEC-033 |
| BR-08 | Exam questions are not delivered before their window, including to the owner | ADR-0011, PRM-025, INT-091 |
| BR-09 | Untrusted documents parse in a networkless worker with no provider secrets | ADR-0015, SEC-042, SEC-043 |
| BR-10 | Stolen-device response is session revocation plus credential rotation. There is no `DEVICE` entity. `SESSION.device_label` / `PLATFORM_SESSION.device_label` are metadata | `../architecture/04-AUTHENTICATION.md` §5, `../database/ERD.md` §1, SEC-061, PRM-059 |

## 5. Identity compromise matrix

Reachable means what the live session can still do after the credential or device is in an
attacker's hands, before revocation. Unreachable is the containment claim.

| Identity | Reachable | Must remain unreachable | Prevent | Contain / detect / respond | Phase |
|---|---|---|---|---|---|
| Student | Own attempt, own published results, own documents | Upcoming questions, other students, scores, finance, staff data | Server-time windows; no rank or score write path | Per-attempt exam rate limits; revoke session; re-issue school-managed credentials | Identity + examination module |
| Parent / guardian | Linked children only | Unlinked children, staff records, other guardians, unpublished results | `GuardianRelationship` object auth; optional MFA | Session list/revoke; SEC-015 uniform auth responses | Identity + enrollment |
| Teacher | Assigned offerings | Unassigned classes, published-result mutation, rank, restricted records, bulk export unless granted | Scope + object layers; no rank API | Step-up on publish paths they should not hold; assignment change revokes scope | Identity + academics |
| HOD | Department scope | Other departments, restricted records, bank configuration | Scope kind `department` | Same as teacher, narrower blast than school-wide admin | Identity + academics |
| Bursar | Fees, expenses, invoices of this school | Other schools, results mutation, safeguarding, platform billing | MFA-mandatory financial permissions; void-not-delete | Step-up on reverse/void; financial_dispute hold; INT-030 | Identity + finance |
| Admin | Configuration, some HR, some results workflow | Restricted records, private message content they are not party to, other tenants, platform plane | Seven layers; no role-name checks | Permission change is step-up + audit; no self-escalation (PRM-015) | Identity |
| Principal | Results publish/amend in template, school operations | Restricted record content, other schools, platform plane | MFA + step-up on publish/amend | Amendment is a new version; INT-013, INT-016, INT-017 | Identity + results |
| Owner | Broad executive read in this school | Result alteration, private message bodies, safeguarding/health content, other owned schools in V1 | PD-033, `../architecture/05-AUTHORIZATION.md` §8, TEN-031 | Same; group membership is not an access path (ADR-0004) | Identity |
| Consultant | Explicit, dated, per-module scopes | Anything outside those scopes, after expiry, after revoke | Default deny; time-limited | Immediate revoke (PRM-023); no standing student-data template | Identity + named modules |
| Clinical role (Class C) | Designated health records, read-audited | Safeguarding, other students, finance, exams | Standing grant only; not in shipped templates | Read audit; subject-of-concern N/A for health lead's own files | Restricted modules (`B-12`) |
| Safeguarding role | Named concerns except where they are the subject | Concerns that name them; health-by-default; other schools | ADR-0018 §7; PRM-040, PRM-041 | Class A is exceptional, notified, reviewed | Restricted modules (`B-12`) |
| Platform support | Operational metadata; tenant data only under a live grant | Restricted content even under a grant; billing-is-not-data | Separate `PLATFORM_PRINCIPAL`; grant workflow | Tenant-visible grant; every read audited; auto-expiry | Identity + control plane |
| Platform administrator / owner | Provisioning, flags, suspend, support approval | Tenant business data without a grant; self-approved grants | Mandatory MFA; separate cookie and host | `platform.request_*` and `platform.approve_*` held by different people; PRM-074 | Identity + control plane |

Low-risk guardian actions (view a published result, pay an invoice, read a notice) must not demand
repeated high-friction authentication. MFA is optional for guardians. Step-up applies to the
catalog in §11, not to ordinary parent reads.

## 6. System compromise matrix

| System | Reachable | Must remain unreachable | Prevent | Contain / detect / respond / recover | Phase |
|---|---|---|---|---|---|
| User device | Whatever the session can do | Other users; step-up operations after `step_up_at` ages out | Session inventory; short idle for privileged; Secure/HttpOnly/SameSite | User or admin revokes session; password/MFA change invalidates others; SEC-061, PRM-059 | Identity |
| Privileged device | Privileged session | Same, plus platform plane if it is a tenant device | Shorter lifetime; mandatory MFA; optional platform IP allow-list | Immediate revoke; credential rotation; security notification | Identity |
| Session / token | The principal's current rights | Refresh-reuse continuation; revoked session reuse | Server-side sessions; family rotation | Reuse revokes the family (SEC-018); list and revoke | Identity |
| Password | Login if no MFA | MFA-held permissions; step-up operations | Argon2id; breached-password check; backoff | Reset does not disable MFA (SEC-017); notify verified channels | Identity |
| MFA / recovery | Second-factor bypass if codes stolen | Silent MFA removal via password reset; SIM-swap as MFA | Hashed recovery codes; single-use; count shown; SMS not primary (SEC-062) | Admin-assisted recovery is audited; all sessions revoked | Identity |
| Application server | Process memory, config, DB/Redis/object credentials it holds | Backup deletion credentials; migration role; KMS unrestricted decrypt; other tenants via RLS | Least privilege; no secrets in images | Rotate all runtime secrets; rebuild instances; do not treat logs as clean | Production |
| PostgreSQL application credential | Rows RLS permits for set `school_id` | Other tenants if GUC is correct; audit UPDATE/DELETE; RLS disable | TEN-006; separate migration role | Rotate; PITR; chain-verify audit | Schema (`B-07B`) + host |
| PostgreSQL migration / admin credential | Schema, possibly RLS bypass | Must never live in the application runtime | Separate role; break-glass custody | Rotate; treat as incident; restore if DDL abused | Host / operations |
| Redis | Sessions, rate-limit counters, locks, cache | PostgreSQL data; object bytes; KMS keys; authorization decisions | Private network; tenant-prefixed keys; Redis is not an authorization oracle (TEN-037) | Flush+rotate; force re-authentication; rebuild counters fail-closed | Identity design; host for network |
| Celery / broker | Queued payloads, worker code | Parser worker secrets; other queues' isolation | Queue topology; tenant on every task; no unscoped run (TEN-020) | Purge hostile queues; recheck auth at execute (PRM-060); INT-088 | Jobs + host |
| Object storage | Objects the stolen credential can read/write | Other classes' key scopes; anonymous listing; SC-5/SC-6 delete | Private buckets; derived class; signed URLs; SEC-022 to SEC-033 | Rotate keys; inventory; versioning; immutable tier | Storage + host |
| KMS | Decrypt for authorized key scope | Other scopes (exam vs restricted vs backup) | Per-class key scope (ADR-0022 §4) | Rotate/re-wrap; SEC-030, SEC-031 | Host (`B-09`) |
| Email / SMS / push | Send as the school; OTP delivery if used | Sensitive bodies; cost-uncapped SMS; security-alert suppression | SEC-058, SEC-059; security notifications ignore caps | Disable provider; rotate; cost alerts | Notifications + ops |
| Payment provider / webhook | Fake or replayed events if secrets stolen | Double-credit; client-set paid status | Signature, freshness, idempotency, amount check | Rotate webhook secret; reconcile; INT-031, INT-032, SEC-049 | Finance + integrations |
| Source repository credentials | History, future pushes | Production runtime secrets if never committed | SEC-SCAN; no secrets in git | Revoke tokens; rotate; review history | Now (`B-07A`) + host protections (`B-10`) |
| CI/CD | Pipeline definition, possibly release | Unsigned prod deploy if signing exists; skipped security tests | CFG-002; `CI_GATES.md` §5; A-26 | Freeze pipeline; revert; designated review | `B-07B` / `B-10` |
| Dependency / build pipeline | Malicious transitive code | Unsigned promotion | Pin + pip-audit now; SBOM/sign later; CFG-002 | Pin rollback; rebuild | Now for `tools/ci`; app deps at first lockfile |
| Backup credentials / storage | Recovery copies | Production destroy-all if credentials are separate | Append-only write; object lock; off-site account; SEC-033 | Restore from locked tier; rotate; ransomware drill | `B-09` / `B-10` / launch |

## 7. Attack-class coverage

Existing abuse cases remain authoritative. New cases A-51 to A-57 close Assume-Breach gaps that
were designed in architecture but not named as abuse cases.

| Attack | Existing | Added | Containment |
|---|---|---|---|
| Phishing | A-27 | A-51 | Session inventory; MFA; no SMS-primary; step-up on catalog |
| Credential stuffing / spraying / bots / brute force | A-27, SEC-016, SEC-020 | A-54 | Backoff, uniform responses, independent surface limits |
| Session theft | A-17, SEC-021, PRM-059 | A-51 | Step-up; revoke; family reuse |
| Account recovery / MFA reset | SEC-017 | A-52 | Reset does not disable MFA |
| SIM swap | — | A-53 | SMS OTP is not a primary factor |
| Malicious insider | A-14, A-16, A-31, A-32 | — | Least privilege, audit, two-person only where §11 says so |
| IDOR/BOLA | A-08, PRM-005, PRM-019 | — | Object layer; unguessable ids |
| Cross-tenant | A-38, TEN-001 | — | App scope + RLS |
| Privilege escalation | A-16, PRM-015, PRM-047 | — | Deny by default; separate planes |
| Ransomware / backup destruction | A-24, A-48 | — | Separate backup credentials; immutable SC-6 |
| Database compromise | A-23 | — | RLS; append-only audit; separate admin role |
| Redis compromise | TEN-018 | A-55 | Private Redis; not an authorization oracle; fail-closed; TEN-037 |
| Object-storage compromise | A-02, A-30, A-47 | — | Class, signature, no listing |
| Application compromise | A-26 | — | Rotate runtime secrets; do not trust the box |
| Key compromise | A-49 | — | Scope-separated keys |
| CI/CD / supply chain / secret leakage | A-26, SEC-SCAN | A-57 | Pins, audit, no secrets in git; SBOM later |
| Malicious DOCX/PDF / parser / zip bomb | A-19, A-29, SEC-042 to SEC-047 | — | Networkless worker, caps, no secrets |
| Exam-question theft | A-01, A-02 | — | Windowed delivery; short signed URLs |
| Result / ranking manipulation | A-05, A-06 | — | No rank write; immutable publish |
| Payment replay / fraud | A-09, A-10, A-11 | — | Signature, idempotency, no client status |
| Audit destruction | A-23, A-48 | — | Trigger + hash chain + SC-5 |
| DoS / resource exhaustion | A-28, SEC-038, SEC-045 | A-54 | Limits, queue isolation, edge later |
| Restore overwrite of integrity records | A-24 | A-56 | Amendment and void paths only; INT-117 |

## 8. Phishing and account takeover

Requirements, already in `../architecture/04-AUTHENTICATION.md` unless noted:

| Control | Who | Friction | Phase |
|---|---|---|---|
| Argon2id passwords | All password principals | Low | Identity |
| TOTP | Privileged and any `is_sensitive` holder | Medium | Identity |
| Recovery codes | MFA holders | Medium | Identity |
| WebAuthn / passkeys | Schema in V1; factor in V2; appropriate for platform principals and highly privileged school roles | High, phishing-resistant | Schema now; UX V2 |
| SMS OTP | Not a primary factor. Fallback only, weaker assurance recorded | Unsuitable against SIM swap | Identity must not ship it as MFA |
| MFA mandatory | Platform principal always; owner, director, administrator, principal, bursar, HR by default; any sensitive permission | High | Identity |
| MFA optional | Guardians; students off by default | Do not impose on low-risk parent reads | Identity |
| Step-up / recent-auth | Catalog in §11 via `step_up_at` | High, only there | Identity |
| Session / device inventory | `SESSION` / `PLATFORM_SESSION` rows with `device_label` | Low | Identity |
| Session revocation | Self-service and scoped admin | Low | Identity |
| MFA-reset protection | Password reset does not disable MFA | High | Identity |
| Privileged account recovery | Administrator-assisted, identity-verified, audited; not a quiet email loop | High | Identity |
| Security notifications | Credential change, new session, MFA change, lockout, impersonation | In-product guaranteed; external best-effort | Identity + ADR-0020 for restricted events |

Stolen-device playbook: revoke sessions on that principal, rotate password and recovery codes,
review MFA factors, notify verified channels. Do not invent a hardware inventory.

## 9. Bot and abuse

Application limits never yield to a WAF. Edge controls are additional (`B-10` / operations).

| Surface | Control | Register / gate |
|---|---|---|
| Login | Per-account and per-IP progressive backoff; lockout; uniform timing | SEC-016, SEC-020 |
| Credential stuffing / spraying | Same plus breached-password rejection | SEC-016 |
| Password reset | Rate limited; identical response | SEC-015, SEC-064 |
| OTP / TOTP verify | Attempt cap then challenge invalidation | SEC-064 |
| Invitation | Per-school and per-IP cap; no SMS fan-out without quota | SEC-064, SEC-058 |
| Public verification | Throttle; no account oracle | SEC-015, SEC-064 |
| Uploads | Size, quota, type, malware, polyglot | SEC-035 to SEC-038 |
| Messaging spam | Permission + rate limit; no thread grant from a tag | PRM-027, SEC-064 |
| Search / report / export | Tighter API limits; export is `[M][U][R]` and audited | PRM-029, SEC-040 |
| Exam endpoints | Per-attempt limits | SEC-064, INT-091 |
| Future WAF / bot / DDoS | CDN/WAF in `../deployment/DEPLOYMENT-ARCHITECTURE.md` §2 | Production / operations; not Prompt 3 |

## 10. Data classification

The five labels map onto ADR-0022 classes. They do not introduce a parallel scheme and they do
not imply a public bucket.

| Label | Storage class | Examples | Auth | Encryption | Logging | Retention / export / destruction | Backup |
|---|---|---|---|---|---|---|---|
| PUBLIC | `SC-1` | Re-encoded logos, favicons | Anonymous read of that object only | Provider-managed | No PII | Tenant lifecycle; no personal data admitted | Ordinary |
| INTERNAL | not object-classed, or `SC-2` operational | Feature flags, health, aggregate metrics | Platform or school-ops permissions | TLS + at rest | No secrets | Operational | Ordinary |
| CONFIDENTIAL | `SC-2` | Photos, submissions, receipts, messages, generated documents | Tenant + permission + object | Tenant-partitioned key | Redact bodies | Hold-aware; restriction not delete | Encrypted, tenant-scoped restore |
| RESTRICTED | `SC-3` | Questions, keys, papers, import sources | Question-bank / exam auth; never public URL | Envelope, exam key scope | No answer keys in logs | Long archival | Encrypted; exam key scope |
| HIGHLY_RESTRICTED | `SC-4`, plus `SC-5` evidence, `SC-6` backups, credentials, TOTP secrets | Safeguarding/health attachments; audit exports; backups | Designated or exceptional access; no support-grant path for `SC-4` | Separate key scope; hashed secrets | Read-audit; no payload secrets | Holds; tombstone two-person; write-once on `SC-5`/`SC-6` | Separate credentials; immutable tier |

Authorization is always the seven layers. Storage class is derived, never caller-supplied.
Export of CONFIDENTIAL and above is a high-risk action (§11). HIGHLY_RESTRICTED content is
absent from general search, analytics and notification bodies (PRM-042, SEC-059).

## 11. High-risk action catalog

Stronger controls are combined according to risk. They are not all required on every row.
Two-person approval is used where a single compromised privileged session would be irreversible
or cross-tenant. It is not used for ordinary teaching, ordinary parent actions, or Class B
emergency clinical access (delay is itself harm).

| Action | MFA | Step-up | Reason | Second person | Notify | Audit | Tamper evidence | Rate / cooldown |
|---|---|---|---|---|---|---|---|---|
| Privileged permission / role change | Y | Y | Y | No; no self-grant (PRM-015) | Security event | Y | Hash chain | Session invalidate on role change |
| Platform authority grant | Y | Y | Y | Yes; no self-approval | Y | Y | Y | N |
| Payment / payout configuration | Y | Y | N | No | Y | Y | Y | N |
| Bulk export | Y | Y | Y | No | Surfaced to admins | Y | Y | Rate-limited |
| Result publication | Y | Y | N | Separation of submit vs approve in templates | School-configured | Y | Immutable version | Idempotent publish |
| Published-result amendment | Y | Y | Y | No | Y | Y | New version | N |
| Exam release / export | Y | Y | Y | No | Y | Y | `SC-3` | Short URLs |
| Support access | Y | Y | Y | Request vs approve | Tenant-visible | Every access | Grant expiry | Time-limited |
| Break-glass Class A | Strongest | Y | Y | Review after, not before | Unsuppressible | Read + grant | Outstanding review | Short expiry, single subject |
| Break-glass Class B | Y | Cheapest enrolled | Y | No | Y | Y | Short expiry | Reissue bound |
| MFA / recovery change for self | Enrolled factor | N | N | No | Verified channels | Y | Y | Revoke other sessions |
| MFA disable for another user | Y | Y | Y | No | Y | Y | Y | N |
| Retention-hold release | Y | Y | Y | Yes; creator cannot release | Security notification | Y | Y | N |
| Tombstoning | Y | Y | Y | Yes | Y | Identifiers redacted; chain remains | Y | N |
| High-value expense approval | Y | Y | Y | Separate above-threshold permission | N | Y | Void not delete | Threshold config |
| Tenant suspend / purge | Y | Y | Y | Platform owner for purge | Y | Y | Hold check | Purge not on suspend path |

## 12. Backup and ransomware

Validated against `../deployment/BACKUP-AND-DR.md`. None of this is Prompt 3 work.

| Requirement | Architecture | Phase |
|---|---|---|
| Credential separation | Production application cannot delete backups; backup write is append-only | `B-09` / `B-10` |
| Off-site recovery | Different region and account | `B-10` |
| Immutability / object lock | Locked tier; `SC-6` write-once | `B-09` capability, `B-10` provision |
| Restoration tests | Isolated target; chain verification; recorded timings | Launch / `CAP`; INT-117 obligation |
| RPO / RTO | Targets in `../deployment/BACKUP-AND-DR.md` §5; unquoted until drilled | Operations |
| Key recovery | Secret-store backup with separate custody | `B-10` |
| Ransomware exercises | Rebuild from locked tier; treat failed drill as incident | Operations |
| App compromise must not delete every copy | BR-07; A-24; SEC-032; SEC-033 | Host |

Exact retention durations remain C-08 / `B-13` (`BLOCKS_PRODUCTION`). Audit pruning stays
disabled until that sign-off.

## 13. Supply chain

| Requirement | Now | Later |
|---|---|---|
| Dependency pinning | `tools/ci` toolchain pins; CFG-002 refuses unpinning | Application lockfile at first Python/Django tree (`B-07B`) |
| Scanning | pip-audit and ruff SAST on `tools/ci`; SEC-SCAN | Same on application deps when they exist |
| Least privilege | Pipeline has no production deploy credentials in this repository | Host-enforced reviewers, protected paths (`B-10`) |
| Secret isolation | SEC-SCAN; no LLM or runtime secrets in the repo | Runtime secret store |
| SBOM | Not required to begin Prompt 3 | Production / release engineering |
| Build / release provenance | Linear history specified; host not selected | `B-10` |
| Artifact signing | Not justified before a release artifact exists | Production |

A-57 records the hostile case. It does not invent a second checker framework.

## 14. Prompt 3 and later-phase requirements

This section is the traceability `SECURITY-PHASE-EXIT.md` §4 E-06 requires.

### Prompt 3 technical foundation

In scope as design to encode, not as business modules:

- Repository layout and toolchain only.
- Identity schema shape already in `../database/ERD.md` §1 and §1.1: `USER`, `SESSION` with
  `device_label`, `PLATFORM_PRINCIPAL`, `PLATFORM_SESSION`, `USER_CREDENTIAL` / `MFA_FACTOR`
  including WebAuthn kind. No `DEVICE` table.
- Authentication ports: Argon2id, TOTP, recovery codes, session revoke, step-up field, uniform
  auth responses, rate-limit keys tenant-prefixed in Redis.
- Tenancy ports: `school_id`, RLS role separation as specified, not implemented until migrations
  (`ARC-017` / `ARC-018` stay `INERT`).
- Classification vocabulary `SC-1` to `SC-6` in storage port shape, no bucket implementation.
- SMS OTP not modelled as primary MFA.

Out of scope: Django models for schools, results, fees, exams, messages; any `domains/` package
without `ARC-001` to `ARC-013` in the same PR; closing `B-07`.

### Identity and tenancy

SEC-014 to SEC-021, SEC-061 to SEC-064, PRM-056 to PRM-061, PRM-047, PRM-066 to PRM-074,
TEN-001 to TEN-013, TEN-028 to TEN-037, BR-01 to BR-03, BR-10.

### Domain implementation

Results, finance, exams, communication, restricted modules: existing INT / PRM / SEC rows for
those domains. Restricted modules also `B-12`. Enums and attendance `B-15`.

### Pilot

`B-08` (executable registers), `B-09` (capability). Restore rehearsal still launch/`CAP`.

### Production and operations

`B-10`, `B-13`, C-08, WAF/DDoS, SBOM, signing, ransomware drills, independent testing, DAST.

## 15. Availability and security

| Load | Application requirement | Edge / host | Phase |
|---|---|---|---|
| Result-publication spike | Isolated queues; idempotent publish; recalculation coalesced | Horizontal app tier | Domain + host |
| CBT peaks | Per-attempt limits; no future questions on the wire | Capacity; freeze windows | Examination + host |
| Payment peaks | Webhook idempotency; breaker | Provider SLOs | Finance + ops |
| Notification fan-out | Inbox is source of truth; security queue isolated (INT-088) | Provider caps | Notifications |
| Upload abuse | Size/quota; parser caps; separate documents queue | WAF optional | Storage + jobs |
| Expensive query / report | Pagination, timeouts, export permission | — | Every list endpoint |
| Resource exhaustion | Queue isolation INT-088; statement timeouts | — | Jobs + DB |
| DDoS | Not solvable in Django | CDN/WAF | Production; not Prompt 3 |

Edge protection never replaces authorization.

## 16. Residual risks

Unchanged in kind from `THREAT-MODEL.md` §8. Assume-Breach adds:

| Risk | Why it remains | Posture |
|---|---|---|
| Privileged session on a stolen laptop before revoke | Physical control is outside the platform | Inventory, short idle, step-up, revoke |
| Redis used as a session store | Compromise forges sessions until rotated | Private net, rotate, global revoke, fail-closed limits |
| Shared-schema defect | ADR-0003 tradeoff | RLS + tests + review |
| Volumetric DDoS | Exceeds application controls | Edge; graceful degradation; no uptime promise |
| WebAuthn not in V1 UX | Schema now, factor V2 | TOTP + recovery until then; SMS not a substitute |
| Restore never drilled | Paper RTO | `CAP` / operations; INT-117 |

## 17. Findings

Severity uses REVIEW SEVERITY. Activation is the earliest honest gate.

| Sev | Finding | Activation |
|---|---|---|
| — | No BLOCKER or CRITICAL blocks Prompt 3 technical foundation | — |
| HIGH | No executable test exists for any register row | `B-08`, `BLOCKS_PILOT` |
| HIGH | Host capability and provisioning absent; BR-07 cannot be demonstrated on real media | `B-09` / `B-10` |
| HIGH | Independent testing, DAST, restore drills absent | Launch / `CAP` |
| HIGH | Restricted-module designated roles unconfirmed | `B-12`, those modules only |
| HIGH | Retention schedule unsigned; pruning stays off | `B-13`, `BLOCKS_PRODUCTION` |
| MEDIUM | WebAuthn UX is V2; phishing resistance for privileged users is TOTP until then | Identity V1 + V2 |
| MEDIUM | WAF, DDoS, bot edge unspecified beyond topology | Production / operations |
| MEDIUM | SBOM and artifact signing not yet justified | Production / release |
| MEDIUM | Redis ACL and network isolation are host settings | `B-10`; TEN-037 specifies the app-side contract |
| MEDIUM | Invitation and public-verification throttles were implicit; now SEC-064 | Identity |
| LOW | Exact RPO/RTO numbers are targets until drilled | Operations |

## 18. Review triggers

Revisit with `THREAT-MODEL.md` when a new principal type, provider, domain, destruction path,
storage class or incident appears, when WebAuthn ships, or when a host is selected.
