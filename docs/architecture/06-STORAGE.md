# 06 — Storage Architecture

Status: Proposed
Traces to: MASTER_PRODUCT_SPEC.md — SECURITY, EXAM/CBT SECURITY, PART 4 SECURITY, OFFICIAL DOCUMENTS, LOW BANDWIDTH

## 1. Requirement

From SECURITY: file validation, private object storage, signed short-lived file access.

From EXAM/CBT SECURITY: "Never expose exam question files through guessable public media
URLs... Private files use short-lived signed URLs where applicable. Consider envelope
encryption/KMS for high-value question banks."

From PART 4 SECURITY: private encrypted storage, strict tenant isolation, no public file URLs,
short-lived authorized retrieval, malware scanning and quarantine, file size limits,
extension/MIME/content validation, temporary files securely deleted.

Required test: "Signed private file URLs expire" (TESTING).

## 2. Storage classification

Classification drives policy, not access convenience. The authoritative class definitions,
their required capabilities and the reasoning are in ADR-0022; this section states how the
classes map onto buckets and keys.

Protection is applied by class rather than uniformly. Requiring write-once immutability on
every object would be expensive without a threat model behind it, and a cost with no
justification is a cost that gets cut later under pressure. Immutability is bought where
destruction is the attack (`SC-5`, `SC-6`); confidentiality applies everywhere.

| Class | Bucket | Contents | Public | Encryption | Immutability |
|---|---|---|---|---|---|
| `SC-1` | `public-branding` | Tenant logos, favicons, PWA icons | Read-only, by design | Provider-managed | No |
| `SC-2` | `tenant-private` | Student photos, submissions, receipts, message attachments | No | Tenant-partitioned key | No |
| `SC-3` | `exam-vault` | Question assets, import sources, answer keys, generated papers | No | Envelope, exam key scope | No |
| `SC-4` | `restricted-vault` | Safeguarding and health attachments | No | Envelope, restricted key scope | No |
| `SC-5` | `audit-evidence` | Audit exports, security evidence, integrity attestations | No | Envelope | Yes |
| `SC-6` | `backups` | Database and object backups | No | Envelope, separate credentials | Yes |
| — | `quarantine` | Freshly uploaded, unscanned; transitional, not a class | No | Platform key | No |

`SC-1` is the only publicly readable class and it is public deliberately: a login page cannot
sign a URL for every anonymous visitor to see a school's logo. Public classification means the
object is intended for public consumption. It does not imply bucket listing, anonymous write, or
unrestricted storage credentials. Objects in `SC-1` may be served through a controlled
public-serving or CDN path with origin controls; the bucket itself stays private-by-default
(ADR-0014, ADR-0022 §2). The class is bounded by content rule — validated and re-encoded raster
images only, never SVG, never an unauthenticated write, and nothing else stored there. Every
other class denies anonymous read. A school logo is stored under a server-generated tenant key and
served through a controlled, host-scoped route; the storage key never reaches the client, so the
client cannot name or reference another school's object.

`quarantine` is a staging location within the pipeline (§3), not a classification. An object in
quarantine has already been assigned its destination class, and inherits that class's
protection on arrival.

The class is derived by the storage port from the owning domain and record type, not passed by
the caller. A safeguarding attachment cannot land in `SC-2` because someone passed the wrong
bucket name, and reclassification downward is not an operation the application offers
(ADR-0022 §7).

Object keys are tenant-prefixed and include a random component:

```text
tenant-private/<school_id>/<domain>/<yyyy>/<mm>/<uuid>/<sanitized-name>
exam-vault/<school_id>/questions/<question_id>/<uuid>/<sanitized-name>
```

Key structure aids operations and lifecycle rules. It is never an access control: possession
of a key grants nothing without authorization (§5).

## 3. Upload pipeline

```mermaid
graph LR
    A["Client requests upload authorization"] --> B["Server authorizes: tenant, permission, quota, declared type and size"]
    B --> C["Server issues constrained upload credential"]
    C --> D["Client uploads to quarantine"]
    D --> E["Server records StoredObject, scan_state=pending"]
    E --> F["Async: size, extension, MIME, magic-byte and structure validation"]
    F --> G["Async: malware scan"]
    G --> H{"Clean?"}
    H -->|yes| I["Move to target class, scan_state=clean"]
    H -->|no| J["Isolate, scan_state=infected, audit, notify uploader"]
    I --> K["Derivatives generated where applicable"]
```

Validation rules:

- Declared content type is never trusted. Extension, MIME and magic bytes must agree, and the
  container is structurally parsed where the format allows.
- Size limits per bucket class and per school quota, checked before the credential is issued
  and again on completion.
- Filenames are sanitized and never used as a storage path component verbatim.
- SVG is rejected or sanitized rather than served, because it is an XSS vector.
- Office documents are accepted for question import only, and never with macros enabled
  ("Never execute active content/macros from uploaded documents", PART 4).
- Any download response for user-supplied content uses `Content-Disposition: attachment` and
  `X-Content-Type-Options: nosniff`, so a crafted file cannot execute in the application
  origin.

An object with `scan_state != clean` is never downloadable. This is checked in the
authorization path, not only at upload time.

## 4. Encryption

- In transit: TLS everywhere, including application to storage.
- At rest, general: server-side encryption on every bucket.
- At rest, exam vault: envelope encryption. A per-object data key is generated, used to
  encrypt the object, then itself encrypted by a KMS-held master key. Decryption requires an
  authorized service call, so storage-layer credential theft alone does not yield plaintext
  question banks. This implements "Consider envelope encryption/KMS for high-value question
  banks" (EXAM/CBT SECURITY).
- Key rotation is supported by re-wrapping data keys without rewriting objects.
- Backups are encrypted with separate credentials from production
  (BACKUPS: "Separate credentials").

## 5. Access and delivery

No object is served by a public URL. Every retrieval follows:

```mermaid
sequenceDiagram
    participant C as Client
    participant A as API
    participant P as Policy
    participant S as Storage service
    participant O as Object storage
    participant AU as Audit

    C->>A: request access to object
    A->>P: authorize (tenant, permission, scope, object, workflow)
    P-->>A: allow
    A->>S: mint signed URL, short TTL, method-limited
    S->>AU: audit access for sensitive classes
    S-->>C: signed URL
    C->>O: GET with signature
    O-->>C: object bytes
```

Signed URL policy:

| Class | TTL | Notes |
|---|---|---|
| `SC-1` branding | No signature | Public by design; cacheable at the edge |
| `SC-2` images and documents | Minutes | May be cached client-side; documents regenerated on demand |
| `SC-3` during exam delivery | Very short, single-digit minutes | Issued per authorized question, per attempt |
| `SC-3` for authoring | Short | Requires a `questionbank` permission plus audit |
| `SC-4` restricted attachments | Very short | Requires standing or exceptional access under ADR-0019; every issuance audited |
| `SC-5`, `SC-6` | Not client-facing | No signed URL is ever issued to a browser for these classes |

Additional constraints for exam assets: a signed URL is issued only for a question the server
has already decided to deliver to that candidate at that moment, so prefetching an entire
paper is impossible. The number of issuances per attempt is bounded and abnormal rates are
alerted, because scripted extraction shows up as an access-pattern anomaly before it shows up
as a leak.

Downloads of sensitive classes are audited with actor, tenant, object and purpose
(AUDIT LOGGING: "Bulk exports").

## 6. Derivatives and bandwidth

"Image optimization... Avoid downloading huge dashboards unnecessarily" (LOW BANDWIDTH).

- Server generates size-bounded derivatives for avatars, logos and attachment previews.
- Originals are retained; derivatives are regenerable and cheap to discard.
- Derivative generation runs in a background worker, never inline in a request.
- Documents are generated once and cached as immutable objects, then served by signed URL
  rather than re-rendered per view.

## 7. Question import source documents

Import sources are among the most sensitive objects in the system: a single DOCX may contain
an entire unpublished examination.

- Stored in `SC-3` with envelope encryption from the moment they leave quarantine (ADR-0022).
- Never served to any client. Only the import preview projection is exposed, and only to the
  reviewing teacher with the appropriate permission.
- Parsed in an isolated worker with no outbound network access
  (`07-BACKGROUND-JOBS.md` §7).
- Original retained with hash, uploader, timestamp, parser version and template version for
  troubleshooting (IMPORT VERSIONING).
- Temporary files created during parsing are written to a private ephemeral location and
  removed on completion and on failure ("Temporary files securely deleted/expired", PART 4).
- Not sent to any third-party AI or OCR service without an explicitly approved
  data-processing policy (PART 4 SECURITY). This is a hard gate, not a preference.

## 8. Lifecycle, quota and deletion

- Quota per school, surfaced in the control plane (PLATFORM/PROGRAMMER DASHBOARD:
  "Storage/quota"). Exceeding quota blocks new uploads; it never deletes existing objects.
- Orphan reaper: objects with no referencing row after a grace period are reported before
  removal, never silently deleted, because a bug in reference tracking would otherwise
  destroy data.
- **Retention holds bind storage.** An object whose owning record is under an active retention
  hold is exempt from lifecycle expiry and from the orphan reaper, in every class (ADR-0021 §3).
  The hold check lives in the shared deletion path, so a new lifecycle rule inherits it.
- Academic and financial artifacts are not deletable by tenant users. Consistent with "Direct
  irreversible deletion of important financial/academic records" being forbidden
  (CORE ENGINEERING REQUIREMENTS).
- Tenant purge deletes objects only after the retention window, by explicit authorized
  action, fully audited (`03-TENANCY.md` §9), and is refused entirely while any hold covers any
  subject in the tenant.
- `SC-5` and `SC-6` support write-once retention so that a production compromise cannot erase
  evidence or recovery points ("Production compromise should not automatically permit deletion
  of all backups", BACKUPS). Verified by gate G-03.5 in
  `../deployment/PRODUCTION-READINESS.md`, not assumed.

## 9. Provider abstraction

`platform_core.storage` defines the port; `integrations/storage` implements it
(`12-INTEGRATIONS-AND-PROVIDERS.md`). Operations: authorize upload, complete upload, sign
read, copy, move class, delete, head, and envelope encrypt or decrypt.

No domain imports a storage SDK. Switching provider is an adapter and configuration change
("Provider must remain replaceable", HOSTING).

## 10. Testing obligations

| Test | Asserts |
|---|---|
| No public access | Every class except `SC-1` denies anonymous access; no object is reachable without a signature |
| `SC-1` content rules | `SC-1` accepts only validated re-encoded raster images, rejects SVG, rejects unauthenticated writes, and holds nothing else |
| Class derivation | The class is derived from owning domain and record type; a mismatched destination is refused and no caller can downgrade a class |
| Key scope separation | An `SC-3` decrypt authorization cannot decrypt an `SC-4` object |
| Signature expiry | A signed URL is refused after TTL |
| Authorization required | Minting a URL without permission fails; guessing a key yields nothing |
| Tenant isolation | School A cannot mint or fetch School B's objects |
| Scan gating | An object with pending or infected scan state cannot be downloaded |
| Type validation | Extension, MIME and magic-byte mismatches are rejected |
| Size and quota | Oversized uploads and over-quota uploads are refused |
| Exam prefetch | No endpoint yields URLs for undelivered questions in an attempt |
| Exam TTL | Exam asset URLs use the short TTL and are single-purpose |
| Macro safety | A macro-bearing document is never executed; parsing is isolated |
| Temp cleanup | Parser temporary files are removed on success and on failure |
| Audit | Sensitive downloads and bulk exports produce audit events |
| Header safety | User content is served with attachment disposition and nosniff |
| Retention hold | Lifecycle expiry and the orphan reaper skip objects under an active hold; tenant purge is refused while a hold exists |
| Backup immutability | Write-once retention prevents deletion of `SC-5` and `SC-6` objects within the retention window, including by the production credential |
