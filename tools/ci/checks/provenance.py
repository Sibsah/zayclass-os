"""Provenance of the repository baseline, resolved against git's own ref storage.

This module exists because of a defect found by reading, not by any check: the sign-off record in
`docs/architecture/14-ACCEPTANCE-CRITERIA.md` section 7 recorded the Architecture Baseline approval
against a commit reference that does not exist in this repository, and `B-06` was recorded Closed on
the strength of it. `DOC-004` resolves document and section citations, so the citation half of that
document is checked; a git ref is a different resolver and nothing resolved it.

Why that is a control and not a tidiness matter. PD-030 makes the repository the permanent record, and
a sign-off is the one record whose entire value is that it names a verifiable state. An approval
anchored to a ref that resolves to nothing is indistinguishable, to every later reader, from an
approval anchored to something real - and it is worse than an unsigned record, because it reads as
provenance. The specific harm is that the eleven prohibitions in `AGENTS.md` section 5 are enforced
against a baseline; if the baseline cannot be resolved, "what changed since approval" has no answer.

Scope is deliberately narrow, and the narrowness is the design rather than a limitation admitted
afterwards. This module reads exactly one thing: a canonical provenance field. Ordinary prose is not
scanned for anything ref-shaped, because a branch or tag name is just a path-like word and half the
nouns in this repository would qualify. `architecture/2026-09-03-baseline` still appears in
`13-CONTRADICTIONS-AND-ASSUMPTIONS.md` and in this repository's history as the ref that was found to be
false; a check that turned every historical mention into a required ref would make recording the defect
impossible, which is the failure mode `CI_GATES.md` section 5.3 describes - a control that fires on
accurate writing gets removed.

The canonical field has two forms, and the pair is what makes the ordering honest. A baseline anchor
cannot resolve inside the commit that introduces it: the tag is created after the commit exists, so a
document requiring its own anchor to resolve could never be committed in a green state. The pending
form states the approved anchor before the tag exists; the plain form states it afterwards. Neither is
a place to hide:

    Baseline-Ref            The anchor must be well-formed, must be a tag, must be unambiguous, and
                            must resolve. A missing or unresolvable ref is a failure.
    Baseline-Ref-Pending    The anchor is approved and not yet created. It must be well-formed and a
                            tag, it must NOT already resolve - a pending field over an existing tag is
                            a stale record - and it is admissible only under the bootstrap gate below.

So the sequence that produced this repository's baseline is checkable at every step, and the step that
would otherwise be invisible - promoting the field once the tag exists - is the step the build demands.

The bootstrap gate, and why it is three conditions rather than a switch. A transitional state that is
merely tolerated becomes a permanent bypass, because nothing ever forces the transition to end. So the
pending form is admissible only while all three of these hold, and each one is checked:

    B-06 is recorded Open        The row that requires an anchor must be the row that is still open.
                                 Checked as *Open*, not as "not Closed", so deleting the row or
                                 rewording its state does not widen the gate - an unparseable state is
                                 refused for the same reason a missing one is.
    No baseline anchor resolves  Pending is the state before the first tag exists. Once any anchor in
                                 this repository resolves, a pending field is not a bootstrap, it is a
                                 second baseline being introduced beside an established one.
    The bootstrap is attributed  A `Baseline-Bootstrap-Authority` field naming who authorised it and
                                 when, in the sign-off record, next to the anchor it authorises.

The second condition is the one that cannot be talked around, and it is worth being exact about why.
It reads git's object storage, not a document: to keep a pending field admissible after the tag exists,
an agent must delete the tag, which is a destructive act against the ref store rather than an edit to
prose. The first condition is a document field and so is the third, and the third is attribution rather
than access control - an agent with commit access can write a name and a date. Recording that plainly is
the point, because a check described as preventing something it cannot prevent is worse than an absent
one: it earns trust it has not got. What the third condition buys is that a pending anchor written on an
agent's own initiative is distinguishable, in the diff, from one written under a recorded authorisation,
and `PD-030` makes the repository the place that record lives.

An environment variable was considered for the third condition and refused. A gate whose authorisation
is an exported flag is a gate whose authorisation is one line of shell, invisible in the diff and
unavailable to a later reader - which is the failure this module exists to correct, restated in a
different file.

Tags, not branches. `CI_GATES.md` section 7 requires linear history and no force push, neither of which
makes a branch immutable: a branch is a pointer that is supposed to move. Anchoring a signed approval to
one records where development got to, not what was approved. A commit SHA in the document would be
immutable and is refused for a different reason - the document is committed by the commit it would have
to name, so the SHA cannot be known when the text is written, and any attempt produces either a lie or
an amend.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar

from ..framework import Check, CheckResult, Context, Finding

# Object ids, both hash algorithms git supports. The sha256 arm is not speculative generosity: a
# repository created with `--object-format=sha256` writes 64 hex characters into exactly these files,
# and a check that rejected them would report a well-formed ref as corrupt.
_OID = re.compile(r"\A[0-9a-f]{40}(?:[0-9a-f]{24})?\Z")

_SYMREF = re.compile(r"\Aref:\s*(\S+)\Z")

# Characters and shapes `git check-ref-format` refuses. Reimplemented rather than shelled out to,
# because the alternative is `subprocess` in a gate: the stage-1 SAST rules refuse a partial executable
# path and an unpinned argv, so invoking git would need a suppression marker, and `CFG-002` holds the
# line that a suppression inside the pipeline is a worked example of how to silence it. Reading refs off
# the filesystem needs no such exemption, and it makes every demonstration in this file hermetic - a
# synthetic ref store is built in a temporary directory with no git binary in the loop.
_REF_FORBIDDEN = re.compile(r"[\000-\040\177 ~^:?*\[\\]")


@dataclass(frozen=True)
class Anchor:
    """One canonical provenance field, as written."""

    key: str
    ref: str
    path: str
    line: int

    @property
    def required_to_resolve(self) -> bool:
        return self.key == "Baseline-Ref"


@dataclass(frozen=True)
class BootstrapCondition:
    """One condition the pending form is admissible under, with the reason it does or does not hold.

    Three of these rather than one flag, and each carries its own message, because "the bootstrap is
    not authorised" tells an agent to find the switch while "B-06 is recorded Closed, so the
    bootstrap is over" tells it what it actually did wrong.
    """

    name: str
    holds: bool
    detail: str


class RefStore:
    """Read-only view of a repository's ref storage.

    Loose refs and `packed-refs` are both read, because git may hold a tag in either and a check that
    knew about only one would report a real tag as missing after a `git gc`. Ambiguity between the two
    is reported rather than silently preferred: git prefers the loose file, and a repository where the
    two disagree is one where the answer depends on which layer you asked.
    """

    def __init__(self, root: Path) -> None:
        self._root = root
        self._git_dir = self._locate(root)
        self._packed: dict[str, str] | None = None

    @staticmethod
    def _locate(root: Path) -> Path | None:
        candidate = root / ".git"
        if candidate.is_dir():
            return candidate
        if candidate.is_file():
            # A worktree or submodule checkout: `.git` is a file holding `gitdir: <path>`.
            try:
                text = candidate.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                return None
            for line in text.splitlines():
                if line.startswith("gitdir:"):
                    target = Path(line.partition(":")[2].strip())
                    resolved = target if target.is_absolute() else root / target
                    return resolved if resolved.is_dir() else None
        return None

    @property
    def present(self) -> bool:
        return self._git_dir is not None

    def _packed_refs(self) -> dict[str, str]:
        if self._packed is None:
            found: dict[str, str] = {}
            if self._git_dir is not None:
                path = self._git_dir / "packed-refs"
                if path.is_file():
                    try:
                        text = path.read_text(encoding="utf-8")
                    except (OSError, UnicodeDecodeError):
                        text = ""
                    for line in text.splitlines():
                        # `^<oid>` lines peel an annotated tag to its commit. Skipped: this store
                        # answers "does the ref resolve", and peeling is a question about the object
                        # graph, which section 9's limits paragraph records as out of scope.
                        if not line or line.startswith(("#", "^")):
                            continue
                        oid, _, name = line.partition(" ")
                        if _OID.match(oid) and name:
                            found[name.strip()] = oid
            self._packed = found
        return self._packed

    def _loose(self, ref: str) -> str | None:
        if self._git_dir is None:
            return None
        path = self._git_dir / ref
        if not path.is_file():
            return None
        try:
            content = path.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeDecodeError):
            return None
        return content or None

    def exists(self, ref: str) -> bool:
        return self._loose(ref) is not None or ref in self._packed_refs()

    def resolve(self, ref: str, depth: int = 0) -> tuple[str | None, str | None]:
        """`(oid, problem)`. Exactly one is populated.

        Symbolic refs are followed to a bounded depth. A cycle is a corrupt store rather than a
        missing ref, and saying so is the difference between a reviewer checking the tag and a
        reviewer checking the repository.
        """
        if self._git_dir is None:
            return None, "no git metadata in this working tree, so no ref can be resolved"
        if depth > 5:
            return (
                None,
                f"{ref} resolves through more than five symbolic refs; the store is corrupt",
            )

        loose = self._loose(ref)
        packed = self._packed_refs().get(ref)

        if loose is not None:
            symref = _SYMREF.match(loose)
            if symref:
                return self.resolve(symref.group(1), depth + 1)
            if not _OID.match(loose):
                return None, f"{ref} contains {loose[:32]!r}, which is not an object id"
            if packed is not None and packed != loose:
                return None, (
                    f"{ref} is defined twice and the two disagree: loose {loose[:12]}, packed "
                    f"{packed[:12]}. git would prefer the loose file, so the anchor's meaning "
                    "depends on which layer is read"
                )
            return loose, None

        if packed is not None:
            return packed, None
        return None, f"{ref} does not exist in this repository"


def validate_ref_name(ref: str) -> str | None:
    """`None` when `ref` is a fully-qualified, immutable, well-formed ref. Otherwise the reason.

    The order of the tests is the order a reader needs them in: fully qualified, then the right kind
    of ref, then the character rules. A bare `zayclass-pre-code-baseline-v1` fails on the first, and
    the message says what to write instead, because "malformed" on its own sends the reader to git's
    manual for a rule this project has already decided.
    """
    if not ref:
        return "the field is empty; a provenance anchor with no ref is a field that records nothing"
    if not ref.startswith("refs/"):
        return (
            f"{ref!r} is not fully qualified. A short name is resolved by git through a search order "
            "that depends on what else exists, so it is not a provenance anchor. Write "
            "refs/tags/<name>"
        )
    if ref.startswith("refs/heads/"):
        return (
            f"{ref!r} is a branch. A branch is a pointer that is meant to move, so it records where "
            "development reached rather than what was approved. An immutable baseline is a tag: "
            "refs/tags/<name>"
        )
    if not ref.startswith("refs/tags/"):
        return (
            f"{ref!r} is neither a tag nor a branch. Baseline provenance is a tag, per this module's "
            "opening note: refs/tags/<name>"
        )
    name = ref[len("refs/tags/") :]
    if not name:
        return "refs/tags/ with no tag name"

    # git check-ref-format, restated. Each clause is a shape git itself refuses, so a ref that passes
    # here is one `git tag` can actually create - the alternative is a check that accepts a ref no
    # repository can hold.
    if _REF_FORBIDDEN.search(ref):
        return (
            f"{ref!r} contains a character git refuses in a ref name: a control character, a space, "
            "or one of ~ ^ : ? * [ backslash"
        )
    if ".." in ref or "@{" in ref or "//" in ref:
        return f"{ref!r} contains '..', '@{{' or '//', all of which git refuses in a ref name"
    if ref.endswith((".", "/", ".lock")):
        return f"{ref!r} ends with '.', '/' or '.lock', which git refuses in a ref name"
    if any(component.startswith(".") for component in ref.split("/")):
        return f"{ref!r} has a path component starting with '.', which git refuses in a ref name"
    return None


class BaselineProvenanceCheck(Check):
    """PRV-001: every authoritative baseline anchor is a tag that resolves in this repository.

    Five judgements, and each one is a defect this repository either had or was one edit away from.

    A required anchor that does not resolve. The recorded defect: section 7 named
    `architecture/2026-09-03-baseline`, no such ref has ever existed here, and `B-06` was Closed
    citing it.

    An anchor that is not an immutable tag. A branch name reads like provenance and is not one, and a
    short name is resolved through git's search order, so what it means depends on what else exists in
    the repository at the moment someone asks.

    A pending anchor whose tag now exists. This is the direction that would otherwise rot silently.
    Once the tag is created the pending field is a false statement about the present, and the same
    green build that would have accepted it is the one that would let `B-06` sit Open forever with its
    condition already met. A ref of that name which exists but does not resolve is the same finding
    rather than a bootstrap: the pending form asserts the tag has not been created, and a corrupt or
    dangling ref file means the name is occupied.

    A pending anchor outside the bootstrap. The pending form exists because the sequence that creates a
    baseline cannot be done in one commit, and a transitional state that is merely tolerated is a
    permanent bypass with a polite name. The three conditions in this module's opening note are checked
    every run: `B-06` Open, no anchor resolving anywhere, and a `Baseline-Bootstrap-Authority` field
    recorded beside the anchor. The second is the load-bearing one, because it is the only one an agent
    cannot satisfy by writing prose - keeping a pending field admissible after the tag exists requires
    deleting the tag from the ref store. The third is attribution and is described as attribution: an
    agent with commit access can write a name and a date, and what the field buys is that doing so is
    a visible line in a diff rather than an unexamined default.

    `B-06` recorded Closed with no resolving anchor. `B-06`'s own row requires a named person, a date
    and a commit. The first two are prose and cannot be machine-checked; the third is the one that can
    be, and it is the one that was false. This clause is the founder instruction "do not close it
    merely because the tag name appears in prose" written as configuration rather than as trust.

    One distinction is drawn deliberately and is the answer to the self-referential hash problem. The
    baseline is a tag over one commit; the documents that record its provenance are edited by later
    commits, and those later commits are not the baseline. So this check never asserts that the tag
    points at `HEAD`, and it must not be changed to: the promotion of the pending field to
    `Baseline-Ref` is itself a post-baseline administrative commit, so a check demanding
    `tag == HEAD` would be unsatisfiable in exactly the commit that closes the bootstrap. What is
    asserted is that the anchor resolves. Whether the tagged tree is the approved one is a human
    review question - `CI_GATES.md` section 6 - and moving the tag to make a later commit "the
    baseline" is the act `AGENTS.md` section 5 would call rewriting the record.

    What it does not do, stated so a reader does not infer more: it verifies that the ref resolves to
    an object id, not what that object contains. No check can answer whether the tagged state is the
    one a founder meant to approve, because a check has no access to intent. It also does not read
    prose: a ref cited in a sentence is not an anchor, and `13-CONTRADICTIONS-AND-ASSUMPTIONS.md`
    keeping the false ref on record must never be what turns the build red.
    """

    check_id = "PRV-001"
    title = "Baseline provenance anchors are tags that resolve"
    stage = 1
    spec_ref = (
        "14-ACCEPTANCE-CRITERIA.md section 6 and section 7; PRODUCT_DECISIONS.md PD-030; "
        "CI_GATES.md section 7"
    )

    # The canonical field. Narrow by construction: a structured key, a colon, and a value that ends at
    # the cell boundary. `(?:\A|\||`|\s)` keeps `Not-A-Baseline-Ref:` from matching, and nothing in
    # ordinary prose looks like this - which is the whole reason the field exists rather than a pattern
    # over words that resemble refs.
    _FIELD = re.compile(
        r"(?:\A|\||`|\s)(Baseline-Ref(?:-Pending)?)\s*:\s*`?([^`|\n]*?)`?\s*(?=\||\Z)"
    )

    # The attribution field for the bootstrap. Same shape as the anchor field, and required to carry
    # something: a key with an empty value is a field somebody added to satisfy a check.
    _AUTHORITY = re.compile(
        r"(?:\A|\||`|\s)Baseline-Bootstrap-Authority\s*:\s*([^|\n]*?)\s*(?=\||\Z)"
    )

    _SIGN_OFF_DOCUMENT: ClassVar[tuple[str, ...]] = (
        "docs",
        "architecture",
        "14-ACCEPTANCE-CRITERIA.md",
    )

    def _anchors(self, ctx: Context) -> list[Anchor]:
        found: list[Anchor] = []
        for doc in ctx.markdown_files():
            # Documents of record are exempt for the same reason as in `PRE-002`: an ADR states the
            # situation at the time of the decision, and the contradictions log preserves superseded
            # positions on purpose. Neither may be required to cite a ref that resolves today.
            if ctx.is_document_of_record(doc):
                continue
            rel = ctx.rel(doc)
            for number, line in enumerate(ctx.lines(doc), start=1):
                for key, value in self._FIELD.findall(line):
                    found.append(Anchor(key, value.strip(), rel, number))
        return found

    def _b06_state(self, ctx: Context) -> str | None:
        """The state cell of the `B-06` row, or `None` if there is no readable row.

        `None` covers both a missing document and a missing row, and the two are one answer on
        purpose: either way the state cannot be read, and the bootstrap gate below refuses an
        unreadable state for the same reason it refuses a Closed one. Returning `""` for a deleted row
        - which this did - made deleting the row report as a state of `''`, so the message a reader got
        named a value that is not in the document.
        """
        path = ctx.root.joinpath(*self._SIGN_OFF_DOCUMENT)
        if not path.exists():
            return None
        for line in ctx.lines(path):
            if not line.startswith("| `B-06`"):
                continue
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) >= 5:
                return cells[4]
        return None

    def _authority(self, ctx: Context) -> str:
        """The recorded bootstrap authorisation, from the sign-off record only.

        Read from the sign-off record and nowhere else. An authorisation written into some other
        document would be an authorisation the signed record does not carry, and the whole point of the
        field is that it sits next to the anchor it authorises.
        """
        path = ctx.root.joinpath(*self._SIGN_OFF_DOCUMENT)
        if not path.exists():
            return ""
        for line in ctx.lines(path):
            match = self._AUTHORITY.search(line)
            if match:
                return match.group(1).strip().strip("`").strip()
        return ""

    def _bootstrap(self, ctx: Context, any_resolved: bool) -> list[BootstrapCondition]:
        """The three conditions the pending form is admissible under.

        Returned in full rather than as a boolean, so a failure names the condition that does not hold.
        An agent told only "not authorised" goes looking for the switch; an agent told "B-06 is
        recorded Closed, so the bootstrap has ended" has been told what it actually did.
        """
        state = self._b06_state(ctx)
        if state is None:
            b06_detail = "the sign-off record has no B-06 row, so its state cannot be read"
            b06_open = False
        elif state.startswith("**Open"):
            b06_detail = "B-06 is Open"
            b06_open = True
        else:
            b06_detail = (
                f"B-06 is recorded {state[:40]!r}, not Open. The pending form is the state before the "
                "baseline exists; once B-06 is not Open the bootstrap has ended"
            )
            b06_open = False

        authority = self._authority(ctx)
        return [
            BootstrapCondition("B-06 is Open", b06_open, b06_detail),
            BootstrapCondition(
                "no baseline anchor resolves",
                not any_resolved,
                (
                    "no anchor in this repository resolves"
                    if not any_resolved
                    else "a baseline anchor already resolves, so a pending anchor beside it is a "
                    "second baseline rather than a bootstrap"
                ),
            ),
            BootstrapCondition(
                "bootstrap authority is recorded",
                bool(authority),
                (
                    f"authorised by {authority}"
                    if authority
                    else "no Baseline-Bootstrap-Authority field in the sign-off record. This is "
                    "attribution, not access control: an agent with commit access can write one, "
                    "and the point is that writing it is visible in the diff"
                ),
            ),
        ]

    def run(self, ctx: Context) -> CheckResult:
        sign_off = ctx.root.joinpath(*self._SIGN_OFF_DOCUMENT)
        if not sign_off.exists():
            return self.fail(
                "sign-off record missing",
                [Finding("the document holding the baseline anchor is absent", ctx.rel(sign_off))],
            )

        anchors = self._anchors(ctx)
        store = RefStore(ctx.root)
        findings: list[Finding] = []

        in_sign_off = [a for a in anchors if a.path == ctx.rel(sign_off)]
        if not in_sign_off:
            findings.append(
                Finding(
                    "the authoritative sign-off record cites no baseline anchor. A signed approval "
                    "with no resolvable repository state is the defect this check was written for: "
                    "there is no answer to what changed since approval",
                    ctx.rel(sign_off),
                )
            )
        distinct = {a.ref for a in in_sign_off}
        if len(distinct) > 1:
            findings.append(
                Finding(
                    "the sign-off record cites more than one baseline anchor "
                    f"({', '.join(sorted(distinct))}). Two anchors are no anchor: a reader cannot "
                    "tell which state was approved",
                    ctx.rel(sign_off),
                    min(a.line for a in in_sign_off),
                )
            )

        # Scoped to the sign-off record, because `B-06` is a judgement about the authoritative
        # anchor. An anchor written into some other document is still validated - a malformed ref is
        # malformed wherever it sits - but it may not be what lets `B-06` be Closed, or a row could
        # be closed on an anchor recorded somewhere the sign-off never points at.
        resolved: list[str] = []
        pending: list[Anchor] = []
        # Every anchor that resolves, wherever it is written. The bootstrap condition below is about
        # whether a baseline exists at all, and a resolving anchor in some other document means one
        # does - narrowing this to the sign-off record would leave a pending field admissible beside
        # an established baseline recorded elsewhere.
        resolved_anywhere = False
        for anchor in anchors:
            authoritative = anchor.path == ctx.rel(sign_off)
            problem = validate_ref_name(anchor.ref)
            if problem is not None:
                findings.append(Finding(f"{anchor.key}: {problem}", anchor.path, anchor.line))
                continue

            short = anchor.ref[len("refs/tags/") :]
            if store.exists(f"refs/heads/{short}"):
                findings.append(
                    Finding(
                        f"{anchor.key} names the tag {anchor.ref}, but a branch refs/heads/{short} "
                        "also exists. The short name is ambiguous, and git's tie-break is not a "
                        "provenance decision",
                        anchor.path,
                        anchor.line,
                    )
                )
                continue

            oid, failure = store.resolve(anchor.ref)
            if oid is not None:
                resolved_anywhere = True
            if anchor.required_to_resolve:
                if oid is None:
                    findings.append(
                        Finding(
                            f"Baseline-Ref does not resolve: {failure}. An approval anchored to a "
                            "ref that resolves to nothing reads as provenance and is not",
                            anchor.path,
                            anchor.line,
                        )
                    )
                elif authoritative:
                    resolved.append(f"{anchor.ref} -> {oid[:12]}")
            elif oid is not None:
                findings.append(
                    Finding(
                        f"Baseline-Ref-Pending names {anchor.ref}, which now resolves to "
                        f"{oid[:12]}. The tag exists, so the field is a false statement about the "
                        "present: promote it to Baseline-Ref",
                        anchor.path,
                        anchor.line,
                    )
                )
            elif store.exists(anchor.ref):
                # Exists and does not resolve. Treated as a defect rather than as "no tag yet",
                # because the pending form asserts the tag has not been created and a ref of that
                # name is sitting in the store. Without this clause a ref file holding a symbolic
                # cycle, or anything that is not an object id, would leave the pending field
                # admissible while the name was occupied - a corrupt store reported as a bootstrap.
                findings.append(
                    Finding(
                        f"Baseline-Ref-Pending names {anchor.ref}, and a ref of that name exists but "
                        f"does not resolve: {failure}. The pending form states the tag has not been "
                        "created; something is there. Repair the store, then promote the field",
                        anchor.path,
                        anchor.line,
                    )
                )
            else:
                pending.append(anchor)

        # The bootstrap gate. Evaluated only when a pending anchor is actually present, so a
        # repository past the bootstrap is never asked to keep satisfying its conditions - and a
        # repository inside it cannot stay there by leaving the conditions unexamined.
        bootstrap = self._bootstrap(ctx, resolved_anywhere)
        if pending:
            for condition in bootstrap:
                if condition.holds:
                    continue
                for anchor in pending:
                    findings.append(
                        Finding(
                            f"Baseline-Ref-Pending names {anchor.ref} outside the authorised "
                            f"bootstrap: {condition.detail}. The pending form is transitional, not "
                            "an exemption; section 7's own note states the three conditions it is "
                            "admissible under",
                            anchor.path,
                            anchor.line,
                        )
                    )

        pending_refs = sorted({a.ref for a in pending if a.path == ctx.rel(sign_off)})
        state = self._b06_state(ctx)
        if state is not None and state.startswith("**Closed"):
            if pending_refs:
                findings.append(
                    Finding(
                        "B-06 is recorded Closed while the baseline anchor is still "
                        f"Baseline-Ref-Pending ({', '.join(pending_refs)}). A tag name in prose is "
                        "not a tag",
                        ctx.rel(sign_off),
                    )
                )
            if not resolved:
                findings.append(
                    Finding(
                        "B-06 is recorded Closed and no baseline anchor resolves. Its row requires a "
                        "named person, a date and a commit; the commit is the one requirement a check "
                        "can verify, and it is the one that was false",
                        ctx.rel(sign_off),
                    )
                )

        if findings:
            return self.fail(f"{len(findings)} baseline provenance defects", findings)

        where = "git metadata present" if store.present else "no git metadata"
        parts = [f"{len(anchors)} anchors in {len(ctx.markdown_files())} documents"]
        if resolved:
            parts.append("resolved: " + ", ".join(resolved))
        if pending_refs:
            parts.append(
                "pending under authorised bootstrap ("
                + "; ".join(c.detail for c in bootstrap)
                + "): "
                + ", ".join(pending_refs)
            )
        parts.append(where)
        return self.ok("; ".join(parts))


CHECKS: tuple[Check, ...] = (BaselineProvenanceCheck(),)
