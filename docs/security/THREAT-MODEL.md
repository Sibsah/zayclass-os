# Threat Model — ZayClass OS

Status: Proposed
Traces to: MASTER_PRODUCT_SPEC.md — SECURITY, SECURITY STANDARD, CRITICAL SECURITY PRINCIPLE, RESULT SECURITY, EXAM SECURITY, FINANCIAL SECURITY, COMMUNICATION PRIVACY, PLATFORM SECURITY TEST, AI-GENERATED CODE, TESTING
Baseline: OWASP ASVS Level 2, with stronger controls in high-value areas (SECURITY STANDARD)

## 1. Scope and method

This document identifies what is worth attacking, who would attack it, where the trust
boundaries are, and which controls exist. Analysis is STRIDE per trust boundary, plus abuse
cases specific to a school operating system, plus the failure modes the spec names explicitly.

It does not claim completeness, and the platform is not described as unhackable
(SECURITY STANDARD: "Do not ever describe the application as 'unhackable'"). It is a living
document to be revisited each time a domain is implemented.

## 2. Assets, ranked by consequence of compromise

| Rank | Asset | Why it matters | Primary harm |
|---|---|---|---|
| 1 | Child personal data, safeguarding records, health records | Minors; safeguarding notes may concern abuse | Physical risk to a child; legal and criminal exposure |
| 2 | Exam questions and answer keys before release | Direct incentive to steal; irreversible once leaked | Invalidated exams, institutional reputation |
| 3 | Approved and published results | Determine progression and life outcomes | Fraud, disputes, loss of trust in the school |
| 4 | Authentication credentials and sessions | Gateway to everything else | Full account and tenant compromise |
| 5 | Financial records: invoices, payments, expenses | Money, and two separate money domains | Theft, fraud, unreconcilable books |
| 6 | Cross-tenant data boundary | One breach becomes every school's breach | Existential business failure |
| 7 | Audit log integrity | The only record of what happened | Undetectable wrongdoing |
| 8 | Private staff conversations | Explicit spec requirement on tagging | Privacy breach, employment consequences |
| 9 | Platform control plane | Access to all tenants | Total compromise |
| 10 | Backups | Contain everything, often less guarded | Breach or unrecoverable loss |
| 11 | Guardian and staff contact data | Attractive for fraud and phishing | Targeted scams against parents |
| 12 | Availability during exams and result publication | Time-critical windows | Operational crisis |

Ranking matters: where controls conflict with convenience, the higher-ranked asset wins.

## 3. Actors

Legitimate principals: platform operator staff, school owner, school administrator, bursar,
teacher, non-academic staff, consultant, student, guardian, integration systems.

Threat actors:

| Actor | Motivation | Capability |
|---|---|---|
| Opportunistic external attacker | Data resale, ransom, defacement | Automated scanning, credential stuffing, known CVEs |
| Student | Exam advantage, grade change, peer data | Authenticated insider, high motivation, low budget, ample time, physically present during exams |
| Guardian | Advantage for their child, other children's data | Authenticated, socially credible |
| Teacher | Cover an error, alter a score, curiosity | Authenticated with legitimate partial access |
| Disgruntled or departing staff | Retaliation, data theft | Broad legitimate access; knows the workflows |
| Compromised staff account | Whatever the attacker wants | Full rights of a real, trusted user |
| Rival school or consultant | Competitive data | Possibly legitimate limited access as consultant |
| Platform insider | Curiosity, resale, coercion | Privileged, hardest to constrain |
| Fraudster | Free enrollment, forged payment | Can forge webhooks, replay transactions |
| Automated bot | Spam, enumeration, resource exhaustion | High volume, low sophistication |
| Malicious AI coding agent or careless contribution | Removes a control to make a test pass | Write access to the codebase |

The last row is unusual and is in the spec for good reason (AI-GENERATED CODE). The codebase
itself is an attack surface when agents write it.

## 4. Trust boundaries

```mermaid
graph TD
    subgraph untrusted["Untrusted"]
        BROWSER["Browser / PWA / future native app"]
        PROVIDER["External providers and webhook senders"]
        UPLOAD["Uploaded documents and images"]
    end
    subgraph edge["Edge — TB1"]
        CDN["CDN / WAF / TLS termination"]
        LB["Reverse proxy / load balancer"]
    end
    subgraph app["Application tier — TB2"]
        DJ["Django: API, web, policies, services"]
        WRK["Celery workers"]
        PARSE["Isolated document parsing — TB5"]
    end
    subgraph data["Private data tier — TB3"]
        PG["PostgreSQL + RLS"]
        RD["Redis"]
        OBJ["Private object storage"]
    end
    subgraph cp["Control plane — TB4"]
        CPAPP["Platform admin surface"]
    end

    BROWSER --> CDN --> LB --> DJ
    PROVIDER --> CDN
    UPLOAD --> DJ --> PARSE
    DJ --> PG
    DJ --> RD
    DJ --> OBJ
    WRK --> PG
    CPAPP --> PG
    DJ -.->|"tenant boundary TB6 inside the database"| PG
```

| Boundary | Separates | Principal control |
|---|---|---|
| TB1 Edge | Internet from application | TLS, WAF, rate limits, security headers |
| TB2 Application | Anonymous from authenticated and authorized | Authentication, seven-layer authorization |
| TB3 Data tier | Application from private stores | Private networking, no public exposure, least-privilege DB roles |
| TB4 Control plane | Tenant plane from platform plane | Separate auth, separate permissions, support grants |
| TB5 Parsing sandbox | Untrusted file content from the application | No network, no secrets, resource caps, short-lived |
| TB6 Tenant boundary | School A from School B | Scoped access plus PostgreSQL RLS |

TB6 is inside the database rather than at the network edge. That is the central risk of a shared
schema, and the reason RLS is defense in depth beneath application scoping
(`../architecture/03-TENANCY.md`, ADR-0003).

## 5. STRIDE by boundary

### TB1 — Edge

| Threat | Vector | Control |
|---|---|---|
| Spoofing | Phishing a portal that looks like the school's | Per-tenant domains with automated TLS; user education out of scope but branding consistency helps |
| Tampering | Downgrade or MITM | HTTPS only, HSTS, secure cookies |
| Repudiation | Requests without traceability | Request id propagated into audit records |
| Information disclosure | Verbose errors, headers | Uniform error envelope, no stack traces, minimal server headers |
| DoS | Volumetric or expensive endpoints | CDN, WAF, per-IP and per-account rate limits, pagination caps, cost limits on report generation |
| Elevation | Path traversal to admin surfaces | Control plane on a separate host and prefix, not merely a hidden route |

### TB2 — Application and authorization

| Threat | Vector | Control |
|---|---|---|
| Spoofing | Credential stuffing, weak passwords, session fixation | Strong hashing, lockout with backoff, MFA for privileged roles, session rotation on login, device binding |
| Tampering | IDOR/BOLA on object ids | Object-level authorization in every policy; tenant-scoped querysets; unguessable identifiers; a test suite per resource |
| Repudiation | Action with no record | Audit inside the business transaction |
| Information disclosure | Over-broad serializers, unfiltered search, notification content | Field-level authorization, search scoped by permission, minimal notification payloads |
| DoS | Unbounded queries, report abuse | Pagination, query timeouts, per-tenant job quotas |
| Elevation | Horizontal and vertical escalation, mass assignment, permission self-grant | Deny by default, no self-escalation, step-up for permission changes, whitelisted writable fields |

The spec's own list is treated as a required test inventory: IDOR/BOLA, broken tenant isolation,
horizontal and vertical escalation, missing object authorization, unsafe direct model access,
insecure file URLs, SSRF, XSS, CSRF, SQL injection, unsafe uploads, weak webhook validation,
race conditions, audit bypasses (CRITICAL SECURITY PRINCIPLE).

### TB3 — Data tier

| Threat | Vector | Control |
|---|---|---|
| Spoofing | Stolen DB credentials | Secrets in a managed store, rotated, never in source |
| Tampering | Direct writes bypassing services | Least-privilege roles; no UPDATE or DELETE on audit; RLS active |
| Information disclosure | Publicly reachable Postgres or Redis | Private networking only; explicitly named as forbidden in AI-GENERATED CODE |
| DoS | Connection exhaustion, lock contention | Pooling, statement timeouts, narrow lock scopes |
| Elevation | Application role with superuser rights | Application role cannot bypass RLS; migrations use a separate role |

### TB4 — Control plane

| Threat | Vector | Control |
|---|---|---|
| Spoofing | Compromised operator account | Mandatory MFA, restricted origins, short sessions |
| Tampering | Silent tenant data edit | Support grants scoped, reason-bound, time-limited; all access audited and visible to the tenant |
| Repudiation | Untraceable support access | Both actor and grant recorded; impersonation attributed to both identities |
| Information disclosure | Blanket read access "for support" | Explicitly forbidden; billing access grants no tenant data access |
| DoS | Operator error suspending tenants | Suspension is reversible, audited, and cannot delete data |
| Elevation | Tenant user becoming platform admin | Separate user model and permission namespace; mandatory test (PLATFORM SECURITY TEST) |

### TB5 — Document parsing sandbox

| Threat | Vector | Control |
|---|---|---|
| Tampering | Macro or active content execution | Never execute active content (DOCX INGESTION); parse structure only |
| Information disclosure | XXE, external entity or remote reference in a document | External entities disabled; no network in the sandbox; no credentials mounted |
| DoS | Zip bomb, decompression bomb, pathological PDF | Size and ratio caps, page and time limits, memory caps, hard kill |
| Elevation | Parser RCE via a crafted file | Isolated worker, least privilege, no secrets, restart after each job |

### TB6 — Tenant boundary

| Threat | Vector | Control |
|---|---|---|
| Information disclosure | Missing filter in one queryset | RLS as a second gate; no unscoped default manager; architecture test forbidding raw `.objects` in services |
| Tampering | Cross-tenant write via a supplied id | Tenant verified on every object load; foreign keys validated in-tenant |
| Elevation | Cross-school role via a group school | Membership per school; group access is explicit and granted, not inherited (ADR-0004) |

## 6. Abuse cases

Concrete scenarios, each with the control that must defeat it. These are the cases to write tests
against, because they are what actually happens in schools.

| # | Abuse case | Control |
|---|---|---|
| A-01 | Student opens dev tools during a CBT exam to read upcoming questions | Questions are never sent before their window; delivery is server-authorized per question (EXAM SECURITY) |
| A-02 | Student guesses an exam asset URL | Private storage, short-lived signed URLs bound to attempt and identity (`../architecture/06-STORAGE.md`) |
| A-03 | Student changes the clock or timezone to extend an attempt | Trusted server time is authoritative; client time is advisory only |
| A-04 | Student submits a crafted request to set their own score | Score writes require teaching-assignment scope; students hold no such permission |
| A-05 | Teacher edits a published result quietly | Published results are immutable; amendment is a new versioned record with reason and audit (RESULT INTEGRITY) |
| A-06 | Teacher submits a direct write to overall position | No API accepts a rank value; rank is derived server-side only (RESULT SECURITY) |
| A-07 | Teacher enters scores for a class they do not teach | Scope check against `TeacherAssignment` for the session |
| A-08 | Guardian enumerates student ids to view another child | Object authorization via `GuardianRelationship`; mandatory test |
| A-09 | Guardian claims payment succeeded from a browser screen | Server-side verification and webhook reconciliation only (FINANCE) |
| A-10 | Fraudster replays a payment webhook to double-credit | Unique constraint on provider event id plus handler idempotency; mandatory test |
| A-11 | Fraudster forges a webhook body | Signature verification over the raw body, timestamp freshness, independent verification |
| A-12 | Staff C is tagged on one message and reads the whole A/B thread | Per-message share grants; thread access is not implied by a share (VERY IMPORTANT SPECIAL REQUIREMENT) |
| A-13 | Consultant reads finances outside agreed scope | Consultant scope is explicit, per-module, time-limited, revocable, default deny (CONSULTANTS) |
| A-14 | Departing staff bulk-exports the student database | Export is a permission, rate-limited, step-up protected, audited, and surfaced to administrators |
| A-15 | Bursar deletes an embarrassing expense | No destructive delete on financial records; void or reversal only (EXPENSES) |
| A-16 | Administrator grants themselves owner-level permissions | No self-escalation; permission changes require step-up and are audited |
| A-17 | Attacker with a stolen session moves straight to result publication | Step-up authentication required for sensitive operations |
| A-18 | Platform engineer browses a school's safeguarding notes | Support grant required, reason-bound, time-limited, tenant-visible; restricted content is unreachable under any grant (ADR-0018 §6) |
| A-19 | Attacker uploads a polyglot file that runs as HTML | Content-type verified server-side, extension not trusted, served from an isolated origin with restrictive headers |
| A-20 | Attacker uses a "verify link" feature to hit cloud metadata | Central HTTP client with address filtering and no user-supplied fetch targets |
| A-21 | Two teachers submit conflicting scores concurrently | Row locking and version checks; ranking recalculated consistently (ACID) |
| A-22 | Result publication runs twice, publishing twice | Idempotent publication keyed on scope and version |
| A-23 | Attacker with DB access edits audit history | Append-only grants, trigger, hash chain, periodic verification |
| A-24 | Ransomware operator deletes production backups | Separate credentials, off-site copies, immutable or locked retention (BACKUPS) |
| A-25 | A school's suspension for non-payment is used to withhold a child's published result | Suspension may not delete or alter records; read access policy decision escalated as item C-06 |
| A-26 | Coding agent disables a failing tenant-isolation test | Security tests are protected; CI blocks their removal; review required (AI-GENERATED CODE) |
| A-27 | Attacker enumerates accounts via login or reset responses | Uniform responses and timing on authentication and reset endpoints |
| A-28 | Bot floods SMS to run up a school's bill | Per-school SMS cost cap and rate limit (`../architecture/08-NOTIFICATIONS.md`) |
| A-29 | Question import used to exfiltrate data via an embedded remote reference | Sandbox has no network; external entities disabled |
| A-30 | Attacker replays a signed file URL after access is revoked | Short lifetimes; revocation invalidates; access logged |
| A-31 | Staff member named in a safeguarding concern reads or deletes it | Subject-of-concern exclusion: cannot read, cannot see existence, cannot break-glass, even holding a designated role (ADR-0018 §7) |
| A-32 | Staff member invokes exceptional access into a child's records out of curiosity | Typed reason, step-up, single-subject scope, short expiry, security notification written in the same transaction as the grant, read itself audited (ADR-0019 §2, §3, ADR-0020 §1) |
| A-33 | Exceptional access used routinely so alerts become background noise | Ordinary authorized clinical access is Class C and raises no alert, so routine work does not consume the alert channel; Class A and B volumes are reported separately and frequency is monitored as a signal that designated-role configuration is wrong (ADR-0019 §1, AS-14) |
| A-34 | Guardian under safeguarding investigation requests erasure of the concern | Raising a concern creates a `safeguarding_concern` retention hold automatically, so the block exists before the erasure attempt rather than depending on someone setting a field during one; the refusal does not disclose the concern's existence (ADR-0021 §7, §8) |
| A-35 | Erasure request used to destroy a disputed academic or financial record | No hard delete exists for any personal, academic or financial row; restriction removes it from operational use without destroying it (ADR-0017 §1, §2) |
| A-36 | Restricted subject still surfaces through an export, analytics or search path | `restriction_state` is denormalized onto every person entity and filtered in the selector layer; a per-domain test asserts absence from all four surfaces (`../database/ERD.md` §12) |
| A-37 | Tombstoning used to launder a record: identifiers erased to hide an actor's conduct | Tombstoning requires two different people, the audit chain is never pruned, and actor and action survive redaction of identifiers (ADR-0017 §5, §8) |
| A-38 | Owner of two schools uses a group-level report to correlate across tenants | No tenant principal holds cross-tenant read in V1; access is granted per school and no aggregate spans schools (PD-033, ADR-0004) |
| A-39 | Safeguarding content written into a staff message or a student note to evade the restricted module | General models expose no free-text sink on person records; the UI routes such input into the restricted module (ADR-0018 §10) |
| A-40 | Bursar under investigation raises an erasure request on the guardian account tied to the disputed transactions | Disputing an invoice or payment creates a `financial_dispute` hold automatically; tombstoning is refused, the refusal names the hold to an authorized actor, and the refusal is itself append-only evidence (ADR-0021 §5, §7) |
| A-41 | Actor attempts destruction through a path that is not tombstoning: tenant purge, object lifecycle expiry, orphan reaping, audit pruning or backup expiry | The hold check lives in the shared destruction path, not in each caller; every one of those five paths is enforced and an architecture test asserts no destruction entry point bypasses it (ADR-0021 §3) |
| A-42 | Hold released by the same person who created it, to clear the way for destruction | Release requires a different principal from creation, is reason-bound and audited, and emits a security notification (ADR-0021 §6, ADR-0020 §8) |
| A-43 | Emergency clinical access blocked because the SMS provider is unreachable, delaying care | The guarantee is the in-product `SECURITY_NOTIFICATION` written in the grant's transaction; no provider participates in creating it, and external dispatch is asynchronous (ADR-0020 §1, §2) |
| A-44 | Operator believes a safeguarding alert was seen because a dashboard showed it as sent | `DELIVERED` is set only on affirmative provider confirmation; channels that cannot confirm terminate at `ACCEPTED_BY_PROVIDER` and every surface shows that distinction (ADR-0020 §4, PD-036) |
| A-45 | Recipient mutes, digests or quiet-hours a break-glass alert, or an SMS cost cap suppresses it | Security notifications ignore preferences, quiet hours, digesting and coalescing, and are excluded from cost caps; total external failure escalates to the integrity dashboard rather than expiring (ADR-0020 §5, §6) |
| A-46 | Class A grant invoked and never reviewed, so the alert has no consequence | The grant is created with `review_state = outstanding` and stays visible as outstanding until a designated lead records an outcome; acknowledgement is tracked separately from delivery (ADR-0019 §3, ADR-0020 §7) |
| A-47 | Attacker uploads an SVG or a script-bearing file as a school logo to get stored XSS on a public URL | `SC-1` is the only publicly readable class; it accepts only validated raster images, re-encodes them, and never accepts SVG (ADR-0022 §2) |
| A-48 | Compromised production credential deletes or overwrites audit evidence and backups | `SC-5` and `SC-6` are write-once for their retention period, and the production credential can neither shorten nor bypass that retention; `SC-6` uses credentials separate from production (ADR-0022 §3, §4) |
| A-49 | Restricted-category attachment read using an exam-content decryption path | Key scope is per class, so compromise of exam-content decryption authority does not yield safeguarding attachments (ADR-0022 §4) |
| A-50 | Launch proceeds onto infrastructure that cannot enforce private-by-default, external key management or write-once retention | Production readiness fails closed on absent capability: the disqualifying capabilities in ADR-0022 §5 gate launch, and substitutes are permitted in development and test only (PD-037) |
| A-51 | Attacker with a stolen device or phished session continues after the owner should have revoked it | Session inventory on `SESSION` / `PLATFORM_SESSION`; revoke plus credential rotation; no `DEVICE` entity (`../architecture/04-AUTHENTICATION.md` §5, `ASSUME-BREACH.md` §8) |
| A-52 | Attacker completes password reset to silently disable MFA | Reset does not disable MFA; privileged recovery is administrator-assisted and audited (`../architecture/04-AUTHENTICATION.md` §8) |
| A-53 | Attacker uses a SIM swap as the second factor | SMS OTP is not a primary MFA factor (`../architecture/04-AUTHENTICATION.md` §3, `ASSUME-BREACH.md` §8) |
| A-54 | Bot exhausts one authentication or invitation surface so another becomes unthrottled | Independent rate limits per surface; exhausting one does not disable another (`../architecture/04-AUTHENTICATION.md` §7, `ASSUME-BREACH.md` §9) |
| A-55 | Attacker with Redis access mints a cross-tenant session or treats cache as an authorization oracle | Redis holds no authorization decision and no database secret; flushed Redis fails closed (`../architecture/03-TENANCY.md` §11, `ASSUME-BREACH.md` §6) |
| A-56 | Operator restore silently overwrites a published result or a financial record | Restore follows amendment and void paths, never in-place overwrite (`../deployment/BACKUP-AND-DR.md` §7, `ASSUME-BREACH.md` §12) |
| A-57 | Unpinned dependency or committed secret subverts the pipeline | Pins, `pip-audit`, `SEC-SCAN`, CFG-002; SBOM later (`ASSUME-BREACH.md` §13, `../testing/CI_GATES.md` §2) |

## 7. Controls summary

| Category | Controls |
|---|---|
| Identity | Strong hashing, MFA for privileged roles, lockout with backoff, session rotation and revocation, device tracking, step-up auth |
| Authorization | Deny by default; authentication, tenant, role, permission, scope, object, workflow state, invariants — all server-side |
| Tenancy | Scoped access plus RLS; no unscoped managers; isolation tests per resource |
| Data protection | TLS in transit, encryption at rest, private storage, signed short-lived URLs, field-level redaction in logs and audit, per-class key scope (ADR-0022) |
| Integrity | Append-only hash-chained audit, immutable published results, void-not-delete financials, server-derived ranking, write-once retention on audit evidence and backups |
| Restricted category | Separate namespace, zero standing access in shipped role templates, three named access classes with per-class friction and notification policy, read-level audit, excluded from support grants (ADR-0018, ADR-0019) |
| Erasure handling | Restriction plus tombstoning instead of deletion, independently created retention holds enforced at every destruction path, refusals recorded, two-person control on the irreversible steps, audit chain preserved (ADR-0017, ADR-0021) |
| Security notification | Event, audit row and in-product notification written in one transaction; delivery states report what the provider actually confirmed; not suppressible, not cost-capped, escalates on total failure (ADR-0020) |
| Application hardening | Security headers, CSP, CSRF protection, ORM parameterization, output escaping, upload validation, SSRF-safe HTTP client |
| Operational | Secrets management, dependency scanning, SAST and DAST, CI/CD protection, monitoring and alerting, incident response |
| Resilience | Rate limits, quotas, circuit breakers, queue isolation, graceful degradation |
| Recovery | Encrypted off-site backups, separate credentials, immutable retention, tested restores |

## 8. Residual risks, stated plainly

| Risk | Why it remains | Mitigation posture |
|---|---|---|
| Malicious insider with legitimate access | Cannot be eliminated without preventing work | Least privilege, audit, anomaly surfacing, review |
| Platform operator abuse | Someone must be able to operate the system | Grant-based, reason-bound, time-limited, tenant-visible access |
| Compromised endpoint or shared device | Outside the platform's control | Session controls, revocation, step-up, visible session list |
| Exam content leaked by a human proctor | People are the weakest link in exam security | Delivery audit trail supports investigation; not prevention |
| Provider breach | Third-party control | Minimize data sent, provider replaceability, isolation |
| Shared-schema tenancy defect | Consequence of the tenancy choice | RLS, tests, review discipline; ADR-0003 records the tradeoff |
| Sophisticated targeted attacker | ASVS L2 is a baseline, not a guarantee | Defense in depth, monitoring, incident response, no unhackability claim |
| Denial of service at scale | Volumetric attacks exceed application controls | Edge protection, capacity planning, degradation over failure |
| Designated role holder abuses standing access | Somebody must be able to read a child's safeguarding file | Reads audited individually, access reviewable by the school, subject-of-concern exclusion, Class C volume visible on the integrity dashboard |
| Exceptional access abused during a genuine emergency window | Prior approval would make emergency access useless (ADR-0018, alternatives) | Detection after the fact: transactional security notification, short expiry, single-subject scope, mandatory Class A review |
| Restriction is not destruction | A regulator may require actual erasure | Stated as AS-13. If required, ADR-0017 needs a targeted redaction path with audit-chain re-anchoring. Designed for, not built |
| Delivery of an external security alert cannot always be proven | SMS is carrier-dependent, email is filtered, push tokens go stale | The in-product notification is the guarantee; external state is reported honestly and total failure escalates rather than expiring (ADR-0020 §4, §6) |
| Holds accumulate and are never released | Releasing feels riskier than leaving a hold in place | Accepted, consistent with the monotonic-growth tradeoff; long-lived holds are surfaced for review rather than auto-expired (ADR-0021 consequences) |
| A school uses retention holds to defeat legitimate erasure requests | The platform cannot adjudicate whether a claimed obligation is genuine | Closed basis vocabulary, named authority, audit trail and review surface make the pattern visible; the platform does not pretend to judge it |
| `SC-1` branding assets are publicly enumerable | Public readability is the point of the class | Narrow: validated re-encoded raster images only, no SVG, no personal data admitted to the class (ADR-0022 §2) |

## 9. Mandatory security tests

The spec's TESTING list, restated as a required suite. These are gating: a release with any of
these failing does not ship.

| Test | Source |
|---|---|
| School A cannot access School B | TESTING |
| Parent A cannot access another parent's child | TESTING |
| Teacher A cannot edit an unauthorized subject or class | TESTING |
| Consultant cannot access a disabled scope | TESTING |
| Unauthorized users cannot alter results | TESTING |
| Published result cannot be silently changed | TESTING |
| Positions cannot be manually manipulated | TESTING |
| Exam questions cannot be retrieved before the permitted time | TESTING |
| Signed private file URLs expire | TESTING |
| Payment webhook cannot double-credit | TESTING |
| Query permissions work | TESTING |
| Tagged staff cannot read unrelated conversation history | TESTING |
| A compromised ordinary tenant user does not become a platform administrator | PLATFORM SECURITY TEST |

Added by this threat model: SSRF refusal including redirect and rebinding, upload polyglot
rejection, audit immutability and chain verification, step-up enforcement on every sensitive
operation, no self-escalation of permissions, suspension causes no data loss, backup restore
verification, and rate-limit enforcement on authentication.

Added by the accepted decisions PD-031 to PD-033:

| Test | Source |
|---|---|
| No code path hard-deletes a person, result, financial row or audit row | ADR-0017 §1 |
| A restricted subject is absent from list, search, export and analytics in every domain | ADR-0017 §2, A-36 |
| The audit chain still verifies after identifier redaction | ADR-0017 §5, A-37 |
| A tombstone transition is refused when requester and approver are the same person | ADR-0017 §8, A-37 |
| No shipped role template holds standing safeguarding or health access | ADR-0018 §2 |
| Exceptional access without reason, step-up or expiry cannot be created | ADR-0018 §4, ADR-0019 §2 |
| A staff member named in a concern cannot read it, see it, or invoke Class A against it | ADR-0018 §7, A-31 |
| A read of restricted content emits an audit event, not only a write | ADR-0018 §9, A-32 |
| No support grant scope admits safeguarding or health | ADR-0016 §8, A-18 |
| An owner is refused result alteration, private message content and restricted records | PD-033 |
| An owner holding roles in two schools cannot read across them | PD-033, A-38 |

Added by the accepted decisions PD-034 to PD-037:

| Test | Source |
|---|---|
| Class C access by the designated health lead raises no alert and emits no security event, and is still audited at read level | ADR-0019 §1, A-33 |
| `access_class` is derived server-side; a submitted class is ignored | ADR-0019 §4 |
| A Class A grant is created `outstanding` and cannot be closed without a recorded review outcome | ADR-0019 §3, A-46 |
| A grant, its audit event and its security notification rows commit together, or none of them commit | ADR-0020 §1, A-43 |
| A grant with no security notification row cannot be written | ADR-0020 §3 |
| `DELIVERED` cannot be set without provider confirmation; a non-confirming channel terminates at `ACCEPTED_BY_PROVIDER` | ADR-0020 §4, A-44 |
| A security notification ignores quiet hours, digesting and recipient preference, and is not suppressed by an SMS cost cap | ADR-0020 §5, A-45 |
| Total external delivery failure escalates and remains outstanding rather than expiring | ADR-0020 §6, A-45 |
| Tombstoning a subject under an active hold is refused, and the refusal is recorded append-only | ADR-0021 §5, A-40 |
| The refusal is non-specific to an actor who may not know a safeguarding concern exists | ADR-0021 §8, A-34 |
| Raising a safeguarding concern, and disputing an invoice or payment, each create a hold without human action | ADR-0021 §7, A-34, A-40 |
| Tenant purge, object lifecycle expiry, orphan reaping, audit pruning and backup expiry are each refused for held scopes | ADR-0021 §3, A-41 |
| No destruction entry point bypasses the hold check | ADR-0021 §3, A-41 |
| Release by the creating principal is refused; release by a different authorized principal succeeds and notifies | ADR-0021 §6, A-42 |
| An expired hold destroys nothing; destruction still requires the separate tombstoning act | ADR-0021 §6 |
| `SC-1` rejects SVG and any non-image write, and re-encodes what it accepts | ADR-0022 §2, A-47 |
| `SC-2` to `SC-6` deny anonymous read | ADR-0022 §5, A-47 |
| A production credential cannot delete, overwrite or shorten retention on an `SC-5` or `SC-6` object | ADR-0022 §3, A-48 |
| Exam-content decryption authority does not decrypt restricted-category objects | ADR-0022 §4, A-49 |
| Production readiness fails closed when a disqualifying storage capability is absent | PD-037, A-50 |
| Session inventory lists and revokes `SESSION` / `PLATFORM_SESSION` rows; stolen-device response does not require a `DEVICE` entity | `../architecture/04-AUTHENTICATION.md` §5, A-51 |
| Password reset does not disable MFA; SMS OTP is not a primary factor | `../architecture/04-AUTHENTICATION.md` §3, §8, A-52, A-53 |
| Independent rate limits on reset, OTP, invitation, public verification, messaging, exam delivery and export | `../architecture/04-AUTHENTICATION.md` §7, A-54 |
| Redis holds no authorization decision and no database secret; a flushed Redis fails closed | `../architecture/03-TENANCY.md` §11, A-55 |
| A restore does not overwrite a published result or a financial record in place | `../deployment/BACKUP-AND-DR.md` §7, A-56 |

## 10. Review triggers

Revisit this document when: a new domain is implemented, a new provider or port is added, a new
principal type is introduced, an incident occurs, tenancy or authorization changes, the control
plane gains capability, AI features are enabled, the restricted-category modules move from
reserved shape into implementation, a storage class is added or its protections change, or a new
destruction path is introduced anywhere in the system.
