# Security Test Register

Status: Proposed — no test in this register exists yet
Traces to: MASTER_PRODUCT_SPEC.md — TESTING, PLATFORM SECURITY TEST, SECURITY, SECURITY STANDARD,
AI-GENERATED CODE, EXAM/CBT SECURITY, PART 4 SECURITY
Governed by: `TEST_STRATEGY.md`
Sources consolidated: `../security/THREAT-MODEL.md` §9, `../architecture/04-AUTHENTICATION.md` §11,
`../architecture/06-STORAGE.md` §10, `../architecture/12-INTEGRATIONS-AND-PROVIDERS.md` §11,
`../architecture/01-MODULE-BOUNDARIES.md` §10 and §14, ADR-0010, ADR-0011, ADR-0014, ADR-0015, ADR-0022

## 1. Structure

Four parts, in descending order of authority:

| Part | Content |
|---|---|
| §3 | `SEC-001` to `SEC-013`: the thirteen tests the spec names, in the spec's own order |
| §4 to §7 | `SEC-014` onward: obligations added by the threat model and the architecture |
| §8 | `ARC-001` to `ARC-018`: the architecture and fitness-function register |
| §9 | Abuse-case coverage map: every one of A-01 to A-57 against the id that covers it |

§9 is the part to read first when reviewing this register, because it is the only view that makes a gap
visible. A missing test is invisible in a list of tests and obvious in a coverage map.

## 2. Gating

Every row is release-gating. `../security/THREAT-MODEL.md` §9 states it plainly: a release with any of
these failing does not ship. The spec reinforces it from the other direction — progression may not be
approved while an unresolved BLOCKER or CRITICAL problem affects security, tenant isolation, financial
integrity, result integrity, exam confidentiality or data loss.

None of these may be waived by an engineer and none may be waived by an agent
(`../architecture/14-ACCEPTANCE-CRITERIA.md` §7).

## 3. The thirteen the spec names

TESTING lists twelve; PLATFORM SECURITY TEST adds the thirteenth. Kept in the spec's order so the mapping
is checkable by eye, with the register that carries the detailed cases named alongside.

| ID | Spec requirement | Detailed in | Category | Gate |
|---|---|---|---|---|
| SEC-001 | School A cannot access School B | `TENANT_ISOLATION_TEST_REGISTER.md` TEN-001, TEN-002 | TEN | Release |
| SEC-002 | Parent A cannot access another parent's child | `PERMISSION_TEST_REGISTER.md` PRM-019 | PRM | Release |
| SEC-003 | Teacher A cannot edit an unauthorized subject or class | `PERMISSION_TEST_REGISTER.md` PRM-020 | PRM | Release |
| SEC-004 | Consultant cannot access a disabled scope | `PERMISSION_TEST_REGISTER.md` PRM-022, PRM-023 | PRM | Release |
| SEC-005 | Unauthorized users cannot alter results | `PERMISSION_TEST_REGISTER.md` PRM-024, `INTEGRITY_TEST_REGISTER.md` INT-013 | PRM | Release |
| SEC-006 | Published result cannot be silently changed | `INTEGRITY_TEST_REGISTER.md` INT-013, INT-016 | INT | Release |
| SEC-007 | Positions cannot be manually manipulated | `INTEGRITY_TEST_REGISTER.md` INT-001, INT-002 | INT | Release |
| SEC-008 | Exam questions cannot be retrieved before the permitted time | `PERMISSION_TEST_REGISTER.md` PRM-025, `INTEGRITY_TEST_REGISTER.md` INT-091 | PRM | Release |
| SEC-009 | Signed private file URLs expire | SEC-024 below | SEC | Release |
| SEC-010 | Payment webhook cannot double-credit | `INTEGRITY_TEST_REGISTER.md` INT-031 | INT | Release |
| SEC-011 | Query permissions work | `PERMISSION_TEST_REGISTER.md` PRM-026 | PRM | Release |
| SEC-012 | Tagged staff cannot read unrelated conversation history | `PERMISSION_TEST_REGISTER.md` PRM-027, PRM-028 | PRM | Release |
| SEC-013 | A compromised ordinary tenant user does not become a platform administrator | `TENANT_ISOLATION_TEST_REGISTER.md` TEN-028, `PERMISSION_TEST_REGISTER.md` PRM-047 | TEN | Release |

These thirteen ids exist so the spec's list can be verified as a list. Any of them failing is a release
blocker regardless of which register holds the implementation detail, and `ARC-014` asserts all thirteen
resolve to tests that exist and are not skipped.

## 4. Authentication and session

| ID | Obligation | Source | Category | Gate |
|---|---|---|---|---|
| SEC-014 | Passwords are stored with Argon2id; no plaintext or reversible storage anywhere | SECURITY STANDARD, `../architecture/04-AUTHENTICATION.md` §11 | SEC | Release |
| SEC-015 | Login and reset responses reveal no account existence, in body, status or timing | `../architecture/04-AUTHENTICATION.md` §11, A-27 | SEC | Release |
| SEC-016 | Progressive backoff and lockout trigger as configured | SECURITY STANDARD, A-27 | SEC | Release |
| SEC-017 | A reset token is single-use, expiring, and does not disable MFA | `../architecture/04-AUTHENTICATION.md` §11 | SEC | Release |
| SEC-018 | Refresh token reuse revokes the whole family | `../architecture/04-AUTHENTICATION.md` §11 | SEC | Release |
| SEC-019 | Session cookies carry Secure, HttpOnly and SameSite in production configuration | SECURITY STANDARD, `../architecture/04-AUTHENTICATION.md` §11 | SEC | Release |
| SEC-020 | Rate limits are enforced on authentication endpoints | SECURITY STANDARD, `../security/THREAT-MODEL.md` §9 | SEC | Release |
| SEC-021 | An attacker holding a stolen session cannot reach a sensitive operation without step-up | A-17, `PERMISSION_TEST_REGISTER.md` PRM-057 | SEC | Release |
| SEC-061 | A principal can list and revoke their sessions from `SESSION` / `PLATFORM_SESSION` rows (`device_label`, last seen, state); stolen-device response is session revocation plus credential rotation; no `DEVICE` entity is required | `../architecture/04-AUTHENTICATION.md` §5, §11, A-51, `../security/ASSUME-BREACH.md` §8 | SEC | Release |
| SEC-062 | SMS OTP is refused as a primary MFA factor; password reset does not disable MFA; privileged MFA recovery is administrator-assisted, identity-verified and audited | `../architecture/04-AUTHENTICATION.md` §3, §8, A-52, A-53, `../security/ASSUME-BREACH.md` §8 | SEC | Release |
| SEC-063 | WebAuthn / passkey schema is present in V1 on `USER_CREDENTIAL` / `MFA_FACTOR`; the factor may remain V2 | `../architecture/04-AUTHENTICATION.md` §3, `../security/ASSUME-BREACH.md` §8 | SEC | Release |
| SEC-064 | Password reset, OTP / TOTP verify, invitation, public verification, messaging, exam delivery and export/search each have independent rate limits; exhausting one surface does not disable another | `../architecture/04-AUTHENTICATION.md` §7, A-54, `../security/ASSUME-BREACH.md` §9 | SEC | Release |
| SEC-065 | An owner-invitation token is stored only as a keyed digest, is single-use, expiring and revocable, and refuses replay, wrong-recipient and post-revocation use with a non-disclosing response; issuance, acceptance, refusal and revocation produce security events | ADR-0023 §3, ADR-0025 §3, §4, ADR-0020, `../architecture/04-AUTHENTICATION.md` §10 | SEC | Release |
| SEC-066 | The owner-invitation bootstrap is a distinct, purpose-limited context carried by its own cookie; it is invitation-bound, recipient-bound and purpose-bound, expires, is independently revocable, is replaced on reissue, is consumed on acceptance and is rotated across transitions; it is neither a `TenantPrincipal` nor a `PLATFORM_PRINCIPAL` nor a normal `SESSION`, and both the tenant API and the platform API reject a bootstrap credential rather than resolving it to a principal | ADR-0025 §1, §2, §5, `../architecture/04-AUTHENTICATION.md` §2, §5 | SEC | Release |
| SEC-067 | The bootstrap email-verification challenge is separate from the invitation token: CSPRNG-generated, single-use, expiring, stored as a keyed digest and bound to the bootstrap, intended email and flow; invitation-token possession never satisfies it, and replay, substitution, reuse, expired or revoked bootstrap use and enumeration are refused without disclosing account existence | ADR-0025 §4, §7, `../architecture/04-AUTHENTICATION.md` §2, §8 | SEC | Release |
| SEC-068 | The first `PLATFORM_PRINCIPAL` is established only by the operator-only local bootstrap command, never over HTTP: the ceremony creates exactly one principal with a confirmed TOTP factor and Platform Owner authority; it refuses a populated control plane and an already-consumed installation; a failure leaves no principal, factor, role or consumed marker; a tenant user sharing the operator's email gains no platform standing; the secret is never persisted or emitted in plaintext; and two concurrent ceremonies serialise to one winner | ADR-0026 §1-§7, ADR-0016 §1, §3, `../architecture/04-AUTHENTICATION.md` §4 | SEC | Release |

`SEC-015` includes timing deliberately. A uniform response body with a measurably different response time
is still an enumeration oracle, and it is the version that survives code review.

## 5. Storage and uploads

| ID | Obligation | Source | Category | Gate |
|---|---|---|---|---|
| SEC-022 | Every class except `SC-1` denies anonymous read; a direct object URL without a signature returns nothing | ADR-0014, ADR-0022 §5, A-47 | SEC | Release, and CAP via G-03.1 |
| SEC-023 | `SC-1` accepts only validated re-encoded raster images, rejects SVG, rejects unauthenticated writes, and holds nothing else | ADR-0022 §2, A-47 | SEC | Release |
| SEC-024 | A signed URL is refused after its TTL, and refused when its method or target is changed | TESTING, ADR-0014 | SEC | Release, and CAP via G-03.2 |
| SEC-025 | A signed URL for one object grants nothing for another, including by prefix manipulation, and cannot be minted by another tenant's principal | ADR-0014, `../architecture/06-STORAGE.md` §10 | SEC | Release, and CAP via G-03.3 |
| SEC-026 | Minting a URL without permission fails, and guessing a key yields nothing | ADR-0014, A-02 | SEC | Release |
| SEC-027 | A replayed signed URL is refused after access is revoked | A-30 | SEC | Release |
| SEC-028 | Every stored object has a class; an object with no class cannot be written | ADR-0022 §1 | SEC | Release |
| SEC-029 | A write whose derived class does not match the requested destination is refused, and no caller can downgrade a class | ADR-0022 §1, `../architecture/06-STORAGE.md` §10 | SEC | Release |
| SEC-030 | An `SC-3` decrypt authorization cannot decrypt an `SC-4` object | ADR-0022 §4, A-49 | SEC | Release, and CAP via G-02.4 |
| SEC-031 | Key rotation re-wraps data keys without rewriting objects | ADR-0022 §6 | SEC | Release, and CAP via G-02.5 |
| SEC-032 | A production credential cannot delete, overwrite or shorten retention on an `SC-5` or `SC-6` object within its window | ADR-0022 §3, A-48 | CAP | Launch via G-03.5 |
| SEC-033 | Backup credentials are absent from the application runtime environment | ADR-0022 §4, A-24 | SEC | Release, and CAP via G-03.6 |
| SEC-034 | An object in quarantine or marked infected cannot be downloaded by anyone, including its uploader | ADR-0014, `../architecture/06-STORAGE.md` §10 | SEC | Release |
| SEC-035 | Extension, MIME and magic-byte disagreement is rejected, and a polyglot file is refused | ADR-0014, A-19 | SEC | Release |
| SEC-036 | An uploaded SVG cannot be served in a way that executes script | ADR-0014, A-19, A-47 | SEC | Release |
| SEC-037 | User content is served with attachment disposition, nosniff, and from an isolated origin | `../architecture/06-STORAGE.md` §10, A-19 | SEC | Release |
| SEC-038 | Oversized and over-quota uploads are refused | `../architecture/06-STORAGE.md` §10 | SEC | Release |
| SEC-039 | Exam asset URLs use the short TTL, are single-purpose, and are issued only for a question already authorized for that attempt | ADR-0011, ADR-0014, A-02 | SEC | Release |
| SEC-040 | Sensitive downloads and bulk exports produce audit events | ADR-0014, `../architecture/10-AUDIT.md` §10 | SEC | Release |
| SEC-041 | Lifecycle expiry and the orphan reaper skip objects under an active hold, and tenant purge is refused while a hold exists | ADR-0021 §3, ADR-0022 §7 | SEC | Release |

## 6. Document parsing isolation

The parser is the only component that processes attacker-supplied structured files, so it is the one place
where a sandbox is a security control rather than a precaution.

| ID | Obligation | Source | Category | Gate |
|---|---|---|---|---|
| SEC-042 | The document worker cannot reach the network, asserted by test rather than by configuration review | ADR-0015, A-29 | SEC | Release |
| SEC-043 | The worker environment contains no payment, notification or provider credentials | ADR-0015 | SEC | Release |
| SEC-044 | A DOCX carrying an XXE payload does not resolve the entity | ADR-0015, A-29 | SEC | Release |
| SEC-045 | A decompression bomb fails within its resource cap and affects no other queue | ADR-0015 | SEC | Release |
| SEC-046 | A macro-bearing document parses without executing anything | ADR-0015, PART 4 SECURITY | SEC | Release |
| SEC-047 | Temporary files are absent after both the success and the failure path | ADR-0015, ADR-0014 | SEC | Release |
| SEC-048 | Sanitization rejects hostile MathML constructs, tested against a corpus of malicious samples | ADR-0010 | SEC | Release |

`SEC-042` says "by test, not by configuration review" because ADR-0015 says so, and the distinction is the
whole point. A network policy that is correct in the deployment manifest and absent in the test
environment is a control nobody has ever exercised.

## 7. Providers, webhooks and outbound requests

| ID | Obligation | Source | Category | Gate |
|---|---|---|---|---|
| SEC-049 | An invalid or absent webhook signature is rejected, verified over the raw body | `../architecture/12-INTEGRATIONS-AND-PROVIDERS.md` §11, A-11 | SEC | Release |
| SEC-050 | A stale timestamp is rejected | `../architecture/12-INTEGRATIONS-AND-PROVIDERS.md` §11, A-11 | SEC | Release |
| SEC-051 | Private, loopback, link-local and cloud-metadata addresses are refused, including after redirect and under DNS rebinding | `../architecture/12-INTEGRATIONS-AND-PROVIDERS.md` §11, A-20 | SEC | Release |
| SEC-052 | A slow provider trips the circuit breaker rather than exhausting workers | `../architecture/12-INTEGRATIONS-AND-PROVIDERS.md` §11 | SEC | Release |
| SEC-053 | School fee credentials and platform subscription credentials never interchange | `../architecture/12-INTEGRATIONS-AND-PROVIDERS.md` §11 | SEC | Release |
| SEC-054 | Missing provider configuration fails loudly and visibly, never silently succeeds | `../architecture/12-INTEGRATIONS-AND-PROVIDERS.md` §11 | SEC | Release |
| SEC-055 | No secret or sensitive payload content appears in integration logs | `../architecture/12-INTEGRATIONS-AND-PROVIDERS.md` §11 | SEC | Release |
| SEC-056 | Every adapter for a port passes the identical behavioural contract suite | `../architecture/12-INTEGRATIONS-AND-PROVIDERS.md` §11 | SEC | Release |
| SEC-057 | Switching adapters requires no domain migration and preserves historical references | `../architecture/12-INTEGRATIONS-AND-PROVIDERS.md` §11 | SEC | Release |
| SEC-058 | Per-school SMS cost cap and rate limit suppress and surface rather than silently sending | A-28, `../architecture/08-NOTIFICATIONS.md` §10 | SEC | Release |
| SEC-059 | External channel payloads contain no sensitive body content | `../architecture/08-NOTIFICATIONS.md` §10 | SEC | Release |
| SEC-060 | Security headers, CSP and HSTS are present in the production configuration | SECURITY STANDARD, `../security/THREAT-MODEL.md` §7 | SEC | Release |
| SEC-069 | An outbound WhatsApp message is sent only through the vendor-neutral `WhatsAppProvider` port, with no vendor SDK or provider name in `platform_core/` or `domains/`; with no provider configured the default reports `UNCONFIGURED` and never `SUBMITTED`, `PROVIDER_ACCEPTED` or `DELIVERED`; a provider's result is surfaced unchanged and honestly, so a submission is never recorded as a delivery; and the click-to-share path is a client navigation that the server does not record as a delivery | ADR-0027 §1-§4, `../architecture/08-NOTIFICATIONS.md` §4, `../architecture/12-INTEGRATIONS-AND-PROVIDERS.md` §4 | SEC | Release |

## 8. Architecture register

Structural rules, asserted by static analysis over the whole codebase rather than by exercising a
request. `../architecture/01-MODULE-BOUNDARIES.md` §10 states the principle: rules that are not tested
are decoration.

| ID | Obligation | Source | Gate |
|---|---|---|---|
| ARC-001 | Import boundary rules R1 to R7 hold, by static analysis of the import graph | `../architecture/01-MODULE-BOUNDARIES.md` §10 | Merge |
| ARC-002 | The module dependency graph is acyclic, rule R8 | `../architecture/01-MODULE-BOUNDARIES.md` §10 | Merge |
| ARC-003 | No vendor identifier appears in `domains/` or `platform_core/`, rule R9 | `../architecture/01-MODULE-BOUNDARIES.md` §10, `../architecture/12-INTEGRATIONS-AND-PROVIDERS.md` §11 | Merge |
| ARC-004 | No domain imports an adapter | `../architecture/12-INTEGRATIONS-AND-PROVIDERS.md` §11 | Merge |
| ARC-005 | No import reaches past `services` into another domain | `../architecture/01-MODULE-BOUNDARIES.md` §10 | Merge |
| ARC-006 | No `.objects`, `atomic` or model import appears inside `api/` | `../architecture/01-MODULE-BOUNDARIES.md` §10 | Merge |
| ARC-007 | Every domain has models, migrations, services, policies, permissions and tests | QUALITY, `../architecture/01-MODULE-BOUNDARIES.md` §10 | Merge |
| ARC-008 | Forbidden academic literals — Nigerian class names, phase names, grade-boundary constants — are absent from `domains/` | CORE PRODUCT PRINCIPLE, `../architecture/01-MODULE-BOUNDARIES.md` §10 | Merge |
| ARC-009 | The literal product name is absent from business logic | PRODUCT NAMING RULE, `../architecture/01-MODULE-BOUNDARIES.md` §10 | Merge |
| ARC-010 | No float arithmetic touches a monetary field | ADR-0005, `../architecture/01-MODULE-BOUNDARIES.md` §10 | Merge |
| ARC-011 | Only TEN-004 and TEN-005 manipulate the RLS toggle | `TEST_STRATEGY.md` §9 | Merge |
| ARC-012 | The parameterization of TEN-001 and TEN-002 covers the complete resource registry | ADR-0003, `TENANT_ISOLATION_TEST_REGISTER.md` §8 | Merge |
| ARC-013 | The parameterization of the authorization matrix covers the complete product of endpoints and role templates | `PERMISSION_TEST_REGISTER.md` §10 | Merge |
| ARC-014 | Every id in these registers resolves to a test that exists and is not skipped | `TEST_STRATEGY.md` §12 | Merge |
| ARC-015 | Every test under `tests/security/`, `tests/tenancy/`, `tests/authorization/` and `tests/integrity/` carries a register id | `TEST_STRATEGY.md` §12 | Merge |
| ARC-016 | Every ADR verification bullet, every architecture "Testing obligations" row, and every `../security/THREAT-MODEL.md` §9 row maps to at least one register id | `TEST_STRATEGY.md` §12 | Merge |
| ARC-017 | The identity planes are separate in the schema: no column on `USER` carries platform status, no foreign key relates `USER` and `PLATFORM_PRINCIPAL` in either direction, and `PLATFORM_ROLE_ASSIGNMENT` has no path to `SCHOOL_MEMBERSHIP`. Asserted by inspecting the migration-built schema, so a hand-written migration cannot introduce one | ADR-0016 §1, `../database/ERD.md` §1.1, C-16 resolution, `PRM-070`, `PRM-073` | Merge |
| ARC-018 | The permission namespaces are disjoint and constrained: `PERMISSION` carries a check excluding the `platform.` prefix, `PLATFORM_PERMISSION` carries a check requiring it, and no tenant role template row references a `platform.*` codename | ADR-0016 §2, `../security/PERMISSION-MATRIX.md` §14, `PRM-048`, `PRM-071` | Merge |

`ARC-014` to `ARC-016` are the register's self-defence. Without them this directory becomes a description
of tests that used to exist, which is worse than no register at all because it produces confidence
without coverage.

`ARC-017` and `ARC-018` exist because of what resolving `C-16` revealed. The plane boundary had been stated
in three documents and contradicted by a fourth for as long as the ERD existed, and no automated check
could have noticed, because the check would have had nothing to run against. Once migrations exist these two
assert the boundary against the built schema at merge time. They are deliberately static rather than
behavioural: their counterparts `PRM-070` to `PRM-073` prove the current code path is correct, while these
prove the wrong path is not expressible. ADR-0016's Alternatives table chose separate types precisely to
make the boundary "a type error rather than a logic error", and a static check is what turns that intent
into enforcement.

## 9. Abuse-case coverage

Every abuse case in `../security/THREAT-MODEL.md` §9 against the obligation that covers it. A blank
right-hand column is a gap and blocks sign-off.

| Abuse case | Covered by |
|---|---|
| A-01 Student reads upcoming questions via dev tools | INT-091, PRM-025 |
| A-02 Student guesses an exam asset URL | SEC-026, SEC-039 |
| A-03 Student changes the clock to extend an attempt | INT-092 |
| A-04 Student sets their own score | PRM-021 |
| A-05 Teacher edits a published result quietly | INT-013, INT-016 |
| A-06 Teacher writes directly to overall position | INT-001, INT-002 |
| A-07 Teacher enters scores for a class they do not teach | PRM-020 |
| A-08 Guardian enumerates student ids | PRM-005, PRM-019 |
| A-09 Guardian claims payment from a browser screen | INT-031, INT-032 |
| A-10 Fraudster replays a payment webhook | INT-031 |
| A-11 Fraudster forges a webhook body | SEC-049, SEC-050, TEN-024 |
| A-12 Tagged staff member reads the whole thread | PRM-027, PRM-028 |
| A-13 Consultant reads outside scope | PRM-022, PRM-023 |
| A-14 Departing staff bulk-exports students | PRM-029, TEN-014 |
| A-15 Bursar deletes an embarrassing expense | INT-030, INT-061 |
| A-16 Administrator self-grants owner permissions | PRM-015 |
| A-17 Stolen session used to publish results | SEC-021, PRM-057 |
| A-18 Platform engineer browses safeguarding notes | PRM-051, PRM-052, TEN-029 |
| A-19 Polyglot upload runs as HTML | SEC-035, SEC-036, SEC-037 |
| A-20 Verify-link feature hits cloud metadata | SEC-051 |
| A-21 Concurrent conflicting score submissions | INT-007 |
| A-22 Publication runs twice | INT-018 |
| A-23 Database access used to edit audit history | INT-040, INT-041 |
| A-24 Ransomware deletes production backups | SEC-032, SEC-033 |
| A-25 Suspension withholds a published result | INT-113, PRM-065 |
| A-26 Coding agent disables a failing isolation test | `CI_GATES.md` §5, ARC-014, ARC-015 |
| A-27 Account enumeration via login or reset | SEC-015, SEC-016 |
| A-28 SMS flooding runs up a school's bill | SEC-058 |
| A-29 Import used to exfiltrate via remote reference | SEC-042, SEC-044 |
| A-30 Signed URL replayed after revocation | SEC-027 |
| A-31 Staff member named in a concern reads it | PRM-040, PRM-041 |
| A-32 Exceptional access used out of curiosity | PRM-032, PRM-043, INT-080 |
| A-33 Routine access makes alerts background noise | PRM-035 |
| A-34 Guardian under investigation requests erasure | INT-072, INT-073 |
| A-35 Erasure destroys a disputed record | INT-061, INT-062 |
| A-36 Restricted subject surfaces via export or search | INT-062, PRM-042 |
| A-37 Tombstoning used to launder a record | INT-066, INT-069 |
| A-38 Owner correlates across two schools | TEN-031 |
| A-39 Safeguarding content written into a general field | PRM-045 |
| A-40 Bursar erases the disputed guardian account | INT-071, INT-073 |
| A-41 Destruction attempted via a non-tombstoning path | INT-074, INT-075 |
| A-42 Hold released by its creator | INT-076 |
| A-43 Clinical access blocked by an SMS outage | INT-082 |
| A-44 Dashboard shows an undelivered alert as sent | INT-083, INT-084 |
| A-45 Alert muted, digested or cost-capped away | INT-085, INT-086 |
| A-46 Class A grant never reviewed | INT-087 |
| A-47 SVG logo yields stored XSS on a public URL | SEC-023, SEC-036 |
| A-48 Compromised credential deletes audit evidence | SEC-032, INT-040 |
| A-49 Restricted attachment read via the exam key path | SEC-030 |
| A-50 Launch onto infrastructure that cannot enforce the controls | `../deployment/PRODUCTION-READINESS.md` §9 |
| A-51 Stolen device or phished session used after inventory should have allowed revoke | SEC-061, PRM-059, SEC-021 |
| A-52 Password reset used to disable MFA | SEC-017, SEC-062 |
| A-53 SIM swap used as the second factor | SEC-062 |
| A-54 Bot exhausts one auth or invitation surface to disable another | SEC-016, SEC-020, SEC-064 |
| A-55 Compromised Redis used as an authorization oracle or to mint a cross-tenant session | TEN-018, TEN-037 |
| A-56 Restore used to silently overwrite a published result or financial record | INT-117 |
| A-57 Unpinned dependency or committed secret used to subvert the pipeline | `CI_GATES.md` §2, CFG-002, SEC-SCAN |

Three rows resolve to something other than a behavioural test id, and each is honest about why. A-26 is
an attack on the suite itself, so a test cannot defend against it — it carries `ARC-014` and `ARC-015`
alongside `CI_GATES.md` §5, because the traceability checks are the closest thing to an automated defence
and the pipeline controls are the rest. A-50 is an attack on the deployment decision, so it is gated by
the readiness verdict and carries no test id at all. A-57 is an attack on the pipeline and supply chain,
so it is gated by `CFG-002`, `SEC-SCAN` and `CI_GATES.md` §2. Inventing a register row that pretends a
behavioural test can refuse a missing pin would be the kind of false coverage `ARC-016` exists to prevent.

A-50 and A-57 are therefore the rows in this table with an empty id column by design. §9's own rule — "a
blank right-hand column is a gap and blocks sign-off" — would read them as gaps, so the exemption is
named here and enumerated in the coverage check that enforces the rule (`OBL-002` in `tools/ci/`). A new
document-only row fails that check until it is declared the same way, which is the point: the exemption
is a decision someone records, not a habit that spreads.

## 10. Capability obligations

The gates in `../deployment/PRODUCTION-READINESS.md` are the `CAP` category of `TEST_STRATEGY.md` §3.
They are not restated here. Rows above that carry "and CAP via G-nn.n" have a paired obligation: the
application-level assertion runs in CI, and the infrastructure-level assertion runs against a provisioned
environment. The first can pass on infrastructure where the second fails, which is exactly why both exist.

## 11. Not covered by any test

Recorded so that absence is deliberate rather than accidental.

| Obligation | Why no automated test | Where it lives |
|---|---|---|
| Independent security testing | Self-administered testing is not independent | PD-028, G-06.5 |
| Restore rehearsal | Requires real backup media and a real restore target | `TEST_STRATEGY.md` §10, `../deployment/BACKUP-AND-DR.md` §7 |
| DAST against a running environment | Needs a deployed application; runs post-staging | `../deployment/DEPLOYMENT-ARCHITECTURE.md` §7 |
| Human review of AI-generated code | The control is a person | AI-GENERATED CODE, `CI_GATES.md` §6 |
| The claim that the platform is secure | Not a testable proposition | SECURITY STANDARD: never describe the application as unhackable |
