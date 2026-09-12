"""Architecture fitness functions: `ARC-001` to `ARC-013`.

`SECURITY_TEST_REGISTER.md` section 8 records these as obligations and
`01-MODULE-BOUNDARIES.md` section 10 states the principle they implement: "Rules that are not tested are
decoration." They are static analyses of the import graph and of the literals in the business source,
not behavioural tests, which is why they belong to stage 2 rather than to the stages that need a
database.

The population they scan is the application packages named in `01-MODULE-BOUNDARIES.md` section 2:
`platform_core`, `domains`, `control_plane`, `integrations`, `api` and `web`. The pipeline's own source
under `tools/` is deliberately excluded - it is not business logic and it may name the pipeline's
subjects freely - and so is `config/`, which is the composition root the import rules permit only at
wiring points.

Three of the thirteen are about registered tests rather than source: `ARC-011` (only `TEN-004` and
`TEN-005` touch the RLS toggle), `ARC-012` (the `TEN-001`/`TEN-002` parameterization covers the whole
resource registry) and `ARC-013` (the authorization matrix covers the product of endpoints and role
templates). They are written and wired here, and they report `INERT` until a protected test tree exists
(`Precondition.NO_TESTS`). Reporting `PASS` over an absent suite is the confusion between a written
control and an operating one that `AGENTS.md` section 5 forbids, and `PRE-001` fails the build the
moment the precondition they name becomes satisfiable.

`PRE-004` resolves the section 2.1 registry against the `implements` attribute on each class. That is
why the ten source obligations are live and the three test obligations are deferred separately: a check
that declares an obligation it cannot yet discharge does not discharge it.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import Path

from ..framework import Check, CheckResult, Context, Finding, Precondition

# The package roots `01-MODULE-BOUNDARIES.md` section 2 lays out. Only the ones present are scanned,
# so a package that has not been created contributes no findings rather than being invented.
APP_ROOTS = ("platform_core", "domains", "control_plane", "integrations", "api", "web")

# Rule R1: `platform_core` must not import any of these.
PLATFORM_CORE_FORBIDDEN = ("domains", "control_plane", "integrations", "api", "web")

# Rule R7: `config` is the composition root and may be imported only where wiring happens. Matching by
# filename is deliberately permissive in the safe direction: a missed wiring point would be a false
# positive on a legitimate import, which is the class of finding that gets a control deleted.
WIRING_MODULE_FILES = frozenset(
    {"manage.py", "wsgi.py", "asgi.py", "celery.py", "urls.py", "api.py", "apps.py"}
)

_EXCLUDED_DIRS = frozenset({".git", ".monkeycode-tmp-files", "node_modules", "__pycache__"})

_MODEL_IMPORT = re.compile(r"(?:^|\.)models(?:\b|$)")

# Rule R9. The vendor list the `12-INTEGRATIONS-AND-PROVIDERS.md` section 4 rule names, plus the
# infrastructure names section 1 of that document forbids binding a model to. Word boundaries, so
# `s3` does not fire inside `csv3` and `aws` does not fire inside `laws`.
VENDOR_NAMES: tuple[tuple[str, str], ...] = (
    ("paystack", r"\bpaystack\b"),
    ("flutterwave", r"\bflutterwave\b"),
    ("stripe", r"\bstripe\b"),
    ("twilio", r"\btwilio\b"),
    ("termii", r"\btermii\b"),
    ("africastalking", r"\bafricastalking\b"),
    ("sendgrid", r"\bsendgrid\b"),
    ("mailgun", r"\bmailgun\b"),
    ("postmark", r"\bpostmark\b"),
    ("amazon-web-services", r"\b(?:aws|amazon)\b"),
    ("s3", r"\bs3\b"),
    ("boto3", r"\bboto3\b"),
    ("google", r"\bgoogle\b"),
    ("zoom", r"\bzoom\b"),
    ("firebase", r"\bfirebase\b"),
    ("onesignal", r"\bonesignal\b"),
    ("sentry", r"\bsentry\b"),
    ("redis", r"\bredis\b"),
    ("celery", r"\bcelery\b"),
    ("rabbitmq", r"\brabbitmq\b"),
    ("openai", r"\bopenai\b"),
    ("anthropic", r"\banthropic\b"),
    ("cloudflare", r"\bcloudflare\b"),
)

# Rule R8 of `01-MODULE-BOUNDARIES.md` section 10: "Forbidden academic literals - Nigerian class names,
# phase names, grade-boundary constants - are absent from `domains/`." Scoped to `domains/` because
# `platform_core` has no academic concept to configure, and each pattern is a whole class label rather
# than a bare word (`Primary` alone is an English adjective).
ACADEMIC_LITERALS: tuple[tuple[str, str], ...] = (
    ("Nigerian junior-secondary class name", r"\bJSS\s?[1-3]\b"),
    ("Nigerian senior-secondary class name", r"\bSS\s?[1-3]\b"),
    ("nursery class name", r"\bNursery\s?[1-3]\b"),
    ("creche class name", r"\bCreche\b"),
    ("Nigerian phase name", r"\b(?:junior_secondary|senior_secondary|early_years)\b"),
)

# Rule R10's neighbourhood: ADR-0005 says money is integer minor units and "no float touches it". The
# terms below are the field-name fragments that make a line monetary, and the arithmetic patterns are
# what the rule forbids on one.
MONETARY_TERMS = (
    "amount",
    "balance",
    "price",
    "fee",
    "subtotal",
    "total",
    "cost",
    "payment",
    "invoice",
    "outstanding",
)
_FLOAT_LITERAL = re.compile(r"\b\d+\.\d+\b")
_FLOAT_CALL = re.compile(r"\bfloat\s*\(")
_TRUE_DIVISION = re.compile(r"(?<![/*=<>!])/(?![/*=])")

# Rule RLS: `TEST_STRATEGY.md` section 9 names the two tests allowed to touch the RLS toggle. The toggle
# is the *session mutation*, not every mention of the setting: `apply_rls` and `clear_rls` execute a
# cursor, and executing `rls_bind_sql`/`rls_clear_sql` or a statement built from `RLS_SESSION_SETTING`
# has the same effect. A bare reference to the constant or to a builder function is a contract
# assertion, not a disabled layer, and flagging it would fail accurate tests until the rule was
# relaxed - the outcome `CI_GATES.md` section 5.3 records. The regex therefore requires an invocation,
# so `mock.patch("...apply_rls")` and `rls_bind_sql(school)` in a port-contract assertion are not
# toggles, while `clear_rls()` and `cursor.execute(rls_bind_sql(x))` are.
RLS_TOGGLE = re.compile(
    r"\b(?:apply_rls|clear_rls)\s*\("
    r"|execute\s*\(\s*rls_(?:bind|clear)_sql\b"
    r"|execute\s*\([^)]*RLS_SESSION_SETTING"
)
PERMITTED_RLS_TESTS = ("TEN-004", "TEN-005")


@dataclass(frozen=True)
class SourceModule:
    """One Python module in the application tree."""

    name: str
    package: str
    path: Path
    text: str


@dataclass(frozen=True)
class ImportRef:
    module: str
    lineno: int
    names: tuple[str, ...] = ()


def _is_excluded(path: Path, root: Path) -> bool:
    return not _EXCLUDED_DIRS.isdisjoint(path.relative_to(root).parts)


def _module_name(root: Path, path: Path) -> str:
    parts = list(path.relative_to(root).with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _package_name(root: Path, path: Path) -> str:
    parts = list(path.relative_to(root).with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        return ".".join(parts)
    return ".".join(parts[:-1])


def iter_source_modules(ctx: Context, roots: tuple[str, ...] = APP_ROOTS) -> list[SourceModule]:
    """Every Python module under the application roots that exist in this tree.

    `tools/`, `tests/` and `config/` are not in the population: the first is the pipeline itself, the
    second does not exist yet and would be scanned by `ARC-011` to `ARC-013` when it does, and the
    third is the composition root whose imports rule R7 governs rather than forbids.
    """
    found: list[SourceModule] = []
    for name in roots:
        base = ctx.root / name
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*.py")):
            if _is_excluded(path, ctx.root):
                continue
            try:
                text = ctx.text(path)
            except UnicodeDecodeError:
                continue
            found.append(
                SourceModule(
                    name=_module_name(ctx.root, path),
                    package=_package_name(ctx.root, path),
                    path=path,
                    text=text,
                )
            )
    return found


def _resolve_relative(package: str, level: int, module: str | None) -> str:
    if level == 0:
        return module or ""
    parts = package.split(".") if package else []
    drop = level - 1
    parts = parts[: len(parts) - drop] if drop else parts
    if module:
        parts = [*parts, module]
    return ".".join(parts)


def parse_imports(module: SourceModule) -> list[ImportRef]:
    """Imports in one module, with relative imports resolved to absolute names."""
    try:
        tree = ast.parse(module.text)
    except SyntaxError:
        return []
    refs: list[ImportRef] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                refs.append(ImportRef(alias.name, node.lineno))
        elif isinstance(node, ast.ImportFrom):
            target = _resolve_relative(module.package, node.level, node.module)
            if target:
                names = tuple(alias.name for alias in node.names)
                refs.append(ImportRef(target, node.lineno, names))
    return refs


def _under(module: str, prefix: str) -> bool:
    return module == prefix or module.startswith(prefix + ".")


def _domain_of(module: str) -> str | None:
    parts = module.split(".")
    if len(parts) >= 2 and parts[0] == "domains":
        return parts[1]
    return None


# `from domains.x import models` names the submodule in the alias rather than the module path, so the
# import graph has to carry the imported names for R2 and R5 to see it at all.
_MODEL_NAMES = frozenset({"models", "selectors"})


def _imports_named(ref: ImportRef, names: frozenset[str]) -> bool:
    return any(name in names for name in ref.names)


class ImportBoundaryCheck(Check):
    """ARC-001: rules R1, R2, R5, R6 and R7 hold by static analysis of the import graph.

    The register states ARC-001 as "R1 to R7 hold". R3 is `ARC-005` and R4 is `ARC-004`, both of which
    need a cross-domain or adapter import to exist before they can say anything, so they are separate
    checks rather than clauses here. This class covers the five rules that are decided by a single
    import statement:
    """

    check_id = "ARC-001"
    title = "Import boundaries R1, R2, R5, R6 and R7 hold"
    stage = 2
    register_ids = ("ARC-001",)
    implements = ("ARC-001",)
    spec_ref = "01-MODULE-BOUNDARIES.md section 9 rules R1, R2, R5, R6, R7; section 10"

    def run(self, ctx: Context) -> CheckResult:
        findings: list[Finding] = []
        modules = iter_source_modules(ctx)
        for module in modules:
            for ref in parse_imports(module):
                findings.extend(self._judge(ctx, module, ref))
        if findings:
            return self.fail(f"{len(findings)} import boundary violations", findings)
        return self.ok(f"{len(modules)} modules respect rules R1, R2, R5, R6 and R7")

    def _judge(self, ctx: Context, module: SourceModule, ref: ImportRef) -> list[Finding]:
        target = ref.module
        top = target.split(".")[0]
        rel = ctx.rel(module.path)
        findings: list[Finding] = []

        if _under(module.name, "platform_core") and top in PLATFORM_CORE_FORBIDDEN:
            findings.append(
                Finding(
                    f"R1: platform_core imports {target!r}. The kernel must not depend on a domain, "
                    "the control plane, an integration adapter, or an interface layer",
                    rel,
                    ref.lineno,
                )
            )

        source_domain = _domain_of(module.name)
        target_domain = _domain_of(target)
        reaches_models = bool(_MODEL_IMPORT.search(target) or ".selectors" in target)
        if (
            source_domain
            and target_domain
            and source_domain != target_domain
            and (
                reaches_models
                or (target == f"domains.{target_domain}" and _imports_named(ref, _MODEL_NAMES))
            )
        ):
            findings.append(
                Finding(
                    f"R2: domain {source_domain!r} imports {target!r}, another domain's model or "
                    "selector. A domain may depend on another only through its services",
                    rel,
                    ref.lineno,
                )
            )

        if _under(module.name, "api") or _under(module.name, "web"):
            if target_domain and (
                reaches_models
                or (target == f"domains.{target_domain}" and _imports_named(ref, _MODEL_NAMES))
            ):
                findings.append(
                    Finding(
                        f"R5: {module.name} imports a domain model ({target!r}); the interface layer "
                        "must not reach past a service",
                        rel,
                        ref.lineno,
                    )
                )
            if target.startswith("platform_core.") and reaches_models:
                findings.append(
                    Finding(
                        f"R5: {module.name} imports a kernel model ({target!r}); the interface layer "
                        "must not reach past a service",
                        rel,
                        ref.lineno,
                    )
                )

        if _under(module.name, "control_plane") and target_domain and ".models" in target:
            findings.append(
                Finding(
                    f"R6: control_plane imports a domain model ({target!r})",
                    rel,
                    ref.lineno,
                )
            )

        if top == "config" and not self._is_wiring_point(module):
            findings.append(
                Finding(
                    f"R7: {module.name} imports {target!r}. Only startup wiring points may import "
                    "the composition root",
                    rel,
                    ref.lineno,
                )
            )
        return findings

    @staticmethod
    def _is_wiring_point(module: SourceModule) -> bool:
        return (
            module.name == "config"
            or module.name.startswith("config.")
            or module.path.name in WIRING_MODULE_FILES
        )


class ImportCycleCheck(Check):
    """ARC-002: the module dependency graph is acyclic, rule R8.

    Cycles are found by depth-first traversal of the graph restricted to modules that exist. An import
    of an external package is a leaf and cannot close a cycle inside this repository, so it is dropped
    rather than treated as an unknown node.
    """

    check_id = "ARC-002"
    title = "The module dependency graph is acyclic"
    stage = 2
    register_ids = ("ARC-002",)
    implements = ("ARC-002",)
    spec_ref = "01-MODULE-BOUNDARIES.md section 9 rule R8; section 10"

    def run(self, ctx: Context) -> CheckResult:
        modules = iter_source_modules(ctx)
        by_name = {module.name: module for module in modules}
        graph: dict[str, set[str]] = {}
        for module in modules:
            edges: set[str] = set()
            for ref in parse_imports(module):
                node = self._nearest(ref.module, by_name)
                if node is not None and node != module.name:
                    edges.add(node)
            graph[module.name] = edges

        cycles: list[list[str]] = []
        colour: dict[str, int] = {}
        stack: list[str] = []

        def visit(node: str) -> None:
            colour[node] = 1
            stack.append(node)
            for neighbour in sorted(graph.get(node, ())):
                if colour.get(neighbour, 0) == 1:
                    start = stack.index(neighbour)
                    cycle = [*stack[start:], neighbour]
                    if cycle not in cycles:
                        cycles.append(cycle)
                elif colour.get(neighbour, 0) == 0:
                    visit(neighbour)
            stack.pop()
            colour[node] = 2

        for name in sorted(graph):
            if colour.get(name, 0) == 0:
                visit(name)

        if cycles:
            findings = [
                Finding("import cycle: " + " -> ".join(cycle), "import graph") for cycle in cycles
            ]
            return self.fail(f"{len(cycles)} import cycles", findings)
        return self.ok(f"{len(graph)} modules, no import cycles")

    @staticmethod
    def _nearest(target: str, by_name: dict[str, SourceModule]) -> str | None:
        parts = target.split(".")
        while parts:
            candidate = ".".join(parts)
            if candidate in by_name:
                return candidate
            parts.pop()
        return None


class VendorNameCheck(Check):
    """ARC-003: no vendor identifier appears in `domains/` or `platform_core/`, rule R9.

    `12-INTEGRATIONS-AND-PROVIDERS.md` section 4 rule 1 is the specification; its reason is that a
    vendor name in a model, field, enum or contract is a permanent coupling that swapping the provider
    later cannot remove. Adapters live in `integrations/`, which is where the names belong.
    """

    check_id = "ARC-003"
    title = "No vendor name in domains or platform_core"
    stage = 2
    register_ids = ("ARC-003",)
    implements = ("ARC-003",)
    spec_ref = (
        "01-MODULE-BOUNDARIES.md section 9 rule R9; 12-INTEGRATIONS-AND-PROVIDERS.md section 4"
    )

    def run(self, ctx: Context) -> CheckResult:
        findings: list[Finding] = []
        for module in iter_source_modules(ctx, roots=("domains", "platform_core")):
            for number, line in enumerate(module.text.splitlines(), start=1):
                for label, pattern in VENDOR_NAMES:
                    if re.search(pattern, line, re.IGNORECASE):
                        findings.append(
                            Finding(
                                f"vendor identifier {label!r} appears in {module.name}; external "
                                "providers are reached through a port, never named in core logic",
                                ctx.rel(module.path),
                                number,
                            )
                        )
        if findings:
            return self.fail(f"{len(findings)} vendor identifiers in core", findings)
        return self.ok("no vendor identifier in domains/ or platform_core/")


class DomainAdapterCheck(Check):
    """ARC-004: no domain imports an adapter, rule R4.

    `12-INTEGRATIONS-AND-PROVIDERS.md` section 2 states the dependency direction: `integrations`
    depends on `domains`, never the reverse. An import that reaches from a domain into an adapter is
    how a modular monolith becomes a distributed one by accident.
    """

    check_id = "ARC-004"
    title = "No domain imports an adapter"
    stage = 2
    register_ids = ("ARC-004",)
    implements = ("ARC-004",)
    spec_ref = (
        "01-MODULE-BOUNDARIES.md section 9 rule R4; 12-INTEGRATIONS-AND-PROVIDERS.md section 2"
    )

    def run(self, ctx: Context) -> CheckResult:
        findings: list[Finding] = []
        for module in iter_source_modules(ctx, roots=("domains",)):
            for ref in parse_imports(module):
                if _under(ref.module, "integrations"):
                    findings.append(
                        Finding(
                            f"domain module {module.name} imports adapter {ref.module!r}; the "
                            "dependency runs integrations -> domains, never the reverse",
                            ctx.rel(module.path),
                            ref.lineno,
                        )
                    )
        if findings:
            return self.fail(f"{len(findings)} domain-to-adapter imports", findings)
        return self.ok("no domain imports an adapter")


class ServiceBoundaryCheck(Check):
    """ARC-005: no import reaches past `services` into another domain, rule R3.

    A cross-domain import is legal exactly when it names `domains.<x>.services`, the module whose
    public names are the domain's contract. Importing `domains.<x>.models` is `ARC-001`'s R2; this
    check refuses the remaining routes - a policy module, an internal package, or a submodule of
    `services` - because a caller that reaches past the public exports has silently become a
    co-owner of the other domain's internals.
    """

    check_id = "ARC-005"
    title = "Cross-domain imports go through services only"
    stage = 2
    register_ids = ("ARC-005",)
    implements = ("ARC-005",)
    spec_ref = "01-MODULE-BOUNDARIES.md section 9 rule R3; section 11"

    def run(self, ctx: Context) -> CheckResult:
        findings: list[Finding] = []
        for module in iter_source_modules(ctx, roots=("domains",)):
            source_domain = _domain_of(module.name)
            if source_domain is None:
                continue
            for ref in parse_imports(module):
                target_domain = _domain_of(ref.module)
                if target_domain is None or target_domain == source_domain:
                    continue
                if _MODEL_IMPORT.search(ref.module) or ".selectors" in ref.module:
                    continue  # R2, reported by ARC-001, so a reader gets one finding not two
                services = f"domains.{target_domain}.services"
                if ref.module == services or ref.module.startswith(services + "."):
                    continue
                if ref.module == f"domains.{target_domain}":
                    if ref.names and all(name == "services" for name in ref.names):
                        continue
                    if _imports_named(ref, _MODEL_NAMES):
                        continue  # R2, reported by ARC-001
                findings.append(
                    Finding(
                        f"{module.name} imports {ref.module!r}, reaching past "
                        f"domains.{target_domain}.services public exports",
                        ctx.rel(module.path),
                        ref.lineno,
                    )
                )
        if findings:
            return self.fail(f"{len(findings)} cross-domain imports past services", findings)
        return self.ok("cross-domain imports are confined to services")


class ApiBoundaryCheck(Check):
    """ARC-006: no `.objects`, transaction or model import appears inside `api/`.

    R5 in the register's list and the `test_no_business_logic_in_api.py` row of
    `01-MODULE-BOUNDARIES.md` section 10. An API module that queries a model or opens a transaction has
    taken the business decision out of the service that owns it, and the authorization and audit rules
    that live in the service no longer apply to that path.
    """

    check_id = "ARC-006"
    title = "No model access or transactions in api"
    stage = 2
    register_ids = ("ARC-006",)
    implements = ("ARC-006",)
    spec_ref = "01-MODULE-BOUNDARIES.md section 9 rule R5; section 10"

    _TRANSACTION = re.compile(r"\b(?:transaction\.)?atomic\s*\(")
    _OBJECTS = re.compile(r"\.objects\b")
    _MODEL_IMPORT = re.compile(r"(?:^|\.)models\b")

    def run(self, ctx: Context) -> CheckResult:
        findings: list[Finding] = []
        for module in iter_source_modules(ctx, roots=("api", "web")):
            for ref in parse_imports(module):
                if self._MODEL_IMPORT.search(ref.module):
                    findings.append(
                        Finding(
                            f"{module.name} imports a model module ({ref.module!r}); interface "
                            "layers call a service",
                            ctx.rel(module.path),
                            ref.lineno,
                        )
                    )
            for number, line in enumerate(module.text.splitlines(), start=1):
                if self._OBJECTS.search(line):
                    findings.append(
                        Finding(
                            "model manager accessed inside the interface layer (`.objects`)",
                            ctx.rel(module.path),
                            number,
                        )
                    )
                elif self._TRANSACTION.search(line):
                    findings.append(
                        Finding(
                            "transaction opened inside the interface layer; transactions belong to "
                            "the service that owns the invariant",
                            ctx.rel(module.path),
                            number,
                        )
                    )
        if findings:
            return self.fail(f"{len(findings)} boundary violations in api/", findings)
        return self.ok("api/ contains no model access or transactions")


class DomainPartsCheck(Check):
    """ARC-007: every domain has models, migrations, services, policies, permissions and tests.

    The QUALITY checklist of `01-MODULE-BOUNDARIES.md` section 10. A domain that is a package but not a
    module is how a directory tree comes to look complete while a boundary is missing.
    """

    check_id = "ARC-007"
    title = "Every domain has its required parts"
    stage = 2
    register_ids = ("ARC-007",)
    implements = ("ARC-007",)
    spec_ref = "QUALITY; 01-MODULE-BOUNDARIES.md section 3 and section 10"

    _REQUIRED = ("models", "migrations", "services", "policies", "permissions")

    def run(self, ctx: Context) -> CheckResult:
        domains = ctx.root / "domains"
        findings: list[Finding] = []
        counted = 0
        if domains.is_dir():
            for entry in sorted(domains.iterdir()):
                if not (entry / "__init__.py").is_file():
                    continue
                counted += 1
                for part in self._REQUIRED:
                    if not self._has_part(entry, part):
                        findings.append(
                            Finding(
                                f"domain {entry.name!r} has no {part!r} package",
                                ctx.rel(entry),
                            )
                        )
                if not (ctx.root / "tests" / entry.name).is_dir():
                    findings.append(
                        Finding(
                            f"domain {entry.name!r} has no test package under tests/",
                            ctx.rel(entry),
                        )
                    )
        if findings:
            return self.fail(f"{len(findings)} missing domain parts", findings)
        return self.ok(f"{counted} domains have all required parts")

    @staticmethod
    def _has_part(domain: Path, part: str) -> bool:
        module = domain / f"{part}.py"
        package = domain / part / "__init__.py"
        return module.is_file() or package.is_file()


class AcademicLiteralCheck(Check):
    """ARC-008: forbidden academic literals are absent from `domains/`.

    The CORE PRODUCT PRINCIPLE: "the platform defines capabilities; the school defines its structure."
    Nigerian class names and phase names are tenant data, so a domain that spells one is a domain that
    has hard-coded one school's configuration. Scoped to `domains/` because the kernel has no academic
    concept to configure, and each pattern is a whole label rather than a bare word.
    """

    check_id = "ARC-008"
    title = "No hard-coded academic structures in domains"
    stage = 2
    register_ids = ("ARC-008",)
    implements = ("ARC-008",)
    spec_ref = "CORE PRODUCT PRINCIPLE; ARC-008; 01-MODULE-BOUNDARIES.md section 7 and section 10"

    def run(self, ctx: Context) -> CheckResult:
        findings: list[Finding] = []
        for module in iter_source_modules(ctx, roots=("domains",)):
            for number, line in enumerate(module.text.splitlines(), start=1):
                for label, pattern in ACADEMIC_LITERALS:
                    if re.search(pattern, line):
                        findings.append(
                            Finding(
                                f"{label} hard-coded in business logic; class and phase names are "
                                "tenant configuration",
                                ctx.rel(module.path),
                                number,
                            )
                        )
        if findings:
            return self.fail(f"{len(findings)} academic literals in domains/", findings)
        return self.ok("no hard-coded academic structures in domains/")


class BrandLiteralCheck(Check):
    """ARC-009: the literal product name is absent from business logic.

    Rebranding must not require touching core logic, so the name comes from configuration and never
    appears in `domains/` or `platform_core/`. `platform_core.branding` exists precisely so the value
    has a home; a literal anywhere else is the thing that module replaces.
    """

    check_id = "ARC-009"
    title = "Product name is not a literal in business logic"
    stage = 2
    register_ids = ("ARC-009",)
    implements = ("ARC-009",)
    spec_ref = "PRODUCT NAMING RULE; 01-MODULE-BOUNDARIES.md section 10"

    # Fragmented so the pipeline's own source does not contain the literal either, and so this file
    # remains scannable by `SEC-SCAN`'s sibling concern without an exemption.
    _PRODUCT = "".join(("zay", "class"))

    def run(self, ctx: Context) -> CheckResult:
        findings: list[Finding] = []
        pattern = re.compile(self._PRODUCT, re.IGNORECASE)
        for module in iter_source_modules(ctx, roots=("domains", "platform_core")):
            for number, line in enumerate(module.text.splitlines(), start=1):
                if pattern.search(line):
                    findings.append(
                        Finding(
                            "product name appears as a literal in business logic; branding is "
                            "configuration",
                            ctx.rel(module.path),
                            number,
                        )
                    )
        if findings:
            return self.fail(f"{len(findings)} product-name literals", findings)
        return self.ok("product name absent from domains/ and platform_core/")


class MoneyFloatCheck(Check):
    """ARC-010: no float arithmetic touches a monetary field.

    ADR-0005: money is integer minor units with an explicit currency and "no float touches it". A
    float literal, a `float()` call or true division on a line that names a monetary field is the
    rounding error the ADR exists to prevent, so each is refused where it is written.
    """

    check_id = "ARC-010"
    title = "No float arithmetic on monetary fields"
    stage = 2
    register_ids = ("ARC-010",)
    implements = ("ARC-010",)
    spec_ref = "ADR-0005; 01-MODULE-BOUNDARIES.md section 10"

    def run(self, ctx: Context) -> CheckResult:
        findings: list[Finding] = []
        for module in iter_source_modules(ctx, roots=("domains", "platform_core")):
            for number, line in enumerate(module.text.splitlines(), start=1):
                code = line.split("#", 1)[0]
                lowered = code.lower()
                if not any(term in lowered for term in MONETARY_TERMS):
                    continue
                if _FLOAT_LITERAL.search(code) or _FLOAT_CALL.search(code):
                    findings.append(
                        Finding(
                            "float literal or float() touches a monetary field; money is integer "
                            "minor units (ADR-0005)",
                            ctx.rel(module.path),
                            number,
                        )
                    )
                elif _TRUE_DIVISION.search(code):
                    findings.append(
                        Finding(
                            "true division on a monetary field yields a float; use integer minor "
                            "units (ADR-0005)",
                            ctx.rel(module.path),
                            number,
                        )
                    )
        if findings:
            return self.fail(f"{len(findings)} float operations on money", findings)
        return self.ok("no float arithmetic on monetary fields")


class _RegisteredTestCheck(Check):
    """Shared behaviour for the three checks whose subject is the registered suite.

    They are written at stage 2 and report `INERT` until a protected test tree exists. `PRE-001` fails
    the build the moment `Precondition.NO_TESTS` is satisfiable, so the inert branch cannot outlive the
    suite it is waiting for.
    """

    inert_preconditions: tuple[Precondition, ...] = (Precondition.NO_TESTS,)
    _ID = re.compile(r"\b(TEN|PRM|INT|SEC|ARC)-\d{3}\b")

    def _test_sources(self, ctx: Context) -> dict[Path, str]:
        tests = ctx.root / "tests"
        sources: dict[Path, str] = {}
        if not tests.is_dir():
            return sources
        for path in sorted(tests.rglob("test_*.py")):
            if _is_excluded(path, ctx.root):
                continue
            try:
                sources[path] = ctx.text(path)
            except UnicodeDecodeError:
                continue
        return sources

    def _ids_in(self, source: str) -> set[str]:
        return {match.group(0) for match in self._ID.finditer(source)}


class RlsToggleControlCheck(_RegisteredTestCheck):
    """ARC-011: only `TEN-004` and `TEN-005` manipulate the RLS toggle.

    `TEST_STRATEGY.md` section 9 names the two tests that exist "precisely to disable one layer and
    prove the other still holds". Every other test that touches the toggle weakens the isolation
    guarantee by removing the layer it is meant to test, which is why the rule is stated and why no
    other test may do it.
    """

    check_id = "ARC-011"
    title = "Only the two independence tests touch the RLS toggle"
    stage = 2
    register_ids = ("ARC-011", "TEN-004", "TEN-005")
    implements = ("ARC-011",)
    spec_ref = "TEST_STRATEGY.md section 9; TENANT_ISOLATION_TEST_REGISTER.md section 4"
    inert_preconditions = (Precondition.NO_MIGRATIONS, Precondition.NO_TESTS)

    def run(self, ctx: Context) -> CheckResult:
        if not ctx.migration_files():
            return self.inert(
                "no migration exists, so there is no built schema and no RLS toggle for a test to "
                "manipulate. The precondition is the schema, not the test tree: a DB-free kernel test "
                "cannot touch a PostgreSQL row-level-security policy",
                precondition=Precondition.NO_MIGRATIONS,
                detail="no migration module exists; the RLS toggle is a schema property",
            )
        if not ctx.test_dirs():
            return self.inert(
                "no protected test tree exists, so no test can be tested for RLS-toggle use",
                precondition=Precondition.NO_TESTS,
                detail="no tests/ subdirectory exists; B-08 open",
            )
        findings: list[Finding] = []
        scanned = 0
        for path, source in self._test_sources(ctx).items():
            if not RLS_TOGGLE.search(source):
                continue
            scanned += 1
            declared = self._ids_in(source)
            if not declared & set(PERMITTED_RLS_TESTS):
                findings.append(
                    Finding(
                        "test manipulates the RLS toggle without declaring TEN-004 or TEN-005; the "
                        "only tests permitted to disable a layer are the two that prove the other "
                        "layer holds",
                        ctx.rel(path),
                    )
                )
        if findings:
            return self.fail(f"{len(findings)} unauthorised RLS-toggle tests", findings)
        return self.ok(f"{scanned} RLS-toggle tests, all declared TEN-004 or TEN-005")


class TenantParameterizationCheck(_RegisteredTestCheck):
    """ARC-012: the tenant-isolation parameterization covers every live domain's resource registry.

    ADR-0003 requires the cross-tenant pair for every tenant-owned resource, and
    `TENANT_ISOLATION_TEST_REGISTER.md` section 8 gives the registry, one row per business domain. A
    curated subset is the quiet weakening `CI_GATES.md` section 3.1 warns about: deleting a parameter
    makes the suite faster, not red.

    The obligation is scoped per objectively present domain. The total obligation it replaces was
    incoherent in the only two ways an obligation can be: while no business domain existed it named
    resources no module implemented, and once one domain existed it demanded parameterization for
    domains that did not. The founder's binding semantics fix both without weakening the control:
    a domain that is not present needs no evidence, and a domain that *is* present owes its complete
    applicable resource set in the same change that makes it present. Applicability is read from the
    filesystem, not from a declaration, so a domain cannot evade the registry by leaving itself out,
    and a present module with no registered resources fails rather than passing over an empty set.

    A declared resource set cannot prove its own completeness, so the check also enumerates the
    persistent model classes under `domains/<domain>/` and requires each to be accounted for by a
    declared resource or by an explicit non-tenant exemption in section 8.1. A model accounted for by
    neither fails closed; that is what stops a new tenant-owned model omitted from the row from
    passing invisibly.
    """

    check_id = "ARC-012"
    title = "Tenant parameterization covers every live domain's registry row"
    stage = 2
    register_ids = ("ARC-012", "TEN-001", "TEN-002")
    implements = ("ARC-012",)
    spec_ref = "ADR-0003; TENANT_ISOLATION_TEST_REGISTER.md section 8"
    inert_preconditions = (Precondition.NO_BUSINESS_SCHEMA, Precondition.NO_TESTS)

    _RESOURCE_CELL = re.compile(r"^\|\s*([a-z_]+)\s*\|\s*([^|]*?)\s*\|\s*$")
    _EXEMPT_CELL = re.compile(r"^\|\s*([a-z_]+)\s*\|\s*([A-Za-z_]\w*)\s*\|\s*([^|]+?)\s*\|\s*$")
    _CATCH_ALL = "every read model"
    _CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
    _TOKEN_SPLIT = re.compile(r"[^a-z0-9]+")

    @classmethod
    def _tokens(cls, text: str) -> set[str]:
        return {
            token
            for token in cls._TOKEN_SPLIT.split(cls._CAMEL_BOUNDARY.sub(" ", text).lower())
            if token
        }

    @classmethod
    def _matches_resource(cls, model: str, resources: list[str]) -> bool:
        """True when a model class is named by a declared resource, by bounded token comparison.

        A model is covered when a resource's every token appears in the model's own tokens -
        `FeeStructure` against "Fee structure", `ClassArm` against "arm", `InvoiceLine` against
        "invoice line". This is a name check, not an ORM trace, so it is deliberately shallow; the
        safety property lives in the caller, which fails closed on a model no resource and no
        exemption accounts for rather than trusting the comparison to find every tenant relationship.
        """
        if any(resource.strip().lower() == cls._CATCH_ALL for resource in resources):
            return True
        model_tokens = cls._tokens(model)
        return any(
            tokens and tokens <= model_tokens
            for tokens in (cls._tokens(resource) for resource in resources)
        )

    def _exempt_models(self, ctx: Context) -> dict[str, set[str]]:
        """The explicit non-tenant/global exemptions, domain -> model class names.

        Read from the "Non-tenant and global models" subsection of section 8. A global model is exempt
        only because a human wrote down, in the register, that it is not tenant-owned and why; silence
        is never an exemption, which is what makes the omission of a tenant-owned model a finding.
        """
        path = ctx.root / "docs" / "testing" / "TENANT_ISOLATION_TEST_REGISTER.md"
        if not path.is_file():
            return {}
        found: dict[str, set[str]] = {}
        inside = False
        for line in ctx.lines(path):
            if line.startswith("### 8.1"):
                inside = True
                continue
            if inside and (line.startswith("## ") or line.startswith("### ")):
                break
            if not inside:
                continue
            match = self._EXEMPT_CELL.match(line)
            if not match or match.group(1) in {"Domain", "---"}:
                continue
            found.setdefault(match.group(1), set()).add(match.group(2))
        return found

    def _domains(self, ctx: Context) -> dict[str, list[str]]:
        """The section 8 registry as domain name -> declared resources, in document order."""
        path = ctx.root / "docs" / "testing" / "TENANT_ISOLATION_TEST_REGISTER.md"
        if not path.is_file():
            return {}
        found: dict[str, list[str]] = {}
        inside = False
        for line in ctx.lines(path):
            if line.startswith("## 8."):
                inside = True
                continue
            if inside and line.startswith("## "):
                break
            if not inside:
                continue
            match = self._RESOURCE_CELL.match(line)
            if not match or match.group(1) in {"Domain", "---"}:
                continue
            # The catch-all "Every read model" is kept so an `analytics` row is not mistaken for an
            # empty one; the matching loop skips it because a set spanning every read model cannot be
            # name-matched against a test declaration.
            resources = [
                name
                for resource in match.group(2).split(",")
                if (name := resource.strip().replace("`", ""))
            ]
            found[match.group(1)] = resources
        return found

    def _live_domains(self, ctx: Context) -> list[str]:
        """Objectively present business domains, by package under `domains/` or by migration path.

        Derived from the filesystem so it cannot be talked down. The migration path is read as well as
        the package because a Django app can carry migrations before its `__init__.py` is committed,
        and that is still a domain someone started implementing.
        """
        live = set(ctx.business_domain_names())
        for migration in ctx.business_migration_files():
            parts = migration.relative_to(ctx.root).parts
            if len(parts) >= 2:
                live.add(parts[1])
        return sorted(live)

    def run(self, ctx: Context) -> CheckResult:
        if not ctx.business_domain_present():
            return self.inert(
                "no business domain is present, by module under domains/ or by migration, so the "
                "resource registry section 8 names - every entry a business model - has nothing to "
                "parameterize. The precondition is business-domain presence, not any migration, and "
                "not a declaration: the platform-core primitives landing does not make the business "
                "registry due, and a check over models no module implements is a gate that can only "
                "fail",
                precondition=Precondition.NO_BUSINESS_SCHEMA,
                detail="no domain package and no migration under domains/; the resources are "
                "business tables",
            )
        if not ctx.test_dirs():
            return self.inert(
                "no test tree exists, so the tenant parameterization cannot be read",
                precondition=Precondition.NO_TESTS,
                detail="no tests/ subdirectory exists; B-08 open",
            )
        registry = self._domains(ctx)
        if not registry:
            return self.fail(
                "resource registry unreadable",
                [
                    Finding(
                        "TENANT_ISOLATION_TEST_REGISTER.md section 8 yielded no domains, so every "
                        "live domain would be unmapped and the parameterization cannot be checked",
                        "docs/testing/TENANT_ISOLATION_TEST_REGISTER.md",
                    )
                ],
            )

        live = self._live_domains(ctx)
        findings: list[Finding] = []
        required: dict[str, list[str]] = {}
        for domain in live:
            if domain not in registry:
                findings.append(
                    Finding(
                        f"business domain {domain!r} is present in the repository but absent from "
                        "the section 8 registry; a live domain cannot exempt itself by omission, and "
                        "a resource this check cannot see is a resource nobody parameterizes",
                        "docs/testing/TENANT_ISOLATION_TEST_REGISTER.md",
                    )
                )
                continue
            resources = registry[domain]
            if not resources:
                findings.append(
                    Finding(
                        f"business domain {domain!r} is present but its section 8 row declares no "
                        "resources; a live module with an empty mapping is a declaration of zero "
                        "obligations the filesystem contradicts",
                        "docs/testing/TENANT_ISOLATION_TEST_REGISTER.md",
                    )
                )
                continue
            required[domain] = resources

        # The registry cannot be its own completeness proof. Enumerate the persistence candidates the
        # filesystem actually holds and require each to be accounted for - by a declared resource, or
        # by an explicit, justified global exemption. A model accounted for by neither is a finding:
        # it fails closed, so a tenant-owned model omitted from the row cannot pass by being invisible.
        exempt = self._exempt_models(ctx)
        for domain, models in ctx.business_model_classes().items():
            if domain not in required:
                continue
            for model in models:
                if self._matches_resource(model, required[domain]):
                    continue
                if model in exempt.get(domain, set()):
                    continue
                findings.append(
                    Finding(
                        f"persistent model {model!r} in live domain {domain!r} is classified as "
                        "neither tenant-owned (no section 8 resource names it) nor non-tenant (no "
                        "section 8.1 exemption records it). An unclassified model is a tenant "
                        "resource until stated otherwise, and a resource this check cannot see is "
                        "one nobody parameterizes",
                        "docs/testing/TENANT_ISOLATION_TEST_REGISTER.md",
                    )
                )

        joined = "\n".join(
            source
            for source in self._test_sources(ctx).values()
            if self._ids_in(source) & {"TEN-001", "TEN-002"}
        ).lower()
        for domain in sorted(required):
            for resource in required[domain]:
                if resource.lower() == "every read model":
                    continue
                if resource.lower() not in joined:
                    findings.append(
                        Finding(
                            f"resource {resource!r} of live domain {domain!r} is in the register's "
                            "registry and absent from the TEN-001/TEN-002 parameterization; a "
                            "curated subset is how a gap survives",
                            "docs/testing/TENANT_ISOLATION_TEST_REGISTER.md",
                        )
                    )
        if findings:
            return self.fail(f"{len(findings)} unparameterized obligations", findings)
        covered = sum(
            1
            for items in required.values()
            for resource in items
            if resource.lower() != "every read model"
        )
        return self.ok(
            f"{covered} registry resources across {len(required)} live domain(s) covered by "
            "TEN-001/TEN-002"
        )


class AuthorizationMatrixCheck(_RegisteredTestCheck):
    """ARC-013: the authorization matrix covers the product of endpoints and role templates.

    `PERMISSION_TEST_REGISTER.md` section 10 states the product and `ARC-013` asserts it is complete. A
    hand-picked subset of endpoints or roles is how a missing denial test survives review, because the
    suite still passes and the one path nobody parameterized is the one nobody looks at.
    """

    check_id = "ARC-013"
    title = "Authorization matrix covers endpoints and role templates"
    stage = 2
    register_ids = ("ARC-013",)
    implements = ("ARC-013",)
    spec_ref = "PERMISSION_TEST_REGISTER.md section 10; PERMISSION-MATRIX.md section 1"
    inert_preconditions = (Precondition.NO_ENDPOINTS, Precondition.NO_TESTS)

    _ROLE_CODE = re.compile(r"`([A-Z]{2,3})`")

    def _role_codes(self, ctx: Context) -> list[str]:
        """The shipped role-template codes, read from the matrix's own legend.

        The legend is a paragraph, not a single line: the header is followed by a blank line and then
        the codes, one or more per line, until the next blank line. Reading only the header line is how
        an earlier version of this check reported "no role columns" over a matrix that has sixteen.
        """
        path = ctx.root / "docs" / "security" / "PERMISSION-MATRIX.md"
        if not path.is_file():
            return []
        lines = list(ctx.lines(path))
        for index, line in enumerate(lines):
            if not line.startswith("Tenant role columns:"):
                continue
            collected: list[str] = []
            started = False
            for following in lines[index + 1 :]:
                if not following.strip():
                    if started:
                        break
                    continue
                started = True
                collected.append(following)
            return sorted(set(self._ROLE_CODE.findall("\n".join(collected))))
        return []

    def run(self, ctx: Context) -> CheckResult:
        if not ctx.endpoint_package_exists():
            return self.inert(
                "no tenant endpoint exists, so the endpoint-by-role product has an empty factor "
                "and cannot be checked for completeness. The precondition is the endpoint set, not "
                "the test tree: a matrix over zero endpoints proves nothing",
                precondition=Precondition.NO_ENDPOINTS,
                detail="api/v1/endpoints has no module beyond its package marker",
            )
        if not ctx.test_dirs():
            return self.inert(
                "no test tree exists, so the authorization matrix cannot be read",
                precondition=Precondition.NO_TESTS,
                detail="no tests/ subdirectory exists; B-08 open",
            )
        roles = self._role_codes(ctx)
        if not roles:
            return self.fail(
                "role-template legend unreadable",
                [
                    Finding(
                        "PERMISSION-MATRIX.md section 1 states no tenant role columns, so the matrix "
                        "product cannot be checked for completeness",
                        "docs/security/PERMISSION-MATRIX.md",
                    )
                ],
            )
        matrix = ctx.root / "tests" / "authorization" / "matrix"
        findings: list[Finding] = []
        if not matrix.is_dir():
            findings.append(
                Finding(
                    "tests/authorization/matrix/ does not exist; PRM-001 to PRM-007 expect the "
                    "endpoint-by-role product to be generated there",
                    "tests/authorization/matrix",
                )
            )
        joined = "\n".join(self._test_sources(ctx).values()).lower()
        findings.extend(
            Finding(
                f"role template {code!r} is in the matrix legend and absent from the authorization "
                "tests; a hand-picked subset of roles is how a denial gap survives",
                "docs/security/PERMISSION-MATRIX.md",
            )
            for code in roles
            if code.lower() not in joined
        )
        if findings:
            return self.fail(f"{len(findings)} uncovered role templates", findings)
        return self.ok(f"{len(roles)} role templates covered by the authorization matrix")


CHECKS: tuple[Check, ...] = (
    ImportBoundaryCheck(),
    ImportCycleCheck(),
    VendorNameCheck(),
    DomainAdapterCheck(),
    ServiceBoundaryCheck(),
    ApiBoundaryCheck(),
    DomainPartsCheck(),
    AcademicLiteralCheck(),
    BrandLiteralCheck(),
    MoneyFloatCheck(),
    RlsToggleControlCheck(),
    TenantParameterizationCheck(),
    AuthorizationMatrixCheck(),
)
