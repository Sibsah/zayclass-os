# ADR-0015 — Isolated worker pool for untrusted document parsing

Status: Accepted 2026-09-03 (`../architecture/14-ACCEPTANCE-CRITERIA.md` §7)
Date: 2026-09-02
Traces to: MASTER_PRODUCT_SPEC.md — PART 4 SECURITY, DOCX INGESTION, ARBITRARY DOCUMENT IMPORT, IMPORT VERSIONING, AI-GENERATED CODE

## Context

Question import parses DOCX, PDF and image files supplied by users. PART 4 SECURITY requires "Safe
parser isolation where possible", "Parsing jobs must not execute uploaded code/macros", "Background
processing", "Temporary files securely deleted/expired", and "No confidential question content sent to
third-party AI/OCR services without an explicitly approved data-processing/privacy policy".

Two distinct risks meet in the same code path, and they pull in opposite directions.

The file may be hostile. DOCX is a ZIP archive of XML: it carries decompression bombs, XXE and
external entity references, remote-content and template references that fetch on open, and macros.
PDF parsing libraries have a long history of memory-safety bugs. The parsers themselves are large
third-party dependencies with real vulnerability histories, and they are being fed attacker-controlled
input.

The file is also extremely confidential — typically a complete unpublished examination paper. So the
worker that handles the most dangerous input in the system also handles the most sensitive content in
the system. Ordinary isolation reasoning covers the first risk; the second means the isolation must
also prevent the worker from being used as an exfiltration route.

Django's default posture — parse inline in a request, on a general-purpose worker with full network
and credential access — is unacceptable on both counts.

## Decision

Document parsing runs on a dedicated, network-isolated, resource-capped worker pool that is a separate
deployment unit from all other workers.

1. **Dedicated queue and pool** (`documents`), deployed separately, with low concurrency and hard
   memory, CPU and wall-clock caps. A decompression bomb fails one task rather than degrading the
   host or the queue (`../architecture/07-BACKGROUND-JOBS.md` §7).
2. **No outbound network access.** This is the central control. It blocks exfiltration of exam content
   by a crafted document, and blocks remote-content, remote-template and external-entity fetches. It
   is enforced at the network layer, not by library configuration, because library flags can be
   bypassed by the next parser vulnerability.
3. **No credentials beyond the task.** No payment, notification or provider credentials are present in
   the environment. Object read access is limited to the specific object being processed. A parser RCE
   yields the file the attacker already had, not the platform's secrets.
4. **Active content and macros disabled**, and XML parsing configured against entity expansion and
   external entity resolution. Defense in depth behind the network control, not instead of it.
5. **Ephemeral temporary storage**, in a private location, removed on success and on failure. Failure
   paths are the ones that leak, so cleanup is a `finally` obligation.
6. **Parser and converter versions recorded** on every import batch, so a behaviour change is
   traceable and a re-parse is comparable (IMPORT VERSIONING; ADR-0010).
7. **No third-party AI or OCR** call for confidential question content without an explicitly approved
   data-processing policy. Absent approval, no such call exists in the code path — not behind a
   disabled flag, since a flag is one configuration mistake away from sending an exam paper to a third
   party. This is one of the items requiring a business decision
   (`../architecture/13-CONTRADICTIONS-AND-ASSUMPTIONS.md`).
8. **Parsing produces a draft, never an approved question.** "No imported question becomes
   examination-ready solely because parsing succeeded" (QUESTION IMPORT WORKFLOW), and "Parsing a
   document does NOT make its questions available to students" (PART 4 SECURITY).
9. **Extraction confidence is recorded and surfaced.** "Never claim arbitrary PDF/DOCX extraction is
   100% accurate" (ARBITRARY DOCUMENT IMPORT). Low-confidence output is flagged for review, and the
   UI must not present uncertain extraction as reliable.
10. **The source document stays in the exam vault** under the same access rules as the questions
    derived from it, because it contains the same content.

## Consequences

Positive:

- A parser vulnerability is contained: no network, no credentials, no other tenants' objects, bounded
  resources.
- Exfiltration has no route even given code execution in the worker, which is the property that
  matters most for unpublished exam papers.
- Resource exhaustion is bounded and does not affect critical queues such as exam delivery or payment
  reconciliation.
- Import behaviour is reproducible and diagnosable through recorded versions.
- Human review is structural, which matches the reality that extraction is imperfect.

Negative, and accepted:

- A separate deployment unit to build, monitor and scale. Justified: this is the highest-risk code
  path in the system.
- No network access means no remote resources at all, so any legitimately remote-referenced content in
  a document fails to resolve. Accepted, and it must produce a clear, specific error rather than a
  silent omission — a question that quietly loses an embedded image is worse than one that visibly
  fails to import.
- Bounded resources mean genuinely large documents may fail. Limits must be published to users up
  front rather than discovered as a failure, and tuned against real Nigerian school exam papers, not
  guessed.
- Low concurrency can queue during peak import periods, which cluster before exams. Visible job status
  is required (`../architecture/07-BACKGROUND-JOBS.md` §8), and capacity planning must anticipate the
  pre-exam spike.
- Excluding third-party OCR limits accuracy for scanned and handwritten input relative to what is
  commercially available. This is a deliberate confidentiality tradeoff, and the spec makes it a
  business decision rather than an engineering one.
- Mandatory review is real teacher workload. It is also the only honest position given imperfect
  extraction.

## Alternatives considered

| Alternative | Rejected because |
|---|---|
| Parse inline in the request | Blocks a worker on hostile input; no resource isolation; violates the background-processing requirement |
| Parse on the general worker pool | Shares credentials and network with payments and notifications; a parser RCE becomes a platform compromise |
| Container-per-parse sandbox (gVisor, Firecracker) | Stronger isolation and materially more operational complexity. The no-egress capped pool addresses the realistic threats; revisit if a stronger boundary is warranted |
| Third-party document conversion API | Sends complete unpublished exam papers to an external processor. Requires explicit approval the spec has not granted |
| Trust library hardening flags alone | One parser CVE away from failure. Network isolation holds even when the library does not |
| Auto-approve high-confidence extractions | Contradicts the spec directly, and confidence scores are exactly the thing that is unreliable on adversarial or messy input |

## Verification

- The document worker cannot reach the network; asserted by test, not by configuration review.
- The worker environment contains no payment, notification or provider credentials.
- A DOCX with an XXE payload does not resolve the entity.
- A decompression bomb fails the task within the resource cap and does not affect other queues.
- A document with macros parses without executing them.
- Temporary files are absent after both success and failure.
- Parser and converter versions appear on every import batch.
- No code path sends question content to an external service.
- A successful parse leaves questions in draft, invisible to students.
- Low-confidence extractions are flagged and cannot be approved without review.
