"""Stage 1 checks: documentation integrity and secret scanning.

These are the checks that can run today, against documentation, before any application code exists.
`CI_GATES.md` section 3 puts them first for an economic reason - seconds, no database - and section
5.4 makes one of them a named prohibition: "Put secrets into source control".

The document-integrity checks are not cosmetic. This repository's controls are currently written
rather than executed, so the documents *are* the artifact under change control. A broken
cross-reference in `docs/testing/` is a register row pointing at an obligation nobody can find,
which is the same failure mode as a deleted test with a slower fuse.
"""

from __future__ import annotations

import re
from pathlib import Path

from ..framework import Check, CheckResult, Context, Finding


class DocEncodingCheck(Check):
    """DOC-001: every tracked Markdown file is clean UTF-8 with Unix line endings."""

    check_id = "DOC-001"
    title = "Markdown files are valid UTF-8, LF-terminated, tab-free"
    stage = 1
    spec_ref = "AGENTS.md section 14 rule 7; CI_GATES.md section 3 stage 1"

    def run(self, ctx: Context) -> CheckResult:
        findings: list[Finding] = []
        for path in ctx.markdown_files():
            rel = ctx.rel(path)
            raw = ctx.raw(path)
            if raw.startswith(b"\xef\xbb\xbf"):
                findings.append(Finding("file begins with a UTF-8 BOM", rel, 1))
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError as exc:
                findings.append(Finding(f"not decodable as UTF-8: {exc}", rel))
                continue
            if "\r" in text:
                line = text[: text.index("\r")].count("\n") + 1
                findings.append(Finding("carriage return present; use LF endings", rel, line))
            for number, line_text in enumerate(text.splitlines(), start=1):
                if "\t" in line_text:
                    findings.append(Finding("tab character in Markdown", rel, number))
            if text and not text.endswith("\n"):
                findings.append(Finding("file does not end with a newline", rel))
        if findings:
            return self.fail(f"{len(findings)} encoding problems", findings)
        return self.ok(f"{len(ctx.markdown_files())} Markdown files clean")


class DocFenceCheck(Check):
    """DOC-002: code fences are balanced and every fence declares a language.

    An unbalanced fence silently swallows the rest of a document in most renderers. A register
    whose second half is inside an unterminated code block still passes a naive line-count check,
    and a reviewer reading the rendered page never sees the rows that vanished.
    """

    check_id = "DOC-002"
    title = "Fenced code blocks are balanced and labelled"
    stage = 1
    spec_ref = "CI_GATES.md section 3 stage 1"

    _FENCE = re.compile(r"^(\s*)(`{3,}|~{3,})(.*)$")

    def run(self, ctx: Context) -> CheckResult:
        findings: list[Finding] = []
        for path in ctx.markdown_files():
            rel = ctx.rel(path)
            open_fence: tuple[int, str] | None = None
            for number, line in enumerate(ctx.lines(path), start=1):
                match = self._FENCE.match(line)
                if not match:
                    continue
                marker, info = match.group(2), match.group(3).strip()
                if open_fence is None:
                    if not info:
                        findings.append(
                            Finding("code fence opens with no language declared", rel, number)
                        )
                    open_fence = (number, marker[0])
                elif marker[0] == open_fence[1] and not info:
                    open_fence = None
            if open_fence is not None:
                findings.append(
                    Finding(
                        f"code fence opened here is never closed; document truncates from line "
                        f"{open_fence[0]} in every renderer",
                        rel,
                        open_fence[0],
                    )
                )
        if findings:
            return self.fail(f"{len(findings)} fence problems", findings)
        return self.ok("all fenced blocks balanced and labelled")


class MermaidLabelCheck(Check):
    """DOC-003: Mermaid node labels containing special characters are quoted.

    An unquoted parenthesis in a Mermaid label is a parse error, and the diagram renders as an
    error box. Architecture documents in this repository carry their trust boundaries as Mermaid
    graphs, so a diagram that does not render is a boundary nobody reviews.

    The implementation walks node delimiters rather than matching a label pattern, for two reasons
    that a regex over `[...]` gets wrong in opposite directions.

    Mermaid has twelve node shapes and the longest opener wins: `A[[x]]` is a subroutine, not a
    bracket inside a bracket. A pattern anchored on a single `[` reads the label of `B[Array[index]]`
    as `Array[index` - which contains no special character - and passes the exact attack this check
    exists to catch. Every shape in `CI_GATES.md`'s and the ERD's diagrams is therefore enumerated,
    longest first.

    A label is only exempt when the whole label is quoted. `["Array[index]"]` is safe because
    Mermaid stops parsing at the closing quote; `[Array["index"]]` is not, and a check that merely
    looked for a quote character anywhere would clear it.

    Only flowchart bodies are scanned. `erDiagram` attribute blocks and `sequenceDiagram` messages
    use braces and colons as syntax, so scanning them would fire on 294 lines of correct ERD and
    guarantee this check's deletion. That narrowing is a limit, not a silence: it is stated here and
    in `CI_GATES.md` section 10 rather than left for a reader to infer.
    """

    check_id = "DOC-003"
    title = "Mermaid labels are single-line and quoted where required"
    stage = 1
    spec_ref = "Mermaid label format rule"

    _FLOWCHART = ("graph", "flowchart")

    #: Opener to acceptable closers, longest opener first. Trapezoids accept either slant.
    _SHAPES: tuple[tuple[str, tuple[str, ...]], ...] = (
        ("(((", (")))",)),
        ("[[", ("]]",)),
        ("[(", (")]",)),
        ("([", ("])",)),
        ("((", ("))",)),
        ("[/", ("/]", "\\]")),
        ("[\\", ("\\]", "/]")),
        ("{{", ("}}",)),
        ("[", ("]",)),
        ("(", (")",)),
        ("{", ("}",)),
        (">", ("]",)),
    )

    _IDENT_END = re.compile(r"[A-Za-z0-9_]$")
    _NEEDS_QUOTE = re.compile(r"[(){}\[\]<>|:;]")

    def _labels(self, line: str) -> tuple[list[tuple[str, bool]], str | None]:
        """Return `(label, fully_quoted)` pairs for one line, plus an unterminated-shape opener."""
        labels: list[tuple[str, bool]] = []
        index = 0
        while index < len(line):
            for opener, closers in self._SHAPES:
                if not line.startswith(opener, index):
                    continue
                if not (index and self._IDENT_END.search(line[index - 1])):
                    continue
                rest = line[index + len(opener) :]
                quoted = rest.startswith('"')
                search_from = 0
                if quoted:
                    end_quote = rest.find('"', 1)
                    if end_quote == -1:
                        return labels, opener
                    search_from = end_quote + 1
                positions = [rest.find(closer, search_from) for closer in closers]
                best = min((p for p in positions if p != -1), default=-1)
                if best == -1:
                    return labels, opener
                label = rest[:best]
                labels.append((label, quoted and label.endswith('"')))
                closer_len = next(
                    len(closer)
                    for position, closer in zip(positions, closers, strict=True)
                    if position == best
                )
                index += len(opener) + best + closer_len
                break
            else:
                index += 1
        return labels, None

    def run(self, ctx: Context) -> CheckResult:
        findings: list[Finding] = []
        for path in ctx.markdown_files():
            rel = ctx.rel(path)
            inside = False
            diagram: str | None = None
            for number, line in enumerate(ctx.lines(path), start=1):
                stripped = line.strip()
                if stripped.startswith("```"):
                    inside = stripped.startswith("```mermaid")
                    diagram = None
                    continue
                if not inside or not stripped:
                    continue
                if diagram is None:
                    diagram = stripped.split()[0]
                    continue
                if diagram not in self._FLOWCHART:
                    continue
                labels, unterminated = self._labels(line)
                for label, fully_quoted in labels:
                    if not fully_quoted and self._NEEDS_QUOTE.search(label):
                        findings.append(
                            Finding(
                                f"unquoted Mermaid label contains a special character: [{label}]",
                                rel,
                                number,
                            )
                        )
                if unterminated is not None:
                    findings.append(
                        Finding(
                            f"Mermaid node opened with {unterminated!r} is never closed on this "
                            f"line; the diagram does not render",
                            rel,
                            number,
                        )
                    )
        if findings:
            return self.fail(f"{len(findings)} malformed Mermaid labels", findings)
        return self.ok("Mermaid labels well-formed")


class InternalLinkCheck(Check):
    """DOC-004: every relative Markdown link and section reference resolves.

    Section references matter as much as file paths here. The registers cite obligations as
    `docs/architecture/05-AUTHORIZATION.md` section 2; if that section is renumbered, the row now
    points at a different obligation and the reviewer following it reads the wrong rule.

    Four holes were open in this check for as long as it existed. They are recorded rather than
    quietly fixed because the shape of the mistake is more instructive than the fix, and because all
    four were invisible in a green build. `CI_GATES.md` section 9.3 is the long form.

    **A subsection reference was only verified down to its first dot.** A reference to section 2.1
    that did not resolve fell back to asking whether section 2 existed, and passed if it did. So
    `14-ACCEPTANCE-CRITERIA.md` cited `CI_GATES.md` section 2.1 - the authoritative split of the
    `B-07` blocker - through a green build, while no such section had ever been written. The fallback
    was not a rounding error in a formatting check: it removed exactly the references that point at a
    *specific* obligation inside a long document, which is the only kind of citation precise enough
    to settle an argument. 49 dotted references exist, 13 of them to `docs/database/ERD.md`
    section 1.1, which carries the resolution of the `C-16` identity-plane contradiction. A reader
    following one of those to a renumbered section 1 lands on the boolean discriminator ADR-0016
    rejected, with nothing to indicate anything is wrong.

    The demonstration was green throughout, and that is the second half of the lesson. It attacked
    with section 99, which has no dot, so it exercised the exact-match arm and never entered the
    fallback: the test drove the branch that worked, past the branch that did not. A demonstration
    proves behaviour, not association with a check id, so the branches are now driven separately.

    **A continuation reference was not read at all.** "`DEPLOYMENT-ARCHITECTURE.md` section 7 and
    section 12" asserts two sections exist and only the first was verified, in 21 places. The
    second half of such a sentence is where a renumbering lands unnoticed, because the eye checks the
    citation once.

    **Only Markdown was scanned, and most of these citations are not in Markdown.** 182 of them are
    in this pipeline's own source, where they carry more weight than in prose: `spec_ref` on every
    check names the clause the check enforces, and a docstring citation is what tells the next agent
    why a control may not be relaxed. Both broken references found when the source was first scanned
    were in this file, in the paragraphs above - the description of the repair cited two sections that
    did not exist yet. `run.sh` is scanned for the same reason `DOC-007` scans it: the pipeline's own
    output is not exempt from being accurate.

    **The path a citation asserted was discarded before it could be wrong.** The pattern started the
    document path at a word character, so `../architecture/05-AUTHORIZATION.md` was truncated to
    `architecture/05-AUTHORIZATION.md`, which resolves neither relative to the citing file nor to the
    repository root. Every such reference therefore fell through to the basename arm and was verified
    against whichever document carried that name - and 444 citations here are written with a `../`
    prefix, so that was not an edge case but the route by which the entire population was resolved. A
    citation naming the wrong directory could not be reported, because the wrong part was the part
    being thrown away. Both of the ones that existed were in this pipeline's source. Two changes
    close it: the prefix is captured, and the basename arm is no longer offered to a citation written
    as a path, since a path asserts a location and a bare name does not.

    That one compounded the first. A truncated path never reached the `is_relative_to` guard below,
    so no section reference could exercise it, and a check whose safety guard is unreachable from the
    input it guards is a check with a comment where a control should be.

    Three limits are stated rather than left implicit, since an unstated limit in a reference checker
    reads as coverage:

        A target with no numbered headings is skipped. A section number cannot be resolved against
        prose headings either way, and failing on it would fire the moment such a document is cited.

        ADR section references are out of scope. `ADR-0016` section 1 means the first item of the
        numbered decision list, not a heading - ADRs head their sections `## Decision`. There are 238
        such references, so resolving them against headings would produce 238 findings that are all
        wrong. Two things keep them out: they never name a `.md` file, which is what this check
        matches on, and ADRs carry no numbered headings, which is the limit above. Their integrity is
        `OBL-001`'s concern, which reads the verification bullets themselves.

        A bare section number that names no document - "see section 4", "matrix tables section 2 to
        section 12" - is not resolved, and this is the deliberate under-enforcement. There are 263 of
        them. Attributing one to the document it belongs to needs semantics this check does not have:
        five of the eight that do not resolve against the *citing* document are accurate prose about
        another document, including a range, an ADR reference and a continuation split across a line
        wrap. Firing on those five would be a control that fails the build on correct writing, which
        `CI_GATES.md` section 5.3 records as how controls get deleted rather than corrected.
    """

    check_id = "DOC-004"
    title = "Relative links and section references resolve"
    stage = 1
    spec_ref = "AGENTS.md section 3 reading order integrity; CI_GATES.md section 9.3"

    _LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
    # Both spellings, because both are used and the difference is a house style rather than a
    # meaning: `§` in the documents, "section" spelled out in Python source, where a `§` in a
    # docstring is harder to type and harder to grep. A check that read one spelling would cover the
    # documents and miss the pipeline, which is what it did.
    #
    # Backticks are optional. Every citation in the documents wears them and a third of those in the
    # source do not, and a control that a missing pair of backticks walks past is not a control.
    #
    # The leading `../` is captured, and its absence was the third hole. Starting the path at a word
    # character silently truncated `../architecture/05-AUTHORIZATION.md` to
    # `architecture/05-AUTHORIZATION.md`, which resolves as neither a relative nor a root-relative
    # path, so all 448 prefixed citations reached the basename fallback and were verified against
    # whichever document carried that name. Three consequences, none visible in a green build: a
    # citation with a wrong relative path was never reported as wrong, since the wrong part was the
    # part being discarded; the `is_relative_to` guard below could not be reached from a section
    # reference at all, because no `../` ever arrived; and the whole population was verified by
    # basename, which is the weakest arm and the one that cannot distinguish two same-named files.
    _SECTION_REF = re.compile(
        r"`?((?:\.{1,2}/)*[A-Za-z0-9_][A-Za-z0-9_./-]*\.md)`?\s+"
        r"(?:\u00a7\s*|section\s+)([0-9]+(?:\.[0-9]+)*)"
    )
    # A further section attributed to the document just named: "section 7 and section 12",
    # "section 3, section 4 and section 5". Anchored at the position the previous section number
    # ended, so it cannot reach across a table cell boundary or past a second filename - the
    # comma-or-conjunction and the section marker must both sit in between. Longer alternatives
    # first, or ", and" would match on the comma and then fail to find the marker.
    _NEXT_SECTION = re.compile(
        r"\s*(?:,\s*and|,\s*or|,|and|or)\s*(?:\u00a7\s*|section\s+)([0-9]+(?:\.[0-9]+)*)"
    )
    _HEADING = re.compile(r"^#{2,6}\s+([0-9]+(?:\.[0-9]+)*)\.?\s")

    def _sections(self, ctx: Context, path: Path) -> set[str]:
        found: set[str] = set()
        for line in ctx.lines(path):
            match = self._HEADING.match(line)
            if match:
                found.add(match.group(1))
        return found

    def _targets(self, ctx: Context, citing: Path, raw: str) -> list[Path]:
        """Documents a citation could mean, in decreasing order of certainty.

        Relative to the citing file first, which is how every Markdown citation is written and is
        exact. Then relative to the repository root, which is how `AGENTS.md` writes them. Then by
        basename, which is how the pipeline's source writes them - a docstring citing
        `CI_GATES.md` has no directory to be relative to.

        A path that resolves outside the repository is not accepted by either of the first two arms.
        A citation is a claim about this repository's reading order, so `../../../elsewhere.md`
        happening to exist on the machine running the check is not evidence that the reference
        resolves - and a check whose verdict depends on files outside the tree under review is a
        check that passes on one machine and fails on another.

        The basename arm returns every match rather than guessing, so an ambiguous citation is
        reportable as ambiguous instead of being silently resolved to whichever file sorted first.
        `README.md` is the only ambiguous basename here, and no citation names it with a section.

        **The basename arm is not offered to a citation written as a path.** A bare `CI_GATES.md`
        names a document and leaves the location open, so searching by name is what the author meant.
        `../architecture/05-AUTHORIZATION.md` asserts a location, and falling back to the name when
        that assertion is false verifies the section against a document the citation does not
        actually point at - which is the wrong path passing review because the wrong part was the
        part being discarded. 444 citations here carry a `../` prefix. Both that were wrong were in
        this pipeline's own source, and neither was reported until the fallback stopped covering for
        them.
        """
        for candidate in (citing.parent / raw, ctx.root / raw):
            resolved = candidate.resolve()
            if not resolved.is_relative_to(ctx.root):
                continue
            if resolved.exists() and resolved.suffix == ".md":
                return [resolved]
        if "/" in raw:
            return []
        return ctx.markdown_by_name(raw)

    def _section_refs(self, line: str) -> list[tuple[str, list[str]]]:
        """Every (document, sections) claim a line makes, continuations included.

        Sections are grouped under the document rather than returned flat, so a reference to a
        missing file is reported once however many sections it names. A finding list that repeats
        itself is a finding list a reviewer skims.
        """
        refs: list[tuple[str, list[str]]] = []
        for match in self._SECTION_REF.finditer(line):
            sections = [match.group(2)]
            position = match.end()
            while (more := self._NEXT_SECTION.match(line, position)) is not None:
                sections.append(more.group(1))
                position = more.end()
            refs.append((match.group(1), sections))
        return refs

    def _citation_findings(self, ctx: Context, path: Path) -> tuple[list[Finding], int]:
        findings: list[Finding] = []
        checked = 0
        rel = ctx.rel(path)
        for number, line in enumerate(ctx.lines(path), start=1):
            for doc, sections in self._section_refs(line):
                checked += len(sections)
                targets = self._targets(ctx, path, doc)
                if not targets:
                    findings.append(
                        Finding(f"section reference to missing file: {doc}", rel, number)
                    )
                    continue
                if len(targets) > 1:
                    names = ", ".join(sorted(ctx.rel(t) for t in targets))
                    findings.append(
                        Finding(
                            f"{doc} is ambiguous ({names}), so the reference cannot be "
                            f"verified; cite a path",
                            rel,
                            number,
                        )
                    )
                    continue
                known = self._sections(ctx, targets[0])
                if not known:
                    # Target numbers no headings, so a section number cannot be resolved against it
                    # either way. Stated as a limit in the class docstring.
                    continue
                for section in sections:
                    if section in known:
                        continue
                    detail = ""
                    parent = section.split(".")[0]
                    if "." in section and parent in known:
                        detail = (
                            f" \u00a7{parent} exists and the subsection does not, which is the case "
                            "this check used to accept: a reader following the reference lands on a "
                            "different obligation"
                        )
                    findings.append(
                        Finding(
                            f"{doc} has no section {section}; reference points at nothing.{detail}",
                            rel,
                            number,
                        )
                    )
        return findings, checked

    def run(self, ctx: Context) -> CheckResult:
        findings: list[Finding] = []
        links = 0
        for path in ctx.markdown_files():
            rel = ctx.rel(path)
            for number, line in enumerate(ctx.lines(path), start=1):
                for match in self._LINK.finditer(line):
                    target = match.group(1)
                    if target.startswith(("http://", "https://", "mailto:", "#")):
                        continue
                    links += 1
                    resolved = (path.parent / target.split("#", 1)[0]).resolve()
                    if not resolved.exists():
                        findings.append(Finding(f"link target missing: {target}", rel, number))

        citations = 0
        scanned = [*ctx.markdown_files(), *ctx.pipeline_sources()]
        for path in scanned:
            found, checked = self._citation_findings(ctx, path)
            findings.extend(found)
            citations += checked

        if findings:
            return self.fail(f"{len(findings)} broken references", findings)
        return self.ok(
            f"{links} relative links and {citations} section references resolve "
            f"across {len(scanned)} files"
        )


class SecretScanCheck(Check):
    """SEC-SCAN: no credential-shaped string reaches a tracked file.

    Numbered `DOC-005` when it was written, and renamed because it is not a document check: it scans
    every tracked file, and a reader who saw `DOC-005` in a stage-1 failure would look for a Markdown
    defect. The `DOC` sequence therefore skips 5. That gap is deliberate and recorded here, since the
    alternative - renumbering `DOC-006` and `DOC-007` down - would silently repoint every citation of
    those two ids in this repository.

    `AGENTS.md` section 5 lists committing a secret as a never, and is explicit that an expired
    credential in a test fixture still counts. That clause is the reason this check does not accept
    "it is only a fixture" as an exemption: the value of a leaked credential is not the access it
    currently grants but the pattern of reuse it reveals.

    The patterns are shaped to catch real credential formats rather than any high-entropy string.
    A scanner that fires on documentation prose gets disabled in a week, which is the failure mode
    `CI_GATES.md` section 5.3 describes for over-eager controls.
    """

    check_id = "SEC-SCAN"
    title = "No credential-shaped string in a tracked file"
    stage = 1
    spec_ref = "AGENTS.md section 5; CI_GATES.md section 3 stage 1, section 5.4"

    _PATTERNS: tuple[tuple[str, re.Pattern[str], bool], ...] = (
        # (label, pattern, subject to placeholder filtering)
        #
        # The third element is the important one. A structurally distinctive pattern - `AKIA` followed
        # by exactly 16 uppercase alphanumerics, a PEM header, a three-part JWT - is high confidence on
        # its shape alone, so it is reported regardless of what the value looks like. Only the generic
        # "something called password is assigned a string" pattern gets placeholder filtering, because
        # that one matches ordinary documentation constantly.
        #
        # This is why the canonical AWS example key is still reported. A scanner cannot know that a
        # well-formed key is the one from the vendor's documentation rather than a live credential, and
        # the failure directions are not symmetric: a false positive costs a reviewer thirty seconds,
        # a false negative costs a credential.
        ("AWS access key id", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), False),
        ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b"), False),
        ("GitLab personal access token", re.compile(r"\bglpat-[A-Za-z0-9_\-]{20,}\b"), False),
        ("Slack token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"), False),
        ("Stripe secret key", re.compile(r"\b(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,}\b"), False),
        ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b"), False),
        ("PEM private key block", re.compile(r"-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----"), False),
        (
            "JSON Web Token",
            re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b"),
            False,
        ),
        (
            "PostgreSQL URL with inline password",
            re.compile(r"postgres(?:ql)?://[^\s:@/]+:([^\s:@/]+)@"),
            True,
        ),
        ("Redis URL with inline password", re.compile(r"redis://[^\s:@/]*:([^\s:@/]+)@"), True),
        (
            "assigned secret literal",
            # The keyword may carry a prefix or suffix. Writing this as `\b(?:password|...)` - the
            # obvious form - silently misses `DB_PASSWORD`, `USER_API_KEY` and every other prefixed
            # name, because `\b` does not match between an underscore and a letter. Since prefixed
            # names are the common real-world shape, that form would have left the most likely case
            # unscanned while looking correct.
            #
            # The value must be a quoted string. An earlier form captured any token of eight
            # characters or more after `[:=]`, which fired on schema vocabulary - `password_hash =
            # models.CharField(max_length=255)` and an enum member `PASSWORD = "..."` - and would have
            # forced a suppression marker into the identity models. A credential is assigned a string
            # literal; a column definition is not, so the quoted form is both narrower and truer.
            re.compile(
                r"(?i)(?:^|[^A-Za-z0-9])[A-Za-z0-9_]*"
                r"(?:password|passwd|secret|api[_-]?key|access[_-]?token|private[_-]?key"
                r"|client[_-]?secret|auth[_-]?token|bearer)"
                r"[A-Za-z0-9_]*\s*[:=]\s*[\"']([^\"'\s]{8,})[\"']"
            ),
            True,
        ),
        (
            "assigned secret in environment form",
            # The unquoted `KEY=value` shape is how a real credential most often arrives, in a `.env`
            # file or a shell export. It is separated from the quoted form so the quoted pattern can
            # require a string literal while this one is anchored to a credential-shaped value: a
            # base64/hexurl alphabet, at least sixteen characters, to the end of the line. Code such as
            # `models.CharField(max_length=255)` contains punctuation outside that alphabet and cannot
            # match, so the two patterns together catch secrets without firing on schema definitions.
            re.compile(
                r"(?i)(?:^|[^A-Za-z0-9])[A-Za-z0-9_]*"
                r"(?:password|passwd|secret|api[_-]?key|access[_-]?token|private[_-]?key"
                r"|client[_-]?secret|auth[_-]?token|bearer)"
                r"[A-Za-z0-9_]*\s*=\s*([A-Za-z0-9+/_\-]{16,})\s*$"
            ),
            True,
        ),
    )

    # A placeholder is recognised by shape, not by an allowlist of files. That distinction is the
    # whole design: an allowlisted path is a hole an attacker can aim for, whereas a value that looks
    # like `your-api-key-here` is safe to ignore wherever it appears. The patterns are full-match
    # against the captured value, so `hunter2hunter2` is never mistaken for a placeholder because it
    # happens to contain a common word.
    _PLACEHOLDER_PATTERNS: tuple[re.Pattern[str], ...] = (
        re.compile(r"(?i)^x{3,}$"),
        re.compile(r"^\.{3,}$"),
        re.compile(r"^<[^>]*>$"),
        re.compile(r"^\$\{[^}]*\}$"),
        re.compile(r"^\$[A-Z_][A-Z0-9_]*$"),
        re.compile(r"^\{\{[^}]*\}\}$"),
        re.compile(r"(?i)^(?:change[_-]?me|placeholder|example|redacted|dummy|fake|todo|tbd)$"),
        re.compile(r"(?i)^(?:none|null|unset|empty|n/?a)$"),
        # `your-api-key-here`, `my_secret_here`, `replace-with-real-key`, and similar instructions
        # to a reader. Anchored, so a real credential containing the word "your" is still reported.
        re.compile(r"(?i)^(?:your|my|the|a|some|real|actual|valid)[_\-\s][\w\-\s]*$"),
        re.compile(r"(?i)^(?:replace|insert|enter|set|add|put)[_\-\s][\w\-\s]*$"),
        re.compile(r"(?i)^[\w\-]*(?:here|goes[_\-]here|placeholder|example|sample)$"),
        # Repeated single character, e.g. `aaaaaaaa` or `00000000`, used in illustrations.
        re.compile(r"^(.)\1{5,}$"),
    )

    @classmethod
    def _is_placeholder(cls, value: str) -> bool:
        stripped = value.strip()
        return any(pattern.match(stripped) for pattern in cls._PLACEHOLDER_PATTERNS)

    _SCAN_SUFFIXES = frozenset(
        {
            ".md",
            ".py",
            ".yml",
            ".yaml",
            ".json",
            ".toml",
            ".ini",
            ".cfg",
            ".sh",
            ".env",
            ".sql",
            ".txt",
        }
    )
    _EXCLUDED_DIRS = frozenset({".git", ".monkeycode-tmp-files", "node_modules", "__pycache__"})

    def _files(self, ctx: Context) -> list[Path]:
        found: list[Path] = []
        for path in sorted(ctx.root.rglob("*")):
            if not path.is_file():
                continue
            parts = path.relative_to(ctx.root).parts
            if not self._EXCLUDED_DIRS.isdisjoint(parts):
                continue
            if path.suffix.lower() in self._SCAN_SUFFIXES:
                found.append(path)
        return found

    def run(self, ctx: Context) -> CheckResult:
        findings: list[Finding] = []
        scanned = self._files(ctx)
        for path in scanned:
            rel = ctx.rel(path)
            try:
                text = ctx.text(path)
            except UnicodeDecodeError:
                continue
            for number, line in enumerate(text.splitlines(), start=1):
                for label, pattern, filtered in self._PATTERNS:
                    match = pattern.search(line)
                    if not match:
                        continue
                    captured = match.group(1) if match.groups() else match.group(0)
                    if filtered and self._is_placeholder(captured):
                        continue
                    findings.append(Finding(f"{label} detected", rel, number))
        if findings:
            return self.fail(f"{len(findings)} candidate secrets", findings)
        return self.ok(f"{len(scanned)} files scanned, no credential-shaped strings")


class ProhibitedClaimCheck(Check):
    """DOC-006: no document claims a test passes or a gate is operational.

    This is the check that enforces `AGENTS.md` section 5's second addition - "never mark a control
    operational because it is written down" - and `TEST_STRATEGY.md` section 1's commitment that
    nothing in `docs/testing/` may be described as satisfied.

    It is narrow on purpose. It looks for claims of *current* status about tests and gates, and it
    ignores prohibitions, definitions of what would constitute passing, and sentences that state
    the absence. A broader pattern would fire on the very sentences that keep the documents honest.
    """

    check_id = "DOC-006"
    title = "No document claims an unimplemented test or gate is operational"
    stage = 1
    spec_ref = "AGENTS.md section 5; TEST_STRATEGY.md section 1; CI_GATES.md section 2"

    _CLAIMS: tuple[tuple[str, re.Pattern[str]], ...] = (
        (
            "test suite described as currently passing",
            re.compile(
                r"(?i)\b(?:all|every|the)\s+(?:register\s+)?(?:tests?|suites?|checks?)\s+"
                r"(?:currently\s+)?(?:pass|passes|passing|are\s+green|is\s+green)\b"
            ),
        ),
        (
            "gate described as operational",
            re.compile(
                r"(?i)\bgates?\s+(?:are|is)\s+(?:now\s+)?(?:operational|enforced|live|active)\b"
            ),
        ),
        (
            "coverage claimed",
            re.compile(r"(?i)\b(?:coverage|the\s+suite)\s+is\s+(?:complete|satisfied|met)\b"),
        ),
    )

    _NEGATED = re.compile(
        r"(?i)\b(?:not|never|no|nothing|cannot|can\s+not|until|before|would|must|may\s+not"
        r"|prohibited|forbidden|refuses?|unless|once|when)\b"
    )

    def run(self, ctx: Context) -> CheckResult:
        findings: list[Finding] = []
        for path in ctx.markdown_files():
            rel = ctx.rel(path)
            for number, line in enumerate(ctx.lines(path), start=1):
                for label, pattern in self._CLAIMS:
                    if pattern.search(line) and not self._NEGATED.search(line):
                        findings.append(Finding(f"{label}: {line.strip()[:100]}", rel, number))
        if findings:
            return self.fail(f"{len(findings)} unsupported status claims", findings)
        return self.ok("no document claims unimplemented coverage")


CHECKS: tuple[Check, ...] = (
    DocEncodingCheck(),
    DocFenceCheck(),
    MermaidLabelCheck(),
    InternalLinkCheck(),
    SecretScanCheck(),
    ProhibitedClaimCheck(),
)
