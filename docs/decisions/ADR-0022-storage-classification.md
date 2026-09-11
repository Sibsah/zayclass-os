# ADR-0022 — Storage classification with protection applied by class

Status: Accepted
Date: 2026-09-03
Amends: `../architecture/06-STORAGE.md` §2
Implements: PD-037
Traces to: MASTER_PRODUCT_SPEC.md — SECURITY, EXAM/CBT SECURITY, PART 4 SECURITY, BACKUPS, HOSTING, OFFICIAL DOCUMENTS, AUDIT LOGGING

## Context

`../architecture/06-STORAGE.md` §2 defined six bucket classes with encryption and retention columns. Two
problems surfaced on review.

First, protection requirements were stated per bucket without stating which properties are mandatory in
production and which are desirable. Read strictly, the combination of "no public bucket", envelope
encryption, versioning and object lock implies WORM-grade retention on everything, which is both
expensive and wrong. A school's uploaded logo does not need immutable retention. An audit export does.

Second, the requirements were phrased in a way that reads as one cloud vendor's feature list. HOSTING
requires the opposite: "Provider must remain replaceable." Capability requirements must be expressed as
properties a provider must exhibit, not as product names.

The distinction that was missing is that immutability is expensive and belongs where destruction is the
attack, while confidentiality is cheap and belongs everywhere. Applying the maximum everywhere is not
caution; it is a cost that gets cut later, in a hurry, by whoever is looking at the invoice.

## Decision

Every stored object belongs to exactly one storage class. The class determines access, encryption,
retention, versioning and immutability. Requirements are stated as capabilities, and production
readiness fails closed where a required capability is absent (`../deployment/PRODUCTION-READINESS.md`).

1. **The classes.** `SC-1` to `SC-6`, replacing the bucket table in `../architecture/06-STORAGE.md` §2,
   which now references this ADR.

   | Class | Contents | Public | Encryption at rest | Versioning | Immutability | Retention |
   |---|---|---|---|---|---|---|
   | `SC-1` public-branding | Tenant logos, favicons, PWA icons, platform brand assets, public prospectus assets | Read-only by URL, deliberately | Provider-managed | Yes | No | Tenant or platform lifecycle |
   | `SC-2` tenant-private | Student photos, submissions, receipts, message attachments, and generated official documents: report cards, invoices, certificates, testimonials, IDs | No | Provider-managed, tenant-partitioned key | Yes | No | Tenant lifecycle, hold-aware |
   | `SC-3` exam-confidential | Question assets, import source documents, answer keys, generated papers | No | Envelope encryption, per-object data key, KMS-held master | Yes | No | Long, explicit archival |
   | `SC-4` restricted-sensitive | Files attached to safeguarding or health records | No | Envelope encryption, separate key scope from `SC-3` | Yes | No | Per retention basis, hold-aware |
   | `SC-5` audit-evidence | Audit exports, security event evidence, integrity attestations, break-glass evidence bundles | No | Envelope encryption | Yes | Yes, write-once for the retention period | Retention-governed, never shortened |
   | `SC-6` protected-backup | Database and object backups, recovery points | No | Envelope encryption, separate credentials from production | Yes | Yes, write-once for the retention period | Per `../deployment/BACKUP-AND-DR.md` §4 |

   Generated official documents sit in `SC-2` rather than in an immutable class. They are immutable at
   the application layer — an issued report card is never rewritten, and a correction is a new object
   under a new version (ADR-0009) — which is a property of the domain, not a property that needs WORM
   storage to hold. Versioning plus the no-hard-delete rule covers accidental loss.

2. **`SC-1` is the only publicly readable class, and it is public on purpose.** A school logo appearing
   on a login page cannot require a signed URL for every visitor. Consequences are contained by rule:
   `SC-1` accepts only image types after validation and re-encoding, never accepts SVG, never holds a
   file uploaded by an unauthenticated actor, and holds nothing else. Everything not on that list is
   `SC-2` or higher. `../architecture/06-STORAGE.md` §2's "No bucket is public" becomes "no bucket is
   public except `SC-1`, which contains only re-encoded branding imagery", which is the honest statement
   of what was always going to be built.

3. **Immutability only where destruction is the attack.** `SC-5` and `SC-6` are the classes whose whole
   purpose is to survive an attacker with production credentials (A-23, A-24). Everywhere else,
   versioning plus the no-hard-delete rule (ADR-0017) plus retention holds (ADR-0021) provide recovery
   without paying for WORM storage on every student photo.

4. **Key scopes are separated, not just present.** `SC-3` and `SC-4` use distinct key scopes so that
   compromise of exam-content decryption authority does not yield safeguarding attachments. `SC-6` uses
   credentials that production cannot use at all, per BACKUPS: "Separate credentials".

5. **Capabilities, not products.** A provider is viable if it exhibits these properties. Named services
   appear nowhere in this decision:

   | Capability | Required for | Failure if absent |
   |---|---|---|
   | Private-by-default objects with no anonymous read | `SC-2` to `SC-6` | Disqualifying |
   | Time-limited signed read URLs, method-limited | `SC-2` to `SC-5` | Disqualifying |
   | Server-side encryption at rest | All | Disqualifying |
   | External key management with authorized decrypt calls, and key rotation without object rewrite | `SC-3` to `SC-6` | Disqualifying |
   | Object versioning | All | Disqualifying |
   | Write-once retention that the production credential cannot shorten or bypass | `SC-5`, `SC-6` | Disqualifying |
   | Independent credential scope for backup storage | `SC-6` | Disqualifying |
   | Lifecycle rules with per-prefix policy | All | Degraded: manual lifecycle jobs |
   | Cross-region or off-site replication | `SC-6` | Degraded: single-site recovery only |
   | Access logging on the storage layer | `SC-3` to `SC-6` | Degraded: application-layer audit only |

6. **Development and test may substitute; production may not.** A local or CI environment may use a
   filesystem or an in-process object store, a software key wrapper, and no immutability. The
   distinction is enforced by a production-readiness check that fails closed on a missing required
   capability rather than logging a warning (`../deployment/PRODUCTION-READINESS.md`). A warning is a
   thing that gets ignored on the day of launch.

7. **Class is a property of the object, assigned by the writing domain and validated.** No caller may
   place a file in a lower class than its content type requires. A safeguarding attachment cannot be
   written to `SC-2` because a developer passed the wrong bucket name; the storage port derives the
   class from the owning domain and record type and rejects a mismatch. Reclassification downward is
   not an operation the application offers.

8. **Retention holds bind storage.** An object whose owning record is under a retention hold (ADR-0021
   §3) is exempt from lifecycle expiry and orphan reaping regardless of class.

## Consequences

Positive:

- Cost lands where risk is. Immutable retention is bought for audit evidence and backups, not for
  avatars.
- The one genuinely public case is stated and bounded, instead of being an undocumented exception to a
  rule the implementation was going to break anyway.
- Provider requirements are testable properties, so a hosting evaluation is a capability check rather
  than a brand comparison, satisfying HOSTING's replaceability requirement.
- Separate key scopes mean the exam vault and the safeguarding attachments do not share a blast radius.
- Class derivation in the port removes the most likely misclassification bug: a caller passing the wrong
  destination.

Negative, and accepted:

- Six classes is more configuration than one private bucket, and a class must be chosen for every new
  file type. Mitigated by deriving the class from the owning domain rather than asking each caller.
- `SC-1` being publicly readable is a real, if narrow, exposure. A school logo is enumerable and
  cacheable by anyone who knows the URL. Accepted as the price of a login page that loads, bounded by
  the content rules in §2.
- Write-once retention on `SC-5` and `SC-6` means a mistaken write cannot be removed within the
  retention window, including one containing data that should not have been exported there. That is the
  property being purchased, and it makes export hygiene a correctness requirement rather than a
  nicety.
- Two key scopes mean two rotation schedules and two sets of key-access permissions to review.
- Requiring capabilities that a cheap host cannot provide constrains hosting choice and cost. This is
  the intended effect: the alternative is discovering after launch that backups can be deleted by the
  credential an attacker just stole.

## Alternatives considered

| Alternative | Rejected because |
|---|---|
| One private bucket with uniform maximum protection | Pays WORM and envelope-encryption cost on every avatar; the cost gets cut later under pressure, unevenly |
| No public class; sign every branding asset | Every anonymous login page render becomes an authorized signing call, for a logo that is public by intent |
| Immutability on all classes | Makes ordinary user error unrecoverable and multiplies storage cost with no threat model behind it |
| Name the provider and its features directly | Contradicts HOSTING's replaceability requirement and makes migration a rewrite |
| Let each caller pass a bucket name | The misclassification bug is then one typo away, and it fails silently in the direction of less protection |
| Treat production capability gaps as warnings | A warning at launch is a decision to launch without the control |
| Single key for all sensitive classes | Simpler, and it merges the exam-content and safeguarding blast radii, which is the merge least worth making |

## Verification

- Every stored object has a class, and an object with no class cannot be written.
- A write whose derived class does not match the requested destination is refused.
- `SC-1` accepts only validated, re-encoded raster images, rejects SVG, and rejects any write from an
  unauthenticated actor.
- `SC-2` to `SC-6` deny anonymous read; a direct object URL without a signature returns nothing.
- `SC-3` and `SC-4` decrypt only through an authorized key call, and their key scopes are distinct: an
  `SC-3` decrypt authorization cannot decrypt an `SC-4` object.
- Key rotation re-wraps data keys without rewriting objects.
- A production credential cannot delete, overwrite or shorten the retention of an `SC-5` or `SC-6`
  object within its retention window.
- Backup credentials are not present in the application runtime environment.
- Lifecycle expiry and orphan reaping skip objects whose owning record is under a retention hold.
- The production-readiness check fails closed when any capability marked disqualifying in §5 is absent,
  and the failure names the capability and the affected class.
- A development environment with substitutes passes its own checks and is refused a production
  readiness verdict.
