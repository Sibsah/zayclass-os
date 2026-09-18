# 04 — Authentication Architecture

Status: Proposed
Traces to: MASTER_PRODUCT_SPEC.md — SECURITY, SECURITY STANDARD, IDENTITY AND ROLES, PLATFORM SUPPORT

## 1. Requirement

Mandatory items from SECURITY: secure authentication, Argon2 or appropriate strong password
hashing, MFA architecture, passkey/WebAuthn-ready architecture, secure password reset, login
throttling, rate limiting, session/device management, step-up authentication architecture,
protected platform administration.

From SECURITY STANDARD: MFA for privileged users, strong password hashing, session controls,
step-up auth for dangerous operations.

Authentication answers "who is this?" only. It never answers "what may they do?" or "whose
data is this?" — those are `05-AUTHORIZATION.md` and `03-TENANCY.md`.

## 2. Principal model

```mermaid
graph TB
    U["User — global identity"]
    U --> M1["SchoolMembership: School A, staff"]
    U --> M2["SchoolMembership: School B, guardian"]
    U --> PP["PlatformPrincipal — separate type"]

    M1 --> R1["Role assignments, scoped"]
    M2 --> R2["Role assignments, scoped"]
    PP --> PR["Platform permissions only"]

    PP -.->|"grants no tenant data access by default"| M1
```

`User` is global; a person has one credential set regardless of how many schools they touch
(`03-TENANCY.md` §7). Tenant association and all authority live in `SchoolMembership`.

`PlatformPrincipal` is a **distinct principal type**, not a boolean on a tenant user and not
a role inside a school. No tenant-level operation can create or elevate to it. This is the
structural guarantee behind "A compromised ordinary tenant user must not automatically become
a platform administrator" (PLATFORM SECURITY TEST).

Students and guardians are users with memberships of type `student` and `guardian`. Young
students may have restricted credential options; a school may operate student accounts with
administrator-issued credentials and no self-service email reset, which is a configuration
property because it varies by school and by student age.

An invited first owner who holds no membership is neither a `TenantPrincipal` nor a
`PlatformPrincipal`, and is not represented by faking either. ADR-0025 defines a separate
`OwnerInvitationBootstrap` context for that pre-membership state: a purpose-limited, server-side,
invitation-bound and recipient-bound record with its own cookie, which carries no tenant or
platform permission, is never resolved by the policy layer, and is rejected by both the tenant
and the platform API. It exists only to complete the assertions of ADR-0023 §1 event 2, and it is
consumed by the atomic acceptance that creates the `SCHOOL_MEMBERSHIP` and the owner
`ROLE_ASSIGNMENT`. Owner authority is still ordinary tenant authorization (ADR-0013; ADR-0023 §4);
the bootstrap adds no principal and no parallel authority path.

## 3. Credentials

| Factor | Status | Notes |
|---|---|---|
| Password | V1 | Argon2id with tuned parameters; per-password salt; rehash on parameter change at next login |
| TOTP | V1 | RFC 6238; encrypted secret at rest; QR enrollment; drift window bounded |
| Recovery codes | V1 | Single-use, hashed at rest, regenerable, count shown to user |
| WebAuthn / passkey | V2, schema present in V1 | Credential table, challenge flow and attestation storage designed now so adding it is not a migration of the identity core |
| SMS OTP | Not a primary factor | SIM-swap and delivery reliability make it unsuitable as the sole second factor; may exist as a fallback with explicitly recorded weaker assurance |

Password policy: length-first with a generous minimum, breached-password rejection via a
local k-anonymity check, no forced rotation without cause, no composition rules that push
users toward predictable substitutions. This follows current guidance rather than legacy
complexity theatre.

"Argon2 or appropriate strong password hashing" (SECURITY) is satisfied by Argon2id as the
default hasher, with the previous hasher retained only long enough to transparently upgrade
existing hashes at login.

## 4. MFA policy

| Principal class | MFA |
|---|---|
| Platform principal | Mandatory, always. No exception path. |
| School owner, director, administrator, principal, bursar, HR | Mandatory by default; school may not disable for financial or result-publishing roles |
| Teacher, other staff | Configurable per school; strongly recommended; required to hold any sensitive permission |
| Guardian | Optional, encouraged |
| Student | Off by default; age-inappropriate friction |

Any principal holding a permission flagged `is_sensitive` in the registry must have MFA
enrolled. The check runs at permission-grant time and at use time. Granting a sensitive
permission to a principal without MFA is refused rather than silently allowed
(SECURITY STANDARD: "MFA for privileged users").

## 5. Sessions and devices

Design:

- Server-side session records, so revocation is real. A stateless token that cannot be
  revoked is unacceptable for a system holding children's records.
- Session cookie: `Secure`, `HttpOnly`, `SameSite=Lax`, host-scoped, rotated on
  authentication and on privilege change.
- Absolute and idle expiry, both configurable; shorter defaults for privileged principals.
- Session inventory per user, derived from `SESSION` / `PLATFORM_SESSION` rows: label
  (`device_label`), first seen, last seen, coarse location hint, current session state.
  There is no separate physical `DEVICE` entity in `../database/ERD.md` §1. Device metadata
  lives on the session. Users can list and revoke their own sessions; administrators can
  revoke sessions within their school subject to permission (SECURITY: "Session/device
  management"). Stolen-device response is session revocation plus credential rotation, not
  hardware inventory.
- WebAuthn authenticators are credentials (`USER_CREDENTIAL` / `MFA_FACTOR` kind `webauthn`),
  not sessions and not device rows. Schema is present in V1; the factor is V2.
- Password change, MFA change or role change invalidates other sessions.
- Concurrent session limits per principal class, configurable.

The owner-invitation bootstrap of ADR-0025 is a session-like context but not a `SESSION`: its
record is bound to one pending invitation, one intended recipient and one purpose, it expires on
the invitation's schedule, it is revoked when the invitation is revoked or superseded, it is
rotated across assurance transitions, it is protected against fixation and CSRF, and it is
consumed by the acceptance transaction. It never resolves to a principal on either plane.

API clients: future native applications use short-lived access tokens with rotating refresh
tokens bound to a session row, so the same revocation surface covers them. Refresh token
reuse is treated as compromise and revokes the family.

## 6. Step-up authentication

Certain operations require recent proof of identity even inside a valid session
(SECURITY STANDARD: "Step-up auth for dangerous operations").

Required for:

- Publishing results, and authorizing a result amendment
- Approving or paying an expense above the school's configured threshold
- Changing bank or payout configuration
- Changing another user's role or permissions
- Bulk export of student, staff or financial records
- Disabling MFA for another user
- Platform support access grant activation and impersonation
- Tenant suspension, cancellation or purge
- Reading a restricted health or safeguarding record

Mechanism: the session records `step_up_at`. Operations declare a maximum step-up age. If
exceeded, the API returns a challenge and the operation is retried after re-authentication.
Step-up uses the strongest factor the principal has enrolled. Step-up events are audited
with the operation they authorized.

## 7. Throttling and abuse control

| Surface | Control |
|---|---|
| Login | Per-account and per-IP progressive backoff; account lock with self-service unlock via verified channel; a deliberately uniform response so the endpoint does not enumerate valid usernames |
| Password reset request | Rate limited; identical response whether or not the account exists |
| MFA verification | Strict attempt cap per challenge, then challenge invalidation |
| Recovery code use | Single-use enforced at the database; all codes invalidated after a full-set regeneration |
| Token refresh | Reuse detection revokes the token family |
| CBT delivery endpoints | Per-attempt rate limits, because abnormal request rates on exam delivery indicate scripted extraction |
| Webhook ingress | Signature verification before parsing, plus per-provider rate limit |
| General API | Per-principal and per-IP limits, with tighter limits on export and search |

Throttle counters live in Redis with tenant-prefixed keys.

## 8. Password reset and account recovery

- Reset tokens: single-use, short-lived, hashed at rest, bound to the user and invalidated by
  any credential change.
- Response to a reset request is identical regardless of account existence.
- Completing a reset revokes all other sessions and notifies the account's verified channels.
- MFA is not bypassed by a password reset. Losing a second factor requires recovery codes or
  an administrator-assisted, audited process with identity verification. A reset flow that
  silently disables MFA would make MFA decorative.
- For students without personal email, a school administrator with the appropriate permission
  can issue a one-time credential. This is audited and visible, because it is a legitimate
  path to acting as another person and must not be quiet.

## 9. Platform administration protection

"Protected platform administration" (SECURITY). Controls:

- Separate URL namespace and separate session cookie from the tenant plane.
- Mandatory MFA, no exceptions.
- Optional IP allow-listing for platform authentication, configurable per deployment.
- Shorter session lifetimes and lower step-up age thresholds.
- No self-service registration; platform principals are provisioned by an existing platform
  administrator, and the action is audited. The *first* platform principal is the one case an
  existing administrator cannot perform, so it is established by the operator-only local bootstrap
  command described in `../decisions/ADR-0026-first-platform-principal-bootstrap.md`: run on the
  application host, never over HTTP, once, and permanently consumed afterwards.
- Impersonation requires a live support grant and is visibly indicated in the tenant UI while
  active (PLATFORM SUPPORT).

## 10. Authentication events and audit

Every authentication-relevant event is audited (AUDIT LOGGING: "Login/security events"):
success, failure with reason class, lockout, MFA enrollment, MFA removal, recovery code use,
password change, reset request and completion, session creation and revocation, device
addition, step-up success and failure, impersonation start and end.

Audit records carry actor, tenant where applicable, IP, user agent, and outcome. Credentials,
tokens, TOTP secrets and recovery codes never appear in logs or audit payloads.

The owner-invitation bootstrap of ADR-0025 adds its own events to the same obligation: bootstrap
open, email-challenge issue and completion, refusal (including recipient-binding mismatch),
acceptance, expiry and revocation. The invitation secret and the email-verification challenge are
never written to a log or an audit payload. The events are emitted through the audit/security
surface; the durable append-only sink remains PENDING (SEC-065), so emission is required without
any claim that durable storage yet exists.

## 11. Testing obligations

| Test | Asserts |
|---|---|
| Hashing | Passwords stored with Argon2id; no plaintext or reversible storage anywhere |
| Enumeration | Login and reset responses do not reveal account existence |
| Throttling | Progressive backoff and lockout trigger as configured |
| MFA enforcement | Sensitive permission cannot be exercised, or granted, without enrolled MFA |
| Step-up | Each listed operation is refused without fresh step-up |
| Session revocation | Revoked session cannot be reused; credential change invalidates others |
| Reset safety | Token single-use, expiring, and does not disable MFA |
| Platform separation | Tenant session cannot authenticate to the platform plane, and vice versa |
| Escalation | No tenant-level action can create or elevate to a platform principal |
| Cookie flags | Secure, HttpOnly, SameSite present in production configuration |
| Token rotation | Refresh reuse revokes the family |
| Impersonation | Requires a live grant, is visibly indicated, and is fully audited |
| Bootstrap isolation | A bootstrap credential is not a tenant or platform principal; both planes reject it, and it confers no tenant or platform authority |
| Bootstrap email control | The email-verification challenge is separate from the invitation token, single-use, expiring and non-disclosing, and invitation possession never satisfies it |
| Bootstrap acceptance | Owner authority appears only when the whole acceptance transaction commits; a partial failure leaves no membership and no owner role assignment |
