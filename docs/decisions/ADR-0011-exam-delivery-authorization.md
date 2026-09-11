# ADR-0011 — Per-question server-authorized exam delivery

Status: Accepted 2026-09-03 (`../architecture/14-ACCEPTANCE-CRITERIA.md` §7)
Date: 2026-09-02
Traces to: MASTER_PRODUCT_SPEC.md — EXAM/CBT SECURITY, EXAM SECURITY (Part 3), AI-GENERATED CODE, TESTING

## Context

"NEVER SEND FUTURE/HIDDEN QUESTIONS TO CLIENT EARLY. Hidden HTML/CSS/JavaScript is not exam
security." (EXAM/CBT SECURITY)

Before delivering a question the server must verify: authenticated user, correct tenant, correct exam,
correct candidate, enrollment and eligibility, exam open according to server time, attempt permitted,
and question permitted (EXAM/CBT SECURITY, EXAM SECURITY).

"Make exam files public" is forbidden for coding agents (AI-GENERATED CODE), and "Exam questions
cannot be retrieved before permitted time" is a mandatory test (TESTING).

The threat actor here is specific and unusually well-positioned: a motivated student, authenticated,
physically present during the exam, with a browser's developer tools open and hours to spend. Any
design that ships data to the client and hides it has already failed. This is not a theoretical
concern — it is the first thing that will be tried.

## Decision

Questions are delivered one authorization decision at a time. The client is never trusted with
anything it is not currently entitled to see.

1. **No bulk prefetch.** The client requests the current question. The server authorizes and returns
   that question. Future questions are not in the response, not in a cached payload, and not in any
   client-side store.
2. **Full check on every question request**, not once per attempt. All eight conditions above are
   re-evaluated. An attempt that becomes ineligible mid-exam stops receiving questions.
3. **Trusted server time only.** Timers are computed from server state. The client displays a
   countdown for usability; the server decides what has expired. Clock manipulation on the device
   changes nothing (EXAM/CBT SECURITY: "Timers based on trusted server state").
4. **Assets are private with short-lived signed URLs**, scoped to the attempt and the requesting
   identity, and revocable. No guessable public media URLs, ever
   (`../architecture/06-STORAGE.md`, ADR-0014).
5. **Answers are never sent to the client during an attempt.** Correct-answer data is excluded from
   delivery serializers structurally, not filtered conditionally, so there is no branch that can be
   wrong.
6. **Pools and randomization are resolved server-side** and the resolved sequence is persisted per
   attempt, so reconnection returns the same questions and a refresh cannot reroll for an easier set.
7. **Reconnection policy is server-enforced**: the attempt state, elapsed time and current position
   live on the server. Reconnecting resumes; it does not restart the clock.
8. **Every delivery is audited** — which question, to which attempt, at what time
   (EXAM/CBT SECURITY: "Submission audit events"). This gives an investigable trail if extraction is
   later suspected.
9. **Submission is idempotent and authoritative server-side**, with a final server-side deadline
   check.
10. **No invasive proctoring by default** (EXAM/CBT SECURITY). Confidentiality is achieved by not
    giving the client the data, not by surveilling the student.

## Consequences

Positive:

- Early extraction is structurally impossible rather than merely inconvenient. A student with full
  control of their browser can obtain only what they are currently entitled to.
- Eligibility revocation takes effect immediately, mid-attempt.
- Reproducible attempt state, so reconnection is safe and disputes are answerable.
- Delivery audit supports investigation of suspected leaks.
- Works on poor connectivity: small per-question payloads suit low-bandwidth conditions better than a
  large upfront download (LOW BANDWIDTH).

Negative, and accepted:

- More requests per attempt. Each is small and cacheable-by-nothing; latency per question is the
  cost. Acceptable, and it must be measured under exam-window load.
- Offline exam-taking is not possible. This is a genuine limitation in a market with unreliable
  connectivity, and it is the correct tradeoff: an offline exam client necessarily holds the questions
  locally, which contradicts the spec's absolute requirement. If offline delivery is ever required it
  must be a separate, explicitly approved product decision with its own threat model, not an
  optimization.
- A network interruption between questions is visible to the student. Mitigated by a defined
  reconnection policy, server-held state, and time accounting that does not punish the student for a
  server-side gap.
- Exam windows become a capacity-planning event, since request volume concentrates
  (`../deployment/DEPLOYMENT-ARCHITECTURE.md` §9).

## Alternatives considered

| Alternative | Rejected because |
|---|---|
| Send the whole paper and reveal progressively in the client | Explicitly forbidden. "Hidden HTML/CSS/JavaScript is not exam security" |
| Send the paper encrypted, release keys progressively | The client must eventually hold both ciphertext and key; a determined student captures the key. Complexity without the guarantee |
| Authorize once at attempt start, then stream freely | Cannot revoke mid-attempt; a single authorization mistake exposes the entire paper |
| Client-side timer as authority | Trivially manipulated |
| Public but unguessable asset URLs | Security by obscurity; URLs leak through history, logs, referrers and sharing |
| Invasive proctoring to compensate for weaker delivery | Explicitly discouraged by the spec; disproportionate for children; does not fix the underlying exposure |

## Verification

These gate release:

- "Exam questions cannot be retrieved before permitted time" (TESTING) — a request outside the window
  returns nothing, for every role including the owner.
- No response during an attempt contains a future question or any correct-answer field.
- Client clock manipulation does not extend an attempt.
- Revoking eligibility mid-attempt stops delivery immediately.
- Signed asset URLs expire, and expire quickly (TESTING: "Signed private file URLs expire").
- Reconnection returns the identical resolved question sequence.
- Refresh does not reroll a randomized pool.
- Cross-tenant and cross-candidate question requests are refused.
- Every question delivery produces an audit record.
- Duplicate submission produces one recorded submission.
