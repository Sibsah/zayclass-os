# ADR-0026 — Operator-only local bootstrap of the first platform principal

Status: Accepted — founder sign-off 2026-09-18
Date: 2026-09-18
Decides: D3 — how the first `PLATFORM_PRINCIPAL` and its Platform Owner authority come to exist
Reaffirms: ADR-0016 (separate control-plane identity, mandatory platform MFA); ADR-0013 (permission
registry and policy objects, never role-name checks); ADR-0023 (first-authority establishment is a
distinct trust event, not a side effect of another action)
Relates to: PD-033 (owner boundary), PD-049 (control-plane administration by ZayClass operators),
PD-057 (owner governance)
Traces to: MASTER_PRODUCT_SPEC.md — PLATFORM/PROGRAMMER DASHBOARD, PLATFORM SECURITY TEST, IDENTITY AND
ROLES, AI-GENERATED CODE, SECURITY STANDARD, AUDIT LOGGING
Companion to: `../architecture/04-AUTHENTICATION.md` §2, §4 and §9, `../architecture/05-AUTHORIZATION.md`
§9, `../security/PERMISSION-MATRIX.md` §14 and §15, `../testing/SECURITY_TEST_REGISTER.md` SEC-068

## Context

ADR-0016 makes the control plane a separate principal type with a separate permission namespace and
mandatory MFA. ADR-0023 establishes how a school's first owner comes to hold tenant authority, and it
does so through the ordinary tenant path. Neither decision says how the *first* `PLATFORM_PRINCIPAL`
comes to exist. Provisioning a tenant already requires a principal holding `platform.provision_tenant`
(`api/platform/endpoints/provisioning.py`), and `platform_login` refuses any platform principal without a
confirmed second factor (`platform_core/identity/authentication.py`), so the control plane begins in a
deadlock: no session can exist without a principal, no principal is created by any supported path, and a
password-only principal is unusable by design.

Left unstated, the shortest implementations are all wrong. The first is a public registration route,
which makes control-plane authority self-service and contradicts the PLATFORM SECURITY TEST. The second
is a Django `is_staff`/`is_superuser` shortcut, which reintroduces exactly the attribute-based platform
standing ADR-0016 removed. The third is a documented `INSERT`/`createsuperuser`-style database step,
which is neither the project's password policy nor its MFA machinery, and which nothing can test. The
fourth is to treat "no `platform_principal` rows exist" as eligibility; that check can be re-satisfied
by deleting a row, so it is a backdoor rather than a one-time trust event.

The repository already draws the boundary this decision needs. The trusted operator shell is the same
boundary `../deployment/PRODUCTION-READINESS.md` `G-01.13` names for provisioning, and ADR-0023 §1
already treats first-authority establishment as its own event with its own authority. This ADR makes the
platform-plane equivalent explicit, and nothing more: it does not amend ADR-0013, ADR-0016 or ADR-0023.

## Decision

### 1. The first control-plane authority is established from the operator shell, never over HTTP

The trusted boundary for initial platform authority is operator access to the ZayClass application
host/container/shell. That access is already sufficient to hold the deployment secret used to encrypt
TOTP material; treating it as the root-of-trust boundary adds no exposure the deployment did not already
possess.

The mechanism is a Django management command run locally by an operator. There is **no** bootstrap
HTTP endpoint, **no** bootstrap route in either API plane, **no** browser bootstrap session, **no**
public registration, **no** `is_staff`/`is_superuser` shortcut, **no** default or committed credential,
and **no** tenant-to-platform escalation path. A tenant principal — however privileged — cannot invoke
it or obtain platform authority through it.

Deployment-time secrets-manager automation is deliberately out of scope; this decision defines the
operator ceremony, and a later decision may automate its inputs.

### 2. One-time consumption is persistent state, not an empty table

Eligibility is a persisted fact, not "no `PLATFORM_PRINCIPAL` rows currently exist". A singleton
control-plane record records that initial authority has been established, keyed by a fixed primary key
so the database itself permits at most one. The record is written in the same transaction that creates
the principal, so a failed or incomplete ceremony leaves no consumed state and no partial authority.

Bootstrap succeeds only when **both** hold:

1. the initial-authority record has never been written; and
2. the database is in the valid initial control-plane state — no `PLATFORM_PRINCIPAL` row exists.

Deleting or deactivating the initial principal does not remove the record and must not re-enable the
ceremony. Ordinary application behaviour does not reset it. Concurrent attempts are serialized by the
singleton primary key: exactly one can commit, and a loser is refused with a clean error after its
transaction rolls back.

### 3. Successful bootstrap establishes exactly one Platform Owner

The ceremony creates exactly one:

- `PLATFORM_PRINCIPAL`, with a password that satisfies the project password policy; and
- confirmed `PLATFORM_MFA_FACTOR` (TOTP), established by the ceremony in §4; and
- `PLATFORM_ROLE_ASSIGNMENT` to the canonical **Platform Owner** role, whose authorities are registered
  permission codenames (ADR-0013), never a role-name check.

It creates nothing tenant-facing: no `USER`, no `SCHOOL_MEMBERSHIP`, no tenant `ROLE_ASSIGNMENT`, no
School Owner, no `SCHOOL`, and no School Activation Code authority. Platform Owner is control-plane
authority only. The role's permission set is the runtime registry's accepted platform codenames, which
`PERMISSION-MATRIX.md` §14 marks `Y` for `PO`; the document's additional, not-yet-registered codenames
are recorded as a gap (§6) rather than invented here.

### 4. Initial MFA is a one-time enrollment ceremony at the terminal

ADR-0016's mandatory platform MFA is unchanged: a password-only platform principal still cannot log in,
and no no-MFA platform session is added. The command generates a cryptographically secure TOTP secret
locally, renders the standard `otpauth://` provisioning URI using the existing application conventions
and brand issuer, shows that material to the trusted terminal once, requires the operator to enter a
currently valid code, verifies the code server-side against the existing kernel TOTP primitive, and only
then stores the factor as confirmed, encrypted at rest by the deployment secret cipher.

The secret and the enrollment URI are never logged, persisted in plaintext, placed in source, committed,
or included in security-event payloads. Replay protection and drift handling are the kernel's existing
rules. No email or SMS delivery is claimed. After bootstrap, ordinary `/platform/login` continues to
require the confirmed factor under the existing authentication semantics.

### 5. Completion is atomic, and bootstrap is not recovery

All database writes of the ceremony occur in one transaction, after password validation and OTP
verification. If the transaction fails — bad password, bad OTP, missing seeded role, interrupted
ceremony, or a concurrent winner — nothing is left behind, no "bootstrap succeeded" evidence is emitted
before commit, and the installation is not left permanently unusable. A failure before the singleton
record commits leaves the ceremony eligible to run again.

The singleton record is a one-way marker. This mechanism must not become an account-recovery mechanism,
a password-reset path, or a way to add a second owner: subsequent platform-principal creation remains
governed by ordinary permissioned platform administration, and the command refuses once initial
authority exists.

### 6. Permission and role reconciliation is bounded by what is already accepted

Implementing this decision required the seeded Platform Owner role and its permission rows to exist,
because platform authority resolves through `PLATFORM_PERMISSION`, `PLATFORM_ROLE` and
`PLATFORM_ROLE_PERMISSION` rows (`platform_core/authorization/policies.py`,
`load_platform_permissions`). The seed carries the accepted runtime registry
(`platform_core/authorization/permissions.py` `PLATFORM_PERMISSIONS`) and nothing invented.

`PERMISSION-MATRIX.md` §14 lists further platform codenames (`platform.suspend_tenant`,
`platform.manage_plans`, `platform.manage_platform_users`, and others) that are not in the runtime
registry and whose modules do not exist. This ADR does not register them: §15 of that document makes the
registry the source of truth, and registering an unenforced codename would create a dead permission and
false assurance. The difference, and the registry's `platform.view_tenant_directory` versus the matrix's
`platform.view_tenant_list`, is recorded as assumption AS-17 in
`../architecture/13-CONTRADICTIONS-AND-ASSUMPTIONS.md`. Reconcile it by adding codenames with the module
that enforces them.

### 7. Security-event emission is wired, durable audit remains a later gate

The ceremony exposes the architecture's existing security-event emission point for successful initial
authority establishment and for refusals, carrying no password, TOTP secret, enrollment URI or OTP
value. The durable append-only audit sink (ADR-0007) is not installed and SEC-065 remains PENDING; this
ADR does not describe the current emission as durable audit evidence.

## Consequences

Positive:

- The control-plane deadlock is resolved without a public surface, an attribute shortcut or a manual
  database procedure, so the first authority is created the same way every later one will be authorized:
  by registered codenames under an auditable ceremony.
- One-time consumption is a database fact, so deleting the initial principal cannot resurrect the
  ceremony.
- MFA is established before any session is possible, so the mandatory platform factor is real from the
  first login rather than weakened for convenience.
- The operator ceremony is testable end to end against real PostgreSQL, including its concurrency and
  rollback semantics.

Negative, and accepted:

- The ceremony is manual and local; provisioning a new region or recovering a lost operator still needs
  human access to the host. Secrets-manager automation is deferred, not solved.
- A singleton control-plane record is a new table and a new migration, and the seeded Platform Owner
  role is a denormalised copy of the code registry that must not drift; the drift is asserted by test.
- The matrix's fuller platform permission list remains unimplemented; this ADR records the gap rather
  than closing it, because closing it belongs with the modules that enforce those codenames.

## Alternatives considered

| Alternative | Rejected because |
|---|---|
| Public bootstrap registration route | Makes control-plane authority self-service and contradicts the PLATFORM SECURITY TEST |
| HTTP bootstrap endpoint reachable from the app | Exposes root-of-trust creation over the network the threat model assumes hostile; a browser bootstrap session is pre-MFA authority |
| `is_staff`/`is_superuser` or an email allowlist | Attribute-based platform standing is exactly what ADR-0016 removed; it is untestable and invisible in the permission registry |
| Documented `INSERT`/`createsuperuser`/psql step | Bypasses the project password policy, hashers and MFA machinery; not a supported, testable procedure |
| Eligibility by "no `platform_principal` rows exist" | Re-satisfiable by deleting a row, so it is a permanent backdoor rather than a one-time event |
| A password-only principal the operator upgrades to MFA after first login | `platform_login` refuses a factorless principal, so the principal would be unusable; weakening that is a no-MFA platform path |
| Seed every `PERMISSION-MATRIX.md` §14 codename now | Registers unenforced, dead permissions and grants authority the accepted runtime registry has not defined; belongs with the modules that enforce them |
| Treat the ceremony as an account-recovery path | Recovery is a different, later decision; a resurrectable root is a backdoor |
| Store the one-time marker only in a file on the host | Not transactional with principal creation, not shared across replicas, and not a database invariant |

## Verification

Register row SEC-068 in `../testing/SECURITY_TEST_REGISTER.md` carries the automated obligation; this
section states the properties a reviewer must observe.

- The first platform principal is established only by the local management command: no HTTP route, no
  registration, no browser session and no attribute change can create platform standing (`SEC-068`;
  ADR-0016).
- Bootstrap succeeds only from an empty control plane and before the singleton marker exists; after
  success it is permanently consumed, rerun is denied, and deleting or deactivating the initial principal
  does not re-enable it (`SEC-068`).
- A successful bootstrap creates exactly one `PLATFORM_PRINCIPAL`, one confirmed `PLATFORM_MFA_FACTOR` and
  one Platform Owner `PLATFORM_ROLE_ASSIGNMENT`, and creates no `USER`, `SCHOOL_MEMBERSHIP`, tenant
  `ROLE_ASSIGNMENT`, School Owner, `SCHOOL` or activation authority (`SEC-068`; ADR-0016, ADR-0023).
- Password validation failure, invalid OTP and a concurrent attempt leave no partial authority and no
  consumed marker; two concurrent attempts cannot both commit (`SEC-068`).
- The TOTP secret, enrollment URI, password and OTP value never appear in security-event payloads, logs
  or persisted plaintext; the factor is stored encrypted (`SEC-068`; `../architecture/04-AUTHENTICATION.md`
  §3).
- Normal platform login after bootstrap still requires the confirmed factor (`SEC-068`; ADR-0016 §4).
