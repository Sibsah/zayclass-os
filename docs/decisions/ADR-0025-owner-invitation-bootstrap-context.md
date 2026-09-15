# ADR-0025 — Owner-invitation bootstrap context for the pre-membership first owner

Status: Accepted — founder sign-off 2026-09-15
Date: 2026-09-15
Decides: D2 — how an invited first owner authenticates and proves identity control before any
`SCHOOL_MEMBERSHIP` exists
Clarifies: ADR-0023 §1 event 2 and §3 (the intended-owner authentication and invitation-verification
step), making the surface it runs on explicit
Reaffirms: ADR-0013 (permission registry and policy objects, never role-name checks); ADR-0016
(separate control-plane identity and permission namespace); ADR-0023 (provisioning and activation codes
create no tenant authority); ADR-0024 (owner authority is ordinary tenant authorization)
Relates to: PD-011 and PD-033 (owner visibility and boundary), PD-040 (provisioning lifecycle), PD-041
to PD-045 (School Activation Codes), PD-052 (record and verify are separate authorities)
Traces to: MASTER_PRODUCT_SPEC.md — SCHOOL OWNER, OWNER, IDENTITY AND ROLES, PLATFORM/PROGRAMMER
DASHBOARD, CRITICAL SECURITY PRINCIPLE, SECURITY STANDARD, AUDIT LOGGING
Companion to: `../architecture/04-AUTHENTICATION.md` §2, §5, §7 and §10, `../architecture/05-AUTHORIZATION.md`
§8, `../database/ERD.md` §1 and §1.2, `../testing/APPLICABILITY.md` §6

## Context

ADR-0023 §1 separates the arrival of a school's first owner into four trust events and states that event
2 — intended-owner authentication and invitation verification — happens "on the tenant authentication
surface", while event 3 establishes authority through the ordinary tenant path. ADR-0023 fixes the
separation but does not name the surface event 2 runs on, and a read-only design pass over the existing
identity primitives found that no such surface is reachable today:

- Ordinary tenant login requires a `school_id` and an active `SCHOOL_MEMBERSHIP`
  (`platform_core/identity/authentication.py`). A recipient who holds an invitation but no membership has
  no membership to present.
- Tenant resolution refuses a school that is not among the caller's memberships
  (`platform_core/tenancy/resolution.py`), and the tenant principal builder refuses a session with no
  membership (`platform_core/authorization/security_context.py`).
- The platform plane is a separate principal type by ADR-0016 and is never a route for a tenant
  recipient.

So event 2 has no authenticated state to advance from. Left unstated, the two shortest implementations
are both wrong. The first is to relax the tenant path so a `SCHOOL_MEMBERSHIP` row — or an empty-permission
`TenantPrincipal` — exists before the human has proven anything, which puts an unverified identity into
the tenant authorization model and invites a later "just activate it" convenience. The second is to treat
possession of the invitation secret as proof of identity, which collapses the invitation token, the
email-control assertion and authentication into one bearer credential.

This ADR records the missing decision: a dedicated, short-lived **owner-invitation bootstrap context**
that runs event 2, distinct from every principal type in the authorization model. It clarifies ADR-0023
and adds no parallel authority path; it does not supersede or amend ADR-0023, ADR-0013 or ADR-0016, and it
does not make anything run. The bootstrap session, the email-verification challenge, the email port and
their tests are Prompt 8 work.

## Decision

### 1. Event 2 runs on a dedicated bootstrap context, not on the tenant or platform plane

The pre-membership recipient is authenticated into an `OwnerInvitationBootstrap` context. It is a distinct
type with its own service boundary, not a mode of `TenantPrincipal` and not a `PLATFORM_PRINCIPAL`. It is
created only by presenting a valid invitation secret belonging to a pending invitation, and it exists only
to carry the recipient through the remaining event-2 assertions and into an explicit acceptance.

The bootstrap context is **not**: a `TenantPrincipal`; a `PLATFORM_PRINCIPAL`; a `SCHOOL_MEMBERSHIP`; a
`ROLE_ASSIGNMENT`; the owner role; a normal tenant `Session`; or any permission-bearing authority. It
carries no tenant permission and no platform permission, and the policy layer never resolves it as an
authorized principal. It must not be implemented by constructing an empty-permission `TenantPrincipal`
and pushing it through the ordinary authorization path: that would place an unverified identity inside
the authorization model this ADR keeps it outside of.

### 2. Four trust assertions, none sufficient alone

The bootstrap flow carries four distinct assertions. Each has its own evidence, and no one of them
establishes owner authority:

| Assertion | Evidence | What it does not prove |
|---|---|---|
| Control-plane verification | A `PLATFORM_PRINCIPAL` holding `platform.provision_tenant` provisioned the school and bound a pending intended-owner invitation (ADR-0023 §2) | That the recipient controls the bound identifier or is the intended human |
| Invitation-token possession | The browser presents the invitation secret, compared as a keyed digest | Identity, email control, or that the bearer is the intended recipient |
| Email verification | The recipient completes a separate challenge delivered to the bound address | That the account holder is authorized as owner |
| Authentication | The recipient authenticates the bound account's credentials, with MFA and fresh step-up where required | Owner authority, which arises only from the committed acceptance transaction |

Owner authority is established by the complete, accepted bootstrap/acceptance transaction in §7, and by
nothing less. Any implementation that lets one assertion stand in for another — possession counting as
email control, or a created `User` row counting as authority — is contrary to this ADR.

### 3. The invitation token is a transition secret, not a verification

The prefix in an invitation link is the invitation secret of ADR-0023 §3. Possessing it proves only that
the browser holds the secret. It is not authentication, it is not email verification, and it is not
authority. Successful delivery of an invitation does not mean the address was verified; it means only
that a message was submitted to a provider (§11). The email-verification assertion is a separate challenge
(§4) precisely so the two are never conflated.

### 4. Email verification is a separate, single-use challenge

Control of the invited email address is proven by a dedicated challenge, distinct from the invitation
token and distinct from password reset:

- The challenge token is CSPRNG-generated, single-use, expiring, and stored only as a secure keyed digest
  and never in plaintext at rest, compared in constant time and never logged — the pattern ADR-0023 §3
  already requires of the invitation itself.
- It is bound to the bootstrap, the intended email and the flow/purpose it serves, so a token minted for
  one bootstrap cannot satisfy another, and an invitation token can never satisfy it.
- Replay, substitution, reuse, attempts against an expired or revoked bootstrap, and attempts to reuse a
  consumed challenge are all refused. Refusal is non-disclosing: it does not reveal whether the
  bootstrap, invitation, account or address exists.
- The response and timing are uniform, so the challenge is not an account-enumeration oracle.

### 5. The bootstrap session is short-lived, bound and revocable

The bootstrap context is carried by its own server-side record and its own cookie, separate from the
tenant `Session` cookie and the platform cookie:

- `HttpOnly`, `Secure`, `SameSite` appropriate to a browser-mutating flow; distinct cookie name.
- Short absolute and idle expiry; invalidated when the invitation expires, is revoked or is superseded,
  and consumed when acceptance commits (§7).
- Bound to the invitation, the intended recipient binding, and the purpose of completing the bootstrap;
  rotated across assurance transitions (for example after email verification and after step-up), and
  protected against session fixation.
- Independently revocable (revoking the invitation revokes live bootstraps for it), and a credential or
  binding change invalidates it.
- Browser-mutating bootstrap requests require CSRF protection, and the surfaces that mint or consume
  bootstrap secrets are rate-limited (§12).
- Bootstrap secrets and challenge tokens never appear in logs, audit payloads, analytics or error
  messages.
- **Both the tenant API and the platform API reject a bootstrap credential.** A bootstrap cookie is not a
  tenant session and not a platform session; a request bearing it to either plane is refused rather than
  resolved to a principal.

### 6. Existing-user flow

When the intended recipient already has a `User`:

1. present the invitation secret and open a bootstrap;
2. authenticate the existing account's credentials inside the bootstrap;
3. verify that the authenticated identity matches the invitation's recipient binding; a mismatch is
   refused without disclosure and is a security event;
4. satisfy MFA and fresh step-up for the owner sensitivity (§10);
5. complete the separate email-verification challenge (§4);
6. explicitly accept the ownership;
7. commit the acceptance transaction atomically (§7);
8. only then is ordinary tenant authentication available.

No tenant authority exists at any step before the acceptance commits.

### 7. New-user flow is required, and account creation confers nothing

A first owner commonly has no ZayClass account. The new-user flow is therefore required, not an edge case:

1. present the invitation secret and open a bootstrap;
2. independently prove control of the invited email through the separate challenge (§4) — the invitation
   token does not count, and account creation by possession of the secret is forbidden;
3. establish the `User` account and credentials under the project password policy and hashers;
4. establish MFA (§10);
5. explicitly accept the ownership;
6. commit the acceptance transaction atomically;
7. only then is ordinary tenant authentication available.

The created `User` row confers no tenant authority, no platform standing, and no membership. Identity
binding happens only after email control is verified. The invitation token is never treated as email
verification, and no usable authority exists merely because a `User` row was created.

### 8. Acceptance is one atomic transaction

Acceptance commits only when all of the following hold together, and the whole set is one transaction:

- the bootstrap is valid, unexpired, unrevoked and unconsumed;
- the invitation is valid, pending, and bound to this school and this recipient;
- the recipient identity matches the binding;
- email verification is complete;
- authentication assurance is met, with MFA and fresh step-up where the owner role requires it;
- the `SCHOOL_MEMBERSHIP` is established active;
- the owner `ROLE_ASSIGNMENT` — the school-owner role bundle resolved to registered permission codenames
  (ADR-0013; ADR-0023 §4) — is established;
- the invitation is accepted/consumed and the bootstrap is consumed.

Two concurrent acceptances cannot both succeed. If any element fails, the transaction rolls back and
leaves no partial owner authority: no active membership and no owner role assignment are visible, and the
bootstrap is unchanged or consumed so it cannot be replayed. The normal tenant `Session` and principal
become issuable only after the commit succeeds.

### 9. Minimum account establishment, no public self-registration

Account establishment is the minimum needed for the invited first owner, and it creates no authority of
its own. It uses the project password policy and hashers, does not disclose whether an account exists,
and applies the accepted unique-identity semantics. This ADR does **not** authorize general public School
self-registration; that remains a separate product decision, and provisioning stays a control-plane action
(ADR-0023 §2).

### 10. MFA and step-up precede usable owner authority

The first owner must satisfy high-privilege MFA before owner authority is usable, consistent with the
sensitive-permission rules of ADR-0013 and the MFA policy of `../architecture/04-AUTHENTICATION.md` §4.
An existing user reuses their enrolled MFA and step-up. A new user may enroll and verify a factor within
the bootstrap before acceptance. SMS OTP is not accepted as the strongest factor. A sensitive permission
must not be exercisable without enrolled MFA and fresh step-up.

### 11. Security email is a narrow port with honest delivery states

Initial-owner invitation, the email-verification challenge and the related notices need a delivery path.
This ADR authorizes a narrowly scoped security-email port for exactly those messages. It does not build
the full Notifications module (`../architecture/08-NOTIFICATIONS.md`): the port is one abstraction with
one purpose, it may reuse an existing provider where one fits, development and test may use the Django
email backend, and the production provider is a deployment/pilot concern.

Delivery state is reported honestly, per ADR-0020:

| State | Meaning |
|---|---|
| `PENDING` | Accepted for delivery; not yet submitted |
| `SUBMITTED` | Handed to the provider; `PROVIDER_ACCEPTED` recorded where the provider measurably confirms acceptance |
| `DELIVERED` | Provider has confirmed delivery; never claimed from a submission alone |
| `FAILED` | Delivery failed; surfaced, never silently swallowed |

An invitation being sent is not evidence the address was verified, and a submission is never reported as
delivery.

### 12. Rate limiting, audit, and the boundaries of this decision

- **Rate limiting.** Shared or distributed rate limiting across the bootstrap surfaces (open, email
  challenge, accept) is mandatory before pilot and release. A local in-memory limiter is acceptable only
  as development evidence and must never be described as production-global. This is recorded as a
  production-safety obligation, not something this ADR implements.
- **Audit.** Bootstrap open, email-challenge issue and completion, acceptance, refusal, expiry and
  revocation expose the required audit/security-event emission points. The durable, append-only audit
  sink (SEC-065) is **PENDING**; this ADR requires the emission points without claiming durable storage
  exists.
- **Owner Invitation and School Activation Code remain separate capabilities.** Neither substitutes for
  the other, and this ADR does not merge them (ADR-0023 §5).

## Consequences

Positive:

- ADR-0023's event 2 gains the surface it was missing, without placing an unverified identity in the
  authorization model and without treating a bearer secret as identity.
- The four trust assertions are separable and individually testable, so a defect in one (for example
  possession counting as email control) is a finding rather than an ambiguity.
- Existing-user and new-user flows share one acceptance transaction, so authority is established in one
  place, by registered codenames, exactly as for every other principal (ADR-0013; ADR-0024 §6).
- The bootstrap context is revocable and expires with its invitation, so a leaked invitation link is a
  bounded incident rather than a school takeover.
- Delivery honesty is stated up front, so "we sent the email" cannot quietly become "the owner is
  verified".

Negative, and accepted:

- A dedicated context, cookie, service boundary, challenge token and email port is more machinery than a
  relaxed tenant-login path, and it must be built in Prompt 8 before the first owner flow works.
- The new-user flow adds an account-establishment step to a flow that a provisioning operator may expect
  to be instantaneous; the school exists without an owner for longer.
- Two flows (existing and new user) both need tests, and the bootstrap's rate limiting and audit emission
  are obligations that land with it rather than with a later module.
- This ADR alone does not make the flow operational: no bootstrap type, challenge, cookie, port, service
  or test exists yet, and the durable audit sink remains PENDING.

## Alternatives considered

| Alternative | Rejected because |
|---|---|
| Relax tenant login to accept an invitation without a membership | It places an unverified identity into the tenant authorization model and is the "just activate it later" convenience ADR-0023 §2 refuses |
| Fake an empty-permission `TenantPrincipal` through the ordinary authorization path | The bootstrap would be indistinguishable from a real principal to every policy and audit reader; one bug in a permission check turns it into authority |
| Treat invitation-token possession as identity or email verification | Collapses possession, email control and authentication into one bearer credential; a forwarded link becomes a takeover |
| Create the `User` and `SCHOOL_MEMBERSHIP` at provisioning and activate later | Puts a membership row for an unverified human into the tenant model; pending state belongs to the invitation (ADR-0023 §2) |
| Use the platform plane as the bootstrap surface | The platform principal is a separate type (ADR-0016) and is never a tenant recipient's route; it would flow platform identity into a tenant ownership transition |
| Count invitation delivery as email verification | Delivery is a provider submission, not proof the recipient controls the address (ADR-0020) |
| Build the full Notifications module now | The requirement is three security messages, not a notification platform; scope belongs to a separate decision |
| Make SMS OTP the strongest bootstrap factor | SIM-swap and deliverability are why SMS OTP is not a primary factor (`../architecture/04-AUTHENTICATION.md` §3) |

## Verification

Register rows citing ADR-0025 in `../testing/` carry the automated obligations; this section states the
properties a reviewer must be able to observe. It is written while the bootstrap is a specification and no
test exists, per the honesty rule in `../../AGENTS.md` §5.

- The owner-invitation bootstrap is a distinct, purpose-limited context that is not a `TenantPrincipal`, a
  `PLATFORM_PRINCIPAL`, a `SCHOOL_MEMBERSHIP`, a role assignment or a normal tenant `Session`; its
  credential is invitation-bound, recipient-bound and purpose-bound, expires, is independently revocable,
  is replaced on reissue, is consumed on acceptance and is rotated across transitions; it is carried by a
  distinct cookie; and both the tenant API and the platform API reject a bootstrap credential rather than
  resolving it to a principal (`SEC-066`).
- The bootstrap email-verification challenge is separate from the invitation token: single-use, expiring,
  CSPRNG-generated, stored as a keyed digest and bound to the bootstrap, intended email and flow;
  invitation-token possession never satisfies it, and replay, substitution, reuse, expired/revoked
  bootstrap use and enumeration are refused without disclosing account existence (`SEC-067`).
- Owner authority from a bootstrap is usable only when the whole acceptance transaction commits — valid
  bootstrap, valid pending invitation, matching recipient binding, completed email verification,
  authenticated recipient, satisfied MFA/fresh step-up, active membership and the owner role assignment —
  and a partial failure leaves no active membership, no owner role assignment and no platform standing
  (`PRM-081`).
- A pending owner invitation remains bounded and non-authoritative: it cannot establish owner authority by
  itself, and a `SupportAccessGrant` cannot create a school's first owner (`PRM-076`; ADR-0023 §2, §3).
- Redeeming a School Activation Code still creates no membership, role assignment or owner authority, and
  is never a substitute for the bootstrap (`PRM-077`; ADR-0023 §5).
- Owner authority remains reachable only through an active `SCHOOL_MEMBERSHIP` and a `ROLE_ASSIGNMENT` of
  registered codenames; no flag, role name or invitation possession confers it (`PRM-075`; ADR-0013).
- Bootstrap and invitation surfaces share the independent per-surface rate limits of SEC-064, and
  exhausting one surface does not disable another (`SEC-064`).
- The invitation secret and the email-verification challenge are stored only as keyed digests, are
  single-use, expire and are revocable, and their lifecycle emits security events and is non-disclosing
  (`SEC-065`).
- A pending owner invitation created for one school cannot establish authority in another, and the
  membership it activates is bound to that school (`TEN-038`).
