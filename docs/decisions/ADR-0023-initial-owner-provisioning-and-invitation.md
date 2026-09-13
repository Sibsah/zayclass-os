# ADR-0023 — Initial school owner provisioning and invitation trust bootstrap

Status: Accepted — founder sign-off 2026-09-12
Date: 2026-09-12
Decides: D1 — how a school's first owner comes to hold authority
Reaffirms: ADR-0013 (permission registry and policy objects, never role-name checks); ADR-0016 (separate control-plane identity and permission namespace)
Relates to: PD-011 (owner visibility), PD-033 (owner boundary), PD-040 (provisioning lifecycle), PD-041 to PD-045 (School Activation Codes), PD-048 (payment verification before code generation), PD-052 (record and verify are separate authorities)
Traces to: MASTER_PRODUCT_SPEC.md — SCHOOL OWNER, OWNER, IDENTITY AND ROLES, PLATFORM/PROGRAMMER DASHBOARD, PLATFORM SUPPORT, CRITICAL SECURITY PRINCIPLE
Companion to: `../architecture/05-AUTHORIZATION.md` §8, `../architecture/03-TENANCY.md` §9, `../architecture/04-AUTHENTICATION.md` §2 and §10, `../security/PERMISSION-MATRIX.md` §2 and §3, `../database/ERD.md` §1

## Context

The spec defines the school owner as a role and describes the visibility the role receives
(SCHOOL OWNER; OWNER; PD-011). It does not say how a school's first owner account comes to exist. The
spec has no rule for invitations at all, and its only reference to provisioning is the platform
dashboard capability "Tenant provisioning" (PLATFORM/PROGRAMMER DASHBOARD). Everything that binds
payment, subscription approval, a School Activation Code and "school activation" together lives in the
product decisions: PD-040 names the target flow — "Register/Request Your School -> contact verification
-> approval/trial/provisioning policy -> tenant provisioning -> verified owner -> Prompt-8 onboarding" —
and PD-041 to PD-045 define the School Activation Code as a single-use, expiring, revocable, hashed
credential that is explicitly **not** authentication and is explicitly **not** a source of owner
authority.

That gap is where this ADR lives. A control-plane operator can provision a school, and ZayClass can
generate a School Activation Code, but neither of those facts says which human being is the school's
owner. Left unstated, the shortest implementation is the dangerous one: a provisioning action that
quietly creates an owner, or a redemption route that treats possession of the code as proof that the
bearer is the owner. Both collapse two things the architecture has already separated — the platform and
tenant planes (ADR-0016), and identity from authorization (ADR-0013). A code is a bearer credential for
a *transition*; if redeeming it were to create owner authority, the entire account-security model for
the school would reduce to "whoever holds the code first", which PD-043 and PD-044 already forbid.

This ADR states the missing decision, and nothing else. It does not supersede ADR-0013 and does not
amend ADR-0016. It adds a trust-bootstrap step in front of the existing authorization model and says
what that step may and may not create.

## Decision

### 1. Four events, four separate authorities

The arrival of a school's first owner is four distinct trust events, not one flow with one credential.
Each event has its own authority, and no event can be satisfied by another.

| # | Event | Authority that performs it | What it creates |
|---|---|---|---|
| 1 | Control-plane provisioning | A `PLATFORM_PRINCIPAL` holding `platform.provision_tenant` | The `SCHOOL` record in a pre-onboarding lifecycle state, and at most a **pending** intended-owner invitation. No usable tenant authority |
| 2 | Intended-owner authentication and invitation verification | The invited human principal, on the tenant authentication surface | Proof that the recipient controls the bound identifier and can authenticate. Still no tenant authority |
| 3 | Tenant membership and authority establishment | The normal tenant authorization path (`SCHOOL_MEMBERSHIP` -> `ROLE_ASSIGNMENT` -> registered permission codenames) | An active `SCHOOL_MEMBERSHIP` and the owner role assignment. This is where owner authority becomes usable |
| 4 | Activation-code redemption and onboarding completion | The redemption service (Prompt 7) plus the onboarding workflow (Prompt 8) | Only the onboarding/provisioning transition. No identity and no authority |

The order of events 1 and 4 is a lifecycle question the tenant lifecycle already answers
(`../architecture/03-TENANCY.md` §9). The invariant this ADR fixes is the separation, not the
sequencing: whichever order the lifecycle uses, completing one event never stands in for completing
another, and event 2 is never skippable by events 1 or 4.

### 2. Provisioning is a platform action and creates no tenant authority

Initial provisioning is performed only by a `PLATFORM_PRINCIPAL` that explicitly holds the registered
`platform.provision_tenant` permission. Ordinary support access must not carry that permission by
default; a `SupportAccessGrant` confers a bounded, reason-bound, time-limited scope and never the
standing authority to create a school or its first owner. The operation requires MFA-held authority,
step-up at the time of use, a typed reason where the action registry says one is required, and a durable
audit/security record, consistent with the control-plane rules already accepted (ADR-0016;
`../security/PERMISSION-MATRIX.md` §14).

Provisioning may create the `SCHOOL` and a **pending** intended-owner invitation. It may not create a
usable `SCHOOL_MEMBERSHIP`, a usable `ROLE_ASSIGNMENT`, or any tenant permission for the intended
recipient. A school that has been provisioned but whose first owner has not completed event 2 and event
3 has no principal able to exercise owner authority — and that is the correct state, not a gap to be
closed by convenience. A pending, unaccepted, revoked or expired invitation is not an authority: it
authorizes no tenant operation and is never consulted by the policy layer, so issuing it — like
provisioning itself — cannot make owner authority usable. The initial owner membership and role
authority become usable only once the intended recipient has authenticated and satisfied the
invitation/identity-verification acceptance flow (event 2) and the ordinary tenant path has established
them (event 3).

### 3. The pending intended-owner invitation

The intended owner is bound durably before the recipient has proven anything, and the binding is the
object the recipient later satisfies. This section defines the smallest durable semantics; it does not
specify a table name, and it does not generalise into an invitation platform (see §6). The durable
record must carry at least the following, and each property is the reason a field exists:

- **Single-school binding.** The invitation binds exactly one `school_id`. It can never be satisfied
  against another school, and that must be enforced server-side and, where a row is used, by the tenant
  boundary rather than by a checked request parameter.
- **Intended-recipient binding.** The invitation binds a normalised identifier for the intended
  recipient (at minimum a verified email identifier). The recipient is the human the identifier
  resolves to, established by authenticating and proving control of the identifier — not by the
  control-plane operator asserting it.
- **Token handling.** Any secret in the invitation is CSPRNG-generated, stored only as a secure keyed
  digest and never in plaintext at rest, compared with a constant-time comparison, and never logged.
  The pattern is the one PD-043 already requires of School Activation Codes, reused here rather than
  reinvented.
- **Expiry, single use, revocation, reissue.** The invitation expires; it is single-use; it is
  revocable before use; and an operator with the provisioning authority may reissue it. Reissue
  produces a new secret and does not resurrect the old one.
- **Replay prevention.** An expired, consumed, revoked or superseded invitation is refused. A successful
  acceptance is atomic, so two concurrent acceptances cannot both succeed.
- **Generic failure.** Unknown, expired, revoked, already-used and wrong-recipient invitations fail with
  one response that does not reveal whether a school, an invitation or an account exists. This mirrors
  the generic invalid-code response already required for activation codes (PD-043).
- **Wrong-recipient handling.** An authenticated principal who is not the bound recipient is refused
  without disclosure, and the refusal is a security event.
- **Compromised-invitation recovery.** The invitation can be revoked and reissued, and acceptance under
  a reissued invitation is the recovery path. A suspected compromise additionally revokes the
  recipient's sessions and any credential change is audited.
- **Account and email-change recovery.** If the intended recipient's account or email address changes
  before acceptance, the invitation remains bound to the intended identifier; the identifier binding is
  re-verified at acceptance, and a change to the bound identifier requires reissue by the provisioning
  authority rather than silent re-targeting.
- **MFA and step-up.** Where the owner role's sensitivity requires it, acceptance requires MFA and
  fresh step-up, consistent with the sensitive-permission rules of ADR-0013.
- **Audit and security events.** Issuance, delivery, acceptance, refusal, expiry and revocation produce
  durable audit/security events. The invitation secret itself is never written to a log or an audit
  record.

### 4. Owner authority is ordinary tenant authorization

When the intended recipient has authenticated and satisfied the invitation (event 2), the tenant
membership and authority are established the ordinary way (event 3):

- a `SCHOOL_MEMBERSHIP` for the recipient and the school becomes **active**, and
- a `ROLE_ASSIGNMENT` grants the recipient the school-owner role bundle, whose authority is the set of
  **registered permission codenames** it contains, resolved through the policy layer exactly as for any
  other principal (ADR-0013; `../architecture/05-AUTHORIZATION.md` §8).

This ADR adds no parallel authority path. Ownership is not a flag and not a name. The following are
forbidden and remain forbidden by ADR-0013 after this ADR: an `is_owner` or `is_admin` attribute;
Django `is_staff` or `is_superuser` consulted as tenant authority; a comparison against the role name
"School owner/proprietor"; treating possession or redemption of an activation code as owner authority;
and any implicit flow of platform authority into tenant authority. The owner role is a bundle with a
presentation name, and a school may rename it without changing what anyone can do.

### 5. Activation-code redemption stays authorization-neutral

Redeeming a valid School Activation Code authorizes only the approved onboarding/provisioning
transition (PD-044). It does not prove human identity, does not create a `SCHOOL_MEMBERSHIP`, does not
create a `ROLE_ASSIGNMENT`, does not grant owner authority, and does not create platform or
cross-tenant standing. Possession of a code is never equivalent to authentication and never establishes
who the owner is.

The Prompt 7 implementation already has the properties this requires and they must be preserved: the
redemption is atomic under a row lock, single-use, refuses with one generic error for every failure,
binds to the expected school when the caller supplies one, and returns a licensing result only. This
ADR does not ask for a new redemption mechanism, does not change the meaning of that result, and does
not expose a redemption route. It records the contract the caller must satisfy: redemption is a
tenant-neutral, authorization-neutral lifecycle transition, and the code that establishes owner
authority is a separate event with a separate authority.

### 6. Multiple owners, transfer and break-glass are deferred, not improvised

The architecture may support more than one owner later. This ADR does not build ownership transfer or
ownership recovery; both are a separate, controlled workflow with its own decision, approver and audit,
and neither is smuggled into Prompt 8 as a convenience. Support and break-glass access must not shortcut
to permanent tenant standing: a support grant remains bounded and expiring, and the platform/tenant
plane separation of ADR-0016 is preserved in every case. Where the school has no active owner, the
recovery path is provisioning authority reissuing a pending invitation (event 2), never a platform
principal silently becoming the owner.

## Consequences

Positive:

- The mandatory guarantee that a compromised ordinary tenant user cannot become a platform
  administrator (PLATFORM SECURITY TEST) gains its converse: a platform action cannot silently create a
  tenant owner, so the two planes stay separated in both directions.
- A School Activation Code remains safe to treat as a human-typeable, transferable code: possession is
  not identity and not authority, so a leaked code is a transition-bounded incident rather than a
  school takeover.
- Owner authority is testable exactly like every other authority, through the permission registry and
  policies, so renaming the owner role and granting owner-scoped permissions keep working by
  construction.
- The invitation is one bounded object with explicit lifecycle rules, so its failure modes (replay,
  wrong recipient, compromise, address change) are enumerable and testable rather than emergent.

Negative, and accepted:

- Provisioning a school no longer produces a ready-to-use owner in one step. There is a real window in
  which the school exists and nobody has owner authority, and support staff will want to close it by
  acting as the owner. That is exactly the shortcut this ADR refuses.
- An invitation lifecycle (expiry, reissue, revocation, recovery) is more work than an operator typing
  an email address, and it introduces support burden for recipients whose address or account changed.
- Because the activation code and the owner invitation are separate credentials, a recipient may hold
  both and be confused about which one to use; the product must explain the difference in plain
  language.
- This ADR alone does not make the flow operational. The pending-invitation state, its migration, its
  services and its tests are Prompt 8 work; until they exist, this document records a decision and
  nothing runs.

## Alternatives considered

| Alternative | Rejected because |
|---|---|
| Control-plane provisioning creates the owner directly | It makes a platform action the source of tenant authority, collapsing the plane separation ADR-0016 treats as structural and removing the step at which the human is identified |
| Possession or redemption of a School Activation Code creates the owner | PD-043 and PD-044 already forbid it; it reduces school authority to a bearer token and makes a leaked, mailed or screenshot code a takeover |
| Create the `SCHOOL_MEMBERSHIP` at provisioning and leave the owner inactive | It puts a membership row for an unverified human into the tenant model and invites a later "just activate it" convenience; pending state belongs to the invitation, not to a membership that has not been earned |
| An `is_owner` flag, or a role-name comparison, to authorise the owner | Directly prohibited by ADR-0013; breaks custom roles, breaks renaming, and scatters authorization out of the registry |
| Derive owner authority from the provisioning operator's platform permission | Implicitly flows platform authority into the tenant plane, which ADR-0016 §4 forbids; the platform permission creates the school, not the owner |
| Build a general-purpose invitation platform now | The requirement is one bounded bootstrap for one role. A general platform would multiply scope and surface area before any second use case exists; generalisation is a separate decision if it is ever needed |
| Let support "just set the password" for the first owner | It makes support the identity authority and bypasses recipient verification and audit; support access stays bounded and expiring |

## Verification

Register rows citing ADR-0023 in `../testing/` carry the automated obligations; this section states the
properties a reviewer must be able to observe. It is written now, while the flow is a specification and
no test exists, per the honesty rule in `../../AGENTS.md` §5.

- A provisioned school with no completed invitation has no principal able to exercise owner
  authority (`PRM-076`).
- Owner authority is reachable only through an active `SCHOOL_MEMBERSHIP` and a `ROLE_ASSIGNMENT` of
  registered codenames; no flag, role name, activation code or platform permission confers it
  (`PRM-075`).
- Redeeming a School Activation Code creates no membership, role assignment, owner or platform
  authority, and redeeming it twice or after expiry/revocation fails generically (`PRM-077`).
- A pending owner invitation activated for one school cannot be activated for another, and the
  membership it creates is bound to that school (`TEN-038`).
- An invitation token is stored only as a keyed digest, is single-use, expires, is revocable, and
  refuses replay, wrong-recipient and post-revocation use with a non-disclosing response; the
  lifecycle emits security events (`SEC-065`).
- A `SupportAccessGrant`, however fresh, cannot create a school's first owner or convert a pending
  invitation into authority (ADR-0016; `../security/PERMISSION-MATRIX.md` §14).
- No code compares a role name, consults `is_superuser`, or reads an `is_owner`/`is_admin`-shaped
  attribute in an authorization decision (ADR-0013).
