# ADR-0010 — Canonical math representation for question content

Status: Accepted 2026-09-03 (`../architecture/14-ACCEPTANCE-CRITERIA.md` §7)
Date: 2026-09-02
Traces to: MASTER_PRODUCT_SPEC.md — PART 4 (QUESTION IMPORT AND DOCUMENT INGESTION), DOCX INGESTION, QUESTION EDITOR, QUESTION RENDERING

## Context

Questions must carry mathematical and scientific notation faithfully: "x² + 5x - 6 = 0 √144 ½ a₁
H₂SO₄ CO₂ π θ ≤ ≥ ≠ ± ÷ × ∑ ∫" and more (PART 4). DOCX sources carry equations as Office Math
(OMML). The requirement is a "conversion pipeline from supported Word mathematical notation/OMML into
a safe canonical representation suitable for web/mobile rendering, such as sanitized MathML and/or
LaTeX representation depending on the approved architecture" (DOCX INGESTION).

Two further constraints shape the decision:

- "Do not store only rendered HTML as the authoritative source if a structured/canonical
  representation is required for long-term portability." (QUESTION RENDERING)
- "The same rendering engine/components should be used, as far as practical, for: Question preview,
  CBT delivery, Teacher review, Printed/exported examination papers." (QUESTION RENDERING)

The content also has to survive decades. A question authored today should still render correctly when
today's rendering libraries are gone (FUTURE 50-YEAR ARCHITECTURE).

## Decision

Question content is stored as a structured document tree with mathematical expressions held in
**MathML as the canonical form**, accompanied by a **LaTeX representation** where available.

1. **Canonical form is MathML**, sanitized against a strict allowlist of elements and attributes. It
   is a W3C standard, semantically structured, and now natively supported by major browsers, which
   makes it the most durable choice.
2. **LaTeX is stored alongside** as a secondary representation, because it is what teachers type, what
   many external tools consume, and a useful fallback for print pipelines. It is a companion, not the
   canonical source.
3. **Rendered HTML is never authoritative.** It may be cached for performance and regenerated at any
   time from the canonical tree.
4. **Content is a structured tree**, not a blob: text runs, superscripts, subscripts, tables, images
   by storage reference, and math nodes. Numbering, sections, instructions and marks are structural
   fields, not embedded formatting.
5. **Plain Unicode is preferred where sufficient.** `H₂SO₄`, `π`, `≤` and `±` are Unicode characters,
   not math nodes. Only genuine expressions — fractions, roots, integrals, sums, matrices — become
   MathML. Wrapping every symbol in markup would make simple content unreadable and unsearchable.
6. **One rendering path.** A single component library renders the canonical tree for authoring
   preview, teacher review, CBT delivery and print export. What the teacher approves is what the
   student sees.
7. **Conversion is versioned and reviewed.** OMML to MathML conversion records the parser and
   converter version. Conversion is never silently trusted: unconvertible or low-confidence
   expressions are flagged for human review, and "No imported question becomes examination-ready
   solely because parsing succeeded" (QUESTION IMPORT WORKFLOW).
8. **Sanitization is mandatory and server-side.** MathML can carry hostile constructs. The allowlist
   rejects anything not required, and the original is retained separately for troubleshooting.
9. **Manual and imported questions share one model** (QUESTION EDITOR), so nothing depends on the
   authoring route.

## Consequences

Positive:

- Long-term portability. MathML plus LaTeX outlives any particular rendering library, and content can
  be transformed to future formats.
- Structural queryability: search, tagging and reuse work on structured content in a way they cannot
  on rendered markup.
- QTI interoperability later is a transformation rather than a re-authoring exercise (PART 4, FUTURE).
- Consistency between preview, delivery and print, which directly reduces disputes during exams.
- Accessibility: MathML is readable by screen readers, which serves the accessibility requirement in
  a place where an image of an equation would fail entirely.

Negative, and accepted:

- Two representations to keep coherent. Mitigated by treating MathML as canonical and LaTeX as
  derived-or-supplied metadata, never as a second source of truth.
- OMML to MathML conversion is imperfect for exotic constructs. This is why review is mandatory and
  why the spec insists on never claiming perfect extraction ("Never claim arbitrary PDF/DOCX
  extraction is 100% accurate", ARBITRARY DOCUMENT IMPORT).
- MathML is verbose. Storage cost is accepted; question content is small next to uploaded assets.
- Sanitization must be maintained as the allowlist evolves. It is a security control with a
  maintenance obligation.
- Some legacy print toolchains prefer LaTeX, which is part of why it is retained.

## Alternatives considered

| Alternative | Rejected because |
|---|---|
| LaTeX only as canonical | Not a structured document format; requires a full parser to interpret semantically; weaker accessibility; ambiguous dialects |
| Rendered HTML or images as canonical | Explicitly rejected by QUESTION RENDERING; not portable, not searchable, not accessible; an image of an equation is invisible to a screen reader |
| Store the original OMML as canonical | Ties long-term content to a Microsoft format and to a converter at render time; unsuitable for manually authored questions |
| A proprietary internal expression format | Reinvents MathML with none of the ecosystem, tooling or accessibility support |
| MathML only, no LaTeX | Loses teacher-facing convenience and print-pipeline interoperability for no gain |

## Verification

- Round-trip: a DOCX equation imports, converts, stores, renders and prints with meaning preserved.
- Sanitization rejects hostile MathML constructs; a corpus of malicious samples is part of the test
  suite.
- Preview, delivery and print outputs are identical for the same canonical content.
- Unicode-representable notation is stored as Unicode, not as unnecessary markup.
- Low-confidence conversions are flagged and cannot reach examination-ready state without review.
- Parser and converter versions are recorded on every import (IMPORT VERSIONING).
- Regenerating cached HTML from canonical content produces identical output.
