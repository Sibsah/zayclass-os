# ADR-0014 — Private object storage with short-lived signed URLs

Status: Accepted 2026-09-03 (`../architecture/14-ACCEPTANCE-CRITERIA.md` §7), amended by ADR-0022
Date: 2026-09-02
Traces to: MASTER_PRODUCT_SPEC.md — SECURITY, EXAM/CBT SECURITY, PART 4 SECURITY, TESTING, AI-GENERATED CODE, LOW BANDWIDTH

## Amendment

**ADR-0022** narrows §1. "Every bucket is private" was overstated: a login page cannot sign a URL for
every anonymous visitor to fetch a school's logo, so the rule as written would have been broken in
practice on the first branded login screen. Storage class `SC-1` is publicly readable by design, bounded
to validated re-encoded raster images with no personal data, and every other class denies anonymous read.
The honest statement of the property is "no class is public except `SC-1`, which contains only re-encoded
branding imagery."

## Context

"Never expose exam question files through guessable public media URLs... Private files use
short-lived signed URLs where applicable." (EXAM/CBT SECURITY)

PART 4 SECURITY adds, for question-import documents: private encrypted storage, strict tenant
isolation, no public file URLs, short-lived authorized retrieval, malware scanning and quarantine,
size limits, extension/MIME/content validation, and secure deletion of temporary files.

"Make exam files public" is explicitly forbidden for coding agents (AI-GENERATED CODE), and
"Signed private file URLs expire" is a mandatory test (TESTING).

The platform stores material at very different sensitivities: platform logos, student photographs,
guardian-visible report cards, and unpublished examination papers. It also stores photographs of
children, which carries a duty independent of any exam-security concern.

Django's default `MEDIA_URL` behaviour serves uploads from a public path. That default is wrong for
essentially every file in this system, so the decision has to be made once, structurally, rather than
per feature.

## Decision

Object-storage buckets are private by default. Public classification of an object means the content is
intended for public consumption; it does not imply bucket listing, anonymous write, or unrestricted
storage credentials. There is no public media path for tenant, exam, or personal content.

1. **Buckets are private by default.** `SC-2` to `SC-6` deny anonymous read. Nothing in those classes
   is world-readable. Bucket classes and their policies are defined in
   `../architecture/06-STORAGE.md` §2.

   *Amended by ADR-0022 §2.* `SC-1` branding may be served through a controlled public-serving or CDN
   path with origin controls, because signing a URL per anonymous visitor to render a login page is
   not workable. Public readability is of the object, not of the bucket: listing and unrestricted
   credentials remain denied. The class is bounded by content rule: validated re-encoded raster
   images only, never SVG, no personal data. `SC-2` to `SC-6` deny anonymous read as this item
   requires.
2. **Retrieval is always authorized then signed.** The server evaluates the full authorization stack
   for the object, and only then mints a signed URL that is short-lived, method-limited and
   single-object.
3. **Object keys are not secrets.** Keys are tenant-prefixed and contain a random component for
   operational hygiene, but possession of a key grants nothing. Unguessability is not the control.
4. **TTLs are minutes, not hours**, and shortest for exam assets (`../architecture/06-STORAGE.md` §5).
   An exam asset URL is issued only for a question the server has already decided to deliver to that
   candidate at that moment (ADR-0011).
5. **Uploads land in quarantine.** An object with `scan_state != clean` is never downloadable, and
   that condition is enforced in the authorization path rather than only at upload time.
6. **Declared content type is never trusted.** Extension, MIME and magic bytes must agree, and the
   container is structurally parsed where the format allows. SVG is rejected or sanitized rather than
   served, because it executes script in the serving origin.
7. **User-supplied content is served as an attachment** with `nosniff`, so a crafted file cannot
   execute in the application origin.
8. **Exam vault objects use envelope encryption** with per-object data keys wrapped by a KMS master
   key, so theft of storage credentials alone does not yield plaintext question banks.
9. **Sensitive-class access is audited** with actor, tenant, object and purpose, and abnormal issuance
   rates are alerted, because scripted extraction appears as an access-pattern anomaly before it
   appears as a leak.

## Consequences

Positive:

- Satisfies the spec's absolute prohibition on public exam file URLs by construction. There is no
  public path to misuse.
- A leaked URL expires on its own, which bounds the damage from history, logs, referrers or a shared
  screenshot.
- Access to sensitive material is attributable, which is what makes a leak investigable.
- Consistent handling for all classes means a new feature cannot accidentally choose the insecure
  path — the insecure path does not exist.
- Children's photographs get meaningful protection rather than obscurity.

Negative, and accepted:

- Every image render needs an authorized URL, so pages with many assets need batched minting to avoid
  a request per image. This is a real performance concern on the low-bandwidth connections this
  product targets, and it is a design requirement on the API rather than an afterthought.
- Short TTLs interact badly with client caching and with a slow connection: a URL can expire before a
  large asset finishes downloading on a poor link. TTLs must be tuned per class against measured
  real-world download times, not set to the smallest number that feels secure.
- CDN caching is constrained. Public-cacheable assets would be cheaper to serve; the uniform-private
  rule gives that up deliberately.
- Signed URL minting adds latency to asset-heavy views and load to the app tier.
- Malware scanning adds an asynchronous step between upload and availability, so the UI must show a
  pending state rather than assume immediate readiness.
- Envelope encryption makes KMS availability a dependency for exam asset access, which must appear in
  the DR plan (`../deployment/BACKUP-AND-DR.md`).

## Alternatives considered

| Alternative | Rejected because |
|---|---|
| Public bucket with unguessable keys | Security by obscurity. URLs leak through browser history, proxy logs, referrers and sharing, and never expire. Explicitly forbidden for exam files |
| Public for low-sensitivity classes, private for the rest | Requires every future feature to classify correctly. One mistake puts children's photographs or an exam asset in public. The saving is not worth the class of bug |
| Proxy every download through the application | Full control and audit per byte, at the cost of application bandwidth and worker occupancy for every image. Retained only where a signed URL cannot express the required constraint |
| Long-lived signed URLs | Reduces minting cost and defeats the purpose; a captured URL stays valid |
| Django `MEDIA_ROOT` served by the web server | No tenant isolation, no authorization, no expiry. The default that this ADR exists to override |
| Client-side encryption of all classes | Breaks server-side derivative generation, document rendering and scanning. Reserved for the exam vault, where envelope encryption gives most of the benefit |

## Verification

- "Signed private file URLs expire" (TESTING) — an expired URL is refused by storage.
- No bucket permits anonymous read, with the single bounded exception of `SC-1` branding; asserted
  against live configuration per environment, not only in code review.
- A signed URL for one tenant's object cannot be minted by another tenant's principal.
- An object in quarantine or marked infected cannot be downloaded by anyone, including the uploader.
- A file whose extension, MIME and magic bytes disagree is rejected.
- An uploaded SVG cannot be served in a way that executes script.
- Exam asset URLs are issued only for a question already authorized for that attempt.
- Sensitive downloads produce audit records.
- Temporary files from parsing and rendering are removed on both success and failure paths.
