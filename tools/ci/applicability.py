"""Derived applicability: SPECIFIED, APPLICABLE, EVIDENCED.

The registers specify. This module decides which specified rows are currently due, given the
packages that actually exist. It does not decide whether evidence exists — that is `ARC-014`, and
`ARC-014` stays INERT until a protected test directory exists.

Fail closed. A missing map, an unmapped register id, an unknown capability, a duplicate rule or a
bad evidence reference is a build failure, not a silent not-due. The alternative is an exemption
that looks like an implementation.
"""

from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .framework import Context, Finding

MAP_PATH = Path("tools") / "ci" / "baseline" / "applicability.json"
REGISTER_ID = re.compile(r"^(TEN|PRM|INT|SEC)-\d{3}$")
RANGE_ID = re.compile(r"^((?:TEN|PRM|INT|SEC)-(\d{3})):((?:TEN|PRM|INT|SEC)-(\d{3}))$")
PROTECTED_EVIDENCE = (
    "tests/security",
    "tests/tenancy",
    "tests/authorization",
    "tests/integrity",
    "tests/architecture",
)


class ApplicabilityError(Exception):
    """The map cannot be used. Callers turn this into a failed check, never a skip."""

    def __init__(self, findings: list[Finding]) -> None:
        self.findings = findings
        super().__init__("; ".join(f.message for f in findings))


@dataclass(frozen=True)
class Capability:
    name: str
    detect: str
    path: str = ""
    app: str = ""
    module: str = ""
    symbols: tuple[str, ...] = ()


@dataclass(frozen=True)
class ClauseRule:
    """One clause of a compound obligation.

    A register row like PRM-059 states two independent security properties: a revoked session cannot
    be reused, and a credential change invalidates the others. One is implemented now and the other
    is not. Treating the row as a single unit forces a choice between two lies: mark it due and let
    one test make the untested clause green, or mark it not-due and let the implemented clause go
    unevidenced. A clause carries its own capability trigger, so each half is truthful on its own.

    ``label`` is ``None`` for the single-clause form, which keeps the plain ``when``/``evidence``
    mapping and its bare register-id citation unchanged.
    """

    label: str | None
    when: tuple[str, ...]
    evidence: str


@dataclass(frozen=True)
class ObligationRule:
    obligation_id: str
    when: tuple[str, ...]
    evidence: str
    clauses: tuple[ClauseRule, ...] = ()

    def clause_rules(self) -> tuple[ClauseRule, ...]:
        if self.clauses:
            return self.clauses
        return (ClauseRule(label=None, when=self.when, evidence=self.evidence),)


@dataclass(frozen=True)
class ApplicabilityMap:
    capabilities: dict[str, Capability]
    rules: dict[str, ObligationRule]


def map_file(ctx: Context) -> Path:
    return ctx.root / MAP_PATH


def load_map(ctx: Context) -> ApplicabilityMap:
    path = map_file(ctx)
    rel = ctx.rel(path)
    if not path.is_file():
        raise ApplicabilityError(
            [
                Finding(
                    "canonical applicability map is missing; unmapped obligations cannot be treated "
                    "as not-due",
                    rel,
                )
            ]
        )
    try:
        raw = json.loads(ctx.text(path))
    except json.JSONDecodeError as exc:
        raise ApplicabilityError([Finding(f"applicability map is not JSON: {exc}", rel)]) from exc
    if not isinstance(raw, dict):
        raise ApplicabilityError([Finding("applicability map root must be an object", rel)])
    return _parse_map(raw, rel)


def _parse_map(raw: dict[str, Any], rel: str) -> ApplicabilityMap:
    findings: list[Finding] = []
    capabilities = _parse_capabilities(raw.get("capabilities"), rel, findings)
    rules = _parse_rules(raw.get("rules"), capabilities, rel, findings)
    if findings:
        raise ApplicabilityError(findings)
    return ApplicabilityMap(capabilities=capabilities, rules=rules)


def _parse_capabilities(raw: object, rel: str, findings: list[Finding]) -> dict[str, Capability]:
    if not isinstance(raw, dict) or not raw:
        findings.append(Finding("capabilities object is missing or empty", rel))
        return {}
    known_detect = {
        "package_substance",
        "installed_app",
        "file",
        "domains_module",
        "migration_module",
        "symbol",
    }
    parsed: dict[str, Capability] = {}
    for name, spec in raw.items():
        if not isinstance(name, str) or not name:
            findings.append(Finding("capability name must be a non-empty string", rel))
            continue
        if not isinstance(spec, dict):
            findings.append(Finding(f"capability {name!r} must be an object", rel))
            continue
        detect = str(spec.get("detect", ""))
        if detect not in known_detect:
            findings.append(
                Finding(
                    f"capability {name!r} names detector {detect!r}, which the engine does not "
                    "implement; unknown mapping fails closed",
                    rel,
                )
            )
            continue
        if detect == "symbol" and not _valid_symbols(spec.get("symbols")):
            findings.append(
                Finding(
                    f"capability {name!r} uses the symbol detector but declares no usable symbols; "
                    "an empty symbol detector never becomes present, which would silently exempt "
                    "every obligation it gates",
                    rel,
                )
            )
            continue
        parsed[name] = Capability(
            name=name,
            detect=detect,
            path=str(spec.get("path", "")),
            app=str(spec.get("app", "")),
            module=str(spec.get("module", "")),
            symbols=tuple(str(item) for item in spec.get("symbols", [])),
        )
    return parsed


def _valid_symbols(raw: object) -> bool:
    return (
        isinstance(raw, list) and bool(raw) and all(isinstance(item, str) and item for item in raw)
    )


def _parse_rules(
    raw: object,
    capabilities: dict[str, Capability],
    rel: str,
    findings: list[Finding],
) -> dict[str, ObligationRule]:
    if not isinstance(raw, list) or not raw:
        findings.append(Finding("rules must be a non-empty array", rel))
        return {}
    rules: dict[str, ObligationRule] = {}
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            findings.append(Finding(f"rules[{index}] must be an object", rel))
            continue
        ids = _expand_ids(item.get("ids"), rel, index, findings)
        has_clauses = "clauses" in item
        when_raw = item.get("when", [])
        if has_clauses:
            if "when" in item or "evidence" in item:
                findings.append(
                    Finding(
                        f"rules[{index}] mixes top-level when/evidence with clauses; a compound "
                        "obligation must carry its trigger on each clause, or one clause could "
                        "inherit another's evidence",
                        rel,
                    )
                )
            when: tuple[str, ...] = ()
            evidence = ""
        elif not isinstance(when_raw, list) or not all(isinstance(c, str) and c for c in when_raw):
            findings.append(
                Finding(f"rules[{index}].when must be an array of capability names", rel)
            )
            when = ()
            evidence = ""
        else:
            when = tuple(str(c) for c in when_raw)
            for name in when:
                if name not in capabilities:
                    findings.append(
                        Finding(
                            f"rules[{index}] requires capability {name!r}, which is not declared; "
                            "unknown mapping fails closed",
                            rel,
                        )
                    )
            evidence = str(item.get("evidence", ""))
            if evidence and not _evidence_allowed(evidence):
                findings.append(
                    Finding(
                        f"rules[{index}] evidence {evidence!r} is not a protected test directory",
                        rel,
                    )
                )
        clauses = _parse_clauses(item.get("clauses"), capabilities, rel, index, findings)
        for obligation_id in ids:
            previous = rules.get(obligation_id)
            if previous is not None:
                findings.append(
                    Finding(
                        f"{obligation_id} is claimed by two rules; a duplicate mapping is an "
                        "ambiguous exemption",
                        rel,
                    )
                )
                continue
            rules[obligation_id] = ObligationRule(obligation_id, when, evidence, clauses)
    return rules


def _parse_clauses(
    raw: object,
    capabilities: dict[str, Capability],
    rel: str,
    index: int,
    findings: list[Finding],
) -> tuple[ClauseRule, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list) or not raw:
        findings.append(Finding(f"rules[{index}].clauses must be a non-empty array", rel))
        return ()
    clauses: list[ClauseRule] = []
    seen: set[str] = set()
    for clause_index, clause in enumerate(raw):
        where = f"rules[{index}].clauses[{clause_index}]"
        if not isinstance(clause, dict):
            findings.append(Finding(f"{where} must be an object", rel))
            continue
        label = clause.get("label", "")
        if not isinstance(label, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", label):
            findings.append(Finding(f"{where}.label must be a lower_snake_case token", rel))
            continue
        if label in seen:
            findings.append(Finding(f"{where}.label {label!r} is duplicated", rel))
            continue
        seen.add(label)
        when_raw = clause.get("when", [])
        if not isinstance(when_raw, list) or not all(isinstance(c, str) and c for c in when_raw):
            findings.append(Finding(f"{where}.when must be an array of capability names", rel))
            continue
        clause_when = tuple(str(c) for c in when_raw)
        for name in clause_when:
            if name not in capabilities:
                findings.append(
                    Finding(
                        f"{where} requires capability {name!r}, which is not declared; unknown "
                        "mapping fails closed",
                        rel,
                    )
                )
        clause_evidence = str(clause.get("evidence", ""))
        if not clause_evidence or not _evidence_allowed(clause_evidence):
            findings.append(
                Finding(
                    f"{where}.evidence {clause_evidence!r} is not a protected test directory",
                    rel,
                )
            )
            continue
        clauses.append(ClauseRule(label=label, when=clause_when, evidence=clause_evidence))
    return tuple(clauses)


def _expand_ids(raw: object, rel: str, index: int, findings: list[Finding]) -> list[str]:
    if not isinstance(raw, list) or not raw:
        findings.append(Finding(f"rules[{index}].ids must be a non-empty array", rel))
        return []
    found: list[str] = []
    for item in raw:
        if not isinstance(item, str):
            findings.append(Finding(f"rules[{index}].ids entries must be strings", rel))
            continue
        range_match = RANGE_ID.match(item)
        if range_match:
            left, start, right, end = range_match.groups()
            prefix = left.split("-")[0]
            if prefix != right.split("-")[0]:
                findings.append(Finding(f"rules[{index}] range {item!r} mixes prefixes", rel))
                continue
            if int(start) > int(end):
                findings.append(Finding(f"rules[{index}] range {item!r} is reversed", rel))
                continue
            found.extend(f"{prefix}-{n:03d}" for n in range(int(start), int(end) + 1))
            continue
        if not REGISTER_ID.match(item):
            findings.append(Finding(f"rules[{index}] id {item!r} is not a TEN/PRM/INT/SEC id", rel))
            continue
        found.append(item)
    return found


def _evidence_allowed(evidence: str) -> bool:
    return evidence in PROTECTED_EVIDENCE or evidence.startswith("docs/testing/")


def present_capabilities(ctx: Context, loaded: ApplicabilityMap) -> set[str]:
    return {name for name, cap in loaded.capabilities.items() if _detect(ctx, cap)}


def _detect(ctx: Context, cap: Capability) -> bool:
    if cap.detect == "package_substance":
        return _package_substance(ctx.root / cap.path) if cap.path else False
    if cap.detect == "file":
        return (ctx.root / cap.path).is_file() if cap.path else False
    if cap.detect == "domains_module":
        name = cap.module or cap.path
        return _package_substance(ctx.root / "domains" / name) if name else False
    if cap.detect == "migration_module":
        # A migration module under named root, e.g. `platform_core` or `domains`. The schema
        # capabilities are split by root so that the platform-core primitives landing does not make
        # every business-domain obligation due on the same day.
        if not cap.path:
            return False
        return bool(ctx.migration_modules_under(ctx.root / cap.path))
    if cap.detect == "symbol":
        return _symbols_present(ctx.root / cap.path, cap.symbols) if cap.path else False
    if cap.detect == "installed_app":
        return bool(cap.app) and cap.app in _installed_apps(ctx)
    raise ApplicabilityError(
        [Finding(f"unhandled detector {cap.detect!r} for {cap.name}", ctx.rel(map_file(ctx)))]
    )


def _package_substance(path: Path) -> bool:
    if not path.is_dir():
        return False
    return any(
        child.is_file() and child.suffix == ".py" and child.name != "__init__.py"
        for child in path.iterdir()
    )


def _symbols_present(path: Path, symbols: tuple[str, ...]) -> bool:
    """True when every named symbol is defined at the module's top level.

    This is the fine-grained replacement for ``package_substance``. ``package_substance`` is true
    for any non-empty package, so a module with one stub file activates every obligation mapped to
    the package even when the specific primitive those obligations test does not exist. Naming the
    symbols makes applicability track the implemented primitive rather than the directory.

    Only top-level definitions count. A symbol defined inside a function or a class is not a
    module-level primitive a caller can import, and treating it as present would let a private
    helper satisfy an obligation that expects a public interface. Syntax that does not parse yields
    absent rather than an error: a module the detector cannot read is not evidence of a primitive.
    """
    if not symbols or not path.is_file():
        return False
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (SyntaxError, UnicodeDecodeError):
        return False
    defined: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            defined.add(node.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    defined.add(target.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            defined.add(node.target.id)
    return all(symbol in defined for symbol in symbols)


def _installed_apps(ctx: Context) -> frozenset[str]:
    """The app packages wired into the running system.

    ``INSTALLED_APPS`` names an app either by package (``django.contrib.auth``) or by its config
    class (``platform_core.tenancy.apps.TenancyConfig``). A capability declared against the package
    must match both spellings, or wiring an app through its config class would read as absent and
    silently exempt its obligations. Only the literal list is read; an import or a computed list is
    treated as declaring nothing, which fails closed.
    """
    path = ctx.root / "config" / "settings" / "base.py"
    if not path.is_file():
        return frozenset()
    try:
        tree = ast.parse(ctx.text(path))
    except SyntaxError:
        return frozenset()
    found: list[str] = []
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if not any(isinstance(t, ast.Name) and t.id == "INSTALLED_APPS" for t in node.targets):
            continue
        if isinstance(node.value, ast.List):
            for elt in node.value.elts:
                if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                    found.append(elt.value)
    normalized: set[str] = set()
    for entry in found:
        normalized.add(entry)
        if ".apps." in entry:
            normalized.add(entry.split(".apps.", 1)[0])
    return frozenset(normalized)


def applicable_clauses(
    obligation_id: str, loaded: ApplicabilityMap, present: set[str]
) -> list[ClauseRule]:
    """Clauses whose every required capability is present. Empty means the row is not yet due."""
    rule = loaded.rules.get(obligation_id)
    if rule is None:
        raise ApplicabilityError(
            [
                Finding(
                    f"{obligation_id} has no applicability mapping; missing mapping fails closed",
                    str(MAP_PATH),
                )
            ]
        )
    return [
        clause for clause in rule.clause_rules() if all(name in present for name in clause.when)
    ]


def specified_clauses(
    obligation_id: str, loaded: ApplicabilityMap, present: set[str]
) -> list[ClauseRule]:
    applicable = set(applicable_clauses(obligation_id, loaded, present))
    return [
        clause for clause in loaded.rules[obligation_id].clause_rules() if clause not in applicable
    ]


def is_applicable(obligation_id: str, loaded: ApplicabilityMap, present: set[str]) -> bool:
    return bool(applicable_clauses(obligation_id, loaded, present))


def mapped_ids(loaded: ApplicabilityMap) -> set[str]:
    return set(loaded.rules)


def referenced_capabilities(loaded: ApplicabilityMap) -> set[str]:
    """Every capability some obligation clause depends on.

    A present capability that no rule references is an implemented primitive no register obligation
    exercises. Reporting it is the fail-closed direction of the map: a capability cannot be switched
    on silently, because switching it on is what makes its obligations due.
    """
    return {
        name
        for rule in loaded.rules.values()
        for clause in rule.clause_rules()
        for name in clause.when
    }


def evidence_is_protected(evidence: str) -> bool:
    """True when evidence names a protected test directory.

    Applicable obligations must be evidenced by executable tests, not prose. ``docs/testing/`` is a
    permitted evidence path for the map's syntax, but an obligation that is *due* cannot discharge
    itself against a document, so ``APP-001`` requires a protected directory for those.
    """
    return evidence in PROTECTED_EVIDENCE


def register_obligation_ids(rows: list[Any]) -> set[str]:
    return {row.id for row in rows if row.id.startswith(("TEN-", "PRM-", "INT-", "SEC-"))}
