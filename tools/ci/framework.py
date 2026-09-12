"""Check framework for the ZayClass OS gate pipeline.

`docs/testing/CI_GATES.md` specifies gates. This module is the machinery that lets those gates
refuse a change. It deliberately provides three outcomes rather than two.

PASS and FAIL are ordinary. The third, INERT, exists because of the state this repository is in:
no application code exists, so a check such as `ARC-014` ("every register id resolves to a test
that is not skipped") has nothing to inspect. There are two dishonest ways to handle that and one
honest one.

    Dishonest: report PASS. The check then certifies coverage it never looked for, which is
               `AGENTS.md` section 5's "never mark a control operational because it is written
               down" performed by a machine.
    Dishonest: omit the check. `CI_GATES.md` section 7 already answers this - "a check that is
               skipped counts as failed".
    Honest:    report INERT, name the precondition that is absent, and make the pipeline assert
               that the precondition really is absent.

The last clause is the load-bearing one. `checks/preconditions.py` fails the build the moment an
INERT check's precondition becomes satisfiable, so INERT cannot become a hiding place. An agent
that adds `tests/tenancy/` without making the traceability checks run does not get a green build;
it gets a failure naming the check that went quiet.
"""

from __future__ import annotations

import enum
import re
from dataclasses import dataclass, field
from pathlib import Path


class Status(enum.Enum):
    """Outcome of a single check.

    The members are `PASSED` and `FAILED` rather than the shorter `PASS` and `FAIL`, and the reason is
    the SAST rule in stage 1: a constant named exactly `PASS` reads to `flake8-bandit` as a hardcoded
    password, so the shorter name required a suppression marker in this file. A suppression marker in
    the pipeline's own source is worth more to an agent than it is to us - it is a worked example, sitting
    in the gate, of how to silence a security rule - so the name changed instead. `SecretScanCheck`
    already refuses a path allowlist for the same reason.

    The wire values are unchanged, because `--json` output and the printed markers are a contract.
    """

    PASSED = "PASS"
    INERT = "INERT"
    FAILED = "FAIL"

    @property
    def marker(self) -> str:
        """Fixed-width label for terminal output, so statuses line up in a column."""
        return {"PASS": "PASS ", "INERT": "INERT", "FAIL": "FAIL "}[self.value]


class Precondition(enum.Enum):
    """Why a check cannot run, as a machine-readable key.

    An earlier draft of this module matched prose preconditions with a regular expression. That was
    wrong in a way worth recording: it meant an inert check could escape `PRE-001` by wording its
    precondition slightly differently, and the escape would look like ordinary editorial variation.
    A control whose enforcement depends on the phrasing of the thing it inspects is not a control.

    Keys, so the mapping from "cannot run" to "is that still true" is exhaustive and total.
    """

    NO_TESTS = "no-tests"
    NO_DOMAIN_PACKAGE = "no-domain-package"
    NO_MIGRATIONS = "no-migrations"
    NO_BUSINESS_SCHEMA = "no-business-schema"
    NO_BUSINESS_UNIT_SUITE = "no-business-unit-suite"
    NO_BUSINESS_TENANT_SUITE = "no-business-tenant-suite"
    NO_BUSINESS_INTEGRITY_SUITE = "no-business-integrity-suite"
    NO_ENDPOINTS = "no-endpoints"

    def satisfied(self, ctx: Context) -> bool:
        """True when the thing this precondition says is missing has arrived.

        A satisfied precondition means the check must now run. `PRE-001` turns that into a failure,
        because a check that stays inert once it could run is a check that has silently stopped
        enforcing - and `CI_GATES.md` section 7 already rules that a skipped check counts as failed.

        Each key is as narrow as the prerequisite `CI_GATES.md` section 2.1 states for it, and the
        narrowing replaced a single `no-application-code` key that was broader than any obligation
        needed. That key was satisfied by `manage.py` or `config/`, so the first Django scaffolding
        commit - which builds no schema and defines no domain - would have made `ARC-017` and
        `ARC-018` report INERT on a precondition that "held", failed `PRE-001`, and left exactly two
        ways to a green build: wire a fake schema introspection, or delete the checks. Section 5.3
        records what happens to a control that fires on accurate work. A precondition broader than
        the obligation it guards is not a stricter control; it is a control with a bypass attached.
        """
        if self is Precondition.NO_TESTS:
            return bool(ctx.test_dirs())
        if self is Precondition.NO_DOMAIN_PACKAGE:
            return ctx.domain_package_exists()
        if self is Precondition.NO_MIGRATIONS:
            return bool(ctx.migration_files())
        if self is Precondition.NO_BUSINESS_SCHEMA:
            # The business-domain schema, distinct from the platform-core schema the identity/tenancy
            # primitives build. `ARC-012`'s resource registry is the business model set, so it cannot
            # come due while only `platform_core/` has migrations: a check over a registry no module
            # has implemented is the `INT-109` problem in another costume. Activation is keyed off
            # *objective* business-domain presence, not off a migration alone: a domain module that
            # exists with zero migrations has still begun to implement the business model set, and
            # `ARC-012` must not stay inert on the technicality that its schema has not landed yet.
            # A missing migration is a finding the schema gates own; it is not an exemption from the
            # resource registry.
            return ctx.business_domain_present()
        if self is Precondition.NO_BUSINESS_UNIT_SUITE:
            # Stage 3: the `UNT` and `ITG` suites. A stage 3 suite tests business behaviour, and the
            # artifact that produces business behaviour is a domain module, so the stage comes due when
            # a domain package exists. It is deliberately independent of the schema and the API: a
            # module with no migration is exactly the case stage 3 exists to test.
            return ctx.business_module_present()
        if self is Precondition.NO_BUSINESS_TENANT_SUITE:
            # Stage 4: the `TEN` then `PRM` suites. Isolation and authorization are asserted against a
            # built schema, so this stage comes due when a business migration exists - not when a
            # module merely exists, and not when a later stage exists. A migration-only domain (the
            # package's `__init__.py` not yet committed) makes this stage due while stage 3 is not,
            # which is what keeps the three stages independent.
            return ctx.business_migration_present()
        if self is Precondition.NO_BUSINESS_INTEGRITY_SUITE:
            # Stage 5: the `INT` then `SEC` suites. Integrity and security are properties of operations,
            # and a business domain's operations live in its services. The stage comes due when a
            # domain service module exists, independent of the package marker and of migrations, so a
            # domain that adds services without either does not silently skip stage 5.
            return ctx.business_service_present()
        if self is Precondition.NO_ENDPOINTS:
            # The tenant API's endpoint package. `api/v1/` exists with only its `/meta` router, which
            # is a liveness surface and not a business endpoint; the package named here is where the
            # endpoint-by-role matrix draws its rows. A directory alone is not the artifact - the
            # first module that is not `__init__.py` is - for the same reason `domain_package_exists`
            # wants an `__init__.py` and not an empty `domains/`.
            return ctx.endpoint_package_exists()
        raise AssertionError(f"unhandled precondition {self!r}")


@dataclass(frozen=True)
class Finding:
    """One reason a check failed.

    `path` and `line` are optional because some obligations are about the absence of a file rather
    than the contents of one. `line` is 1-indexed to match every editor and every diff view.
    """

    message: str
    path: str | None = None
    line: int | None = None

    def render(self) -> str:
        where = ""
        if self.path and self.line:
            where = f"{self.path}:{self.line}: "
        elif self.path:
            where = f"{self.path}: "
        return f"{where}{self.message}"


@dataclass
class CheckResult:
    check_id: str
    status: Status
    summary: str
    findings: list[Finding] = field(default_factory=list)
    precondition: Precondition | None = None
    precondition_detail: str = ""

    def __post_init__(self) -> None:
        if self.status is Status.INERT and self.precondition is None:
            raise ValueError(
                f"{self.check_id}: INERT requires a Precondition key. An unexplained INERT is "
                "indistinguishable from a silently disabled check, and a free-text reason cannot be "
                "verified by PRE-001."
            )
        if self.status is Status.FAILED and not self.findings:
            raise ValueError(
                f"{self.check_id}: FAIL requires at least one finding. A failure with no stated "
                "reason cannot be acted on and invites a re-run instead of an investigation."
            )

    @property
    def precondition_text(self) -> str:
        if self.precondition is None:
            return ""
        if self.precondition_detail:
            return f"{self.precondition.value}: {self.precondition_detail}"
        return self.precondition.value


class Check:
    """Base class for a gate check.

    Subclasses set the class attributes and implement `run`. The attributes are not decoration:
    `register_ids` is what lets the pipeline be cross-checked against `docs/testing/`, and `stage`
    is what places the check in the `CI_GATES.md` section 3 ordering.
    """

    check_id: str = ""
    title: str = ""
    stage: int = 0
    register_ids: tuple[str, ...] = ()
    spec_ref: str = ""

    # The register obligations this check *is* the executable form of, as distinct from the ones it
    # relates to. `register_ids` is a relevance mapping and cannot answer this question: `OBL-004`
    # declares `ARC-014` there because the ids it validates are what `ARC-014` later resolves, but
    # `OBL-004` is not `ARC-014` and running it does not discharge that obligation. Reading
    # `register_ids` as implementation would have reported `ARC-014` implemented at stage 2, which is
    # both the wrong check and the wrong stage.
    #
    # `PRE-004` resolves the section 2.1 deferral registry against this attribute. An obligation with
    # nothing declaring it here is unwritten, and an obligation declared here is one the registry may
    # no longer describe as waiting. Declared rather than inferred, for the same reason as
    # `inert_preconditions`: a control that guesses which code satisfies an obligation can be
    # satisfied by renaming code.
    implements: tuple[str, ...] = ()

    # The preconditions this check may report INERT on, declared rather than discoverable only by
    # running it. Empty for a check that must always produce a verdict.
    #
    # Declaring it buys two things. `PRE-001` can now catch drift in both directions - a check inert on
    # a precondition it never declared is as much a divergence between the code and its own description
    # as one inert on a precondition that has become satisfiable. And `DOC-007` can verify a sentence
    # like "19 of the checks pass" without running the pipeline inside itself, because how many checks
    # are inert becomes a property of the declaration plus the repository rather than of a run.
    inert_preconditions: tuple[Precondition, ...] = ()

    def run(self, ctx: Context) -> CheckResult:  # pragma: no cover - abstract
        raise NotImplementedError

    def would_be_inert(self, ctx: Context) -> bool:
        """True when a declared precondition is still absent, so this check cannot produce a verdict.

        `PRE-001` enforces the converse at run time: once every declared precondition is satisfied, an
        INERT result is a failure. So this predicate and the check's own behaviour cannot disagree
        without the build going red.
        """
        return any(not p.satisfied(ctx) for p in self.inert_preconditions)

    def ok(self, summary: str) -> CheckResult:
        return CheckResult(self.check_id, Status.PASSED, summary)

    def fail(self, summary: str, findings: list[Finding]) -> CheckResult:
        return CheckResult(self.check_id, Status.FAILED, summary, findings)

    def inert(self, summary: str, precondition: Precondition, detail: str = "") -> CheckResult:
        return CheckResult(
            self.check_id,
            Status.INERT,
            summary,
            precondition=precondition,
            precondition_detail=detail,
        )


class Context:
    """Shared, cached view of the repository.

    `AGENTS.md` section 14 forbids repeatedly rereading unchanged files. Every check reads through
    this object, so a file is read from disk at most once per pipeline run no matter how many
    checks inspect it.
    """

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self._text: dict[Path, str] = {}
        self._raw: dict[Path, bytes] = {}
        self._markdown: list[Path] | None = None
        self._by_name: dict[str, list[Path]] | None = None
        self._sources: list[Path] | None = None

    # -- file access ---------------------------------------------------------------

    def raw(self, path: Path) -> bytes:
        key = path.resolve()
        if key not in self._raw:
            self._raw[key] = key.read_bytes()
        return self._raw[key]

    def text(self, path: Path) -> str:
        key = path.resolve()
        if key not in self._text:
            self._text[key] = self.raw(key).decode("utf-8")
        return self._text[key]

    def lines(self, path: Path) -> list[str]:
        return self.text(path).splitlines()

    def rel(self, path: Path) -> str:
        try:
            return str(path.resolve().relative_to(self.root))
        except ValueError:
            return str(path)

    # -- collections --------------------------------------------------------------

    _EXCLUDED_DIRS = frozenset({".git", ".monkeycode-tmp-files", "node_modules", "__pycache__"})

    def markdown_files(self) -> list[Path]:
        if self._markdown is None:
            found: list[Path] = []
            for path in sorted(self.root.rglob("*.md")):
                if self._EXCLUDED_DIRS.isdisjoint(path.relative_to(self.root).parts):
                    found.append(path)
            self._markdown = found
        return self._markdown

    def markdown_by_name(self, name: str) -> list[Path]:
        """Every Markdown file with this basename.

        A list rather than a single path, because `DOC-004` resolves citations written without a
        directory - the form the pipeline's own docstrings use, where there is no citing directory to
        be relative to. Returning every match lets an ambiguous basename be reported as ambiguous
        instead of silently resolved to whichever file sorted first, which would make the check's
        verdict depend on the filesystem.
        """
        if self._by_name is None:
            index: dict[str, list[Path]] = {}
            for path in self.markdown_files():
                index.setdefault(path.name, []).append(path)
            self._by_name = index
        return list(self._by_name.get(name, ()))

    def pipeline_sources(self) -> list[Path]:
        """This pipeline's own source, for the checks that hold it to the documents' standards.

        `DOC-004` reads the section citations in here, and there are more of them than in any single
        document: `spec_ref` on every check names the clause it enforces, and the docstrings carry the
        reasoning that tells the next agent why a control may not be relaxed. A citation that no
        longer resolves is the same failure as a broken register citation, with the same slow fuse.

        `run.sh` is included for the reason `DOC-007` scans it: the pipeline's own terminal output is
        not exempt from being accurate.
        """
        if self._sources is None:
            found = [
                path
                for path in sorted((self.root / "tools").rglob("*.py"))
                if self._EXCLUDED_DIRS.isdisjoint(path.relative_to(self.root).parts)
            ]
            entry = self.root / "tools" / "ci" / "run.sh"
            if entry.exists():
                found.append(entry)
            self._sources = found
        return self._sources

    def register_files(self) -> list[Path]:
        testing = self.root / "docs" / "testing"
        return sorted(p for p in testing.glob("*_REGISTER.md"))

    def adr_files(self) -> list[Path]:
        decisions = self.root / "docs" / "decisions"
        return sorted(p for p in decisions.glob("ADR-*.md"))

    # -- documents of record -------------------------------------------------------

    # Documents whose purpose is to record what was true when they were written. Two checks - `PRE-002`
    # and `DOC-007` - assert that prose about the present matches the present, and both must exempt
    # these or they would demand that history be rewritten to match today.
    #
    # The list is an exemption list rather than an allowlist of files to scan, and that distinction was
    # bought at the cost of a control that reported clean over four live stale claims. `PRE-002` is
    # scoped by enumerating documents; four of the five files carrying the claim it exists to refuse
    # were outside the enumeration. An allowlist degrades silently as documents are added, an exemption
    # list degrades loudly, because a new document is covered from the moment it exists. It lives here,
    # shared, so a third check cannot arrive with a third answer to the same question.
    _DOCUMENTS_OF_RECORD = (("docs", "architecture", "13-CONTRADICTIONS-AND-ASSUMPTIONS.md"),)

    def is_document_of_record(self, path: Path) -> bool:
        """True for an ADR or the contradictions log.

        An ADR states the situation at the time of the decision and is never edited to reflect a change
        of mind - `docs/decisions/README.md` section "Format" makes that a rule - and the
        contradictions log preserves superseded interim positions on purpose.
        """
        parts = path.resolve().relative_to(self.root).parts
        if parts[:2] == ("docs", "decisions") and parts[-1].startswith("ADR-"):
            return True
        return any(parts == exempt for exempt in self._DOCUMENTS_OF_RECORD)

    # -- artifact preconditions ----------------------------------------------------

    # The two package roots `CI_GATES.md` section 2.1 names as the prerequisite for `ARC-001` to
    # `ARC-013`, and `01-MODULE-BOUNDARIES.md` section 2 as the repository layout.
    _DOMAIN_ROOTS = ("domains", "platform_core")

    def domain_package_exists(self) -> bool:
        """True once a package exists under `domains/` or `platform_core/`.

        The exact prerequisite from `CI_GATES.md` section 2.1: "A package under `domains/` or
        `platform_core/`". Not `manage.py`, not `config/`, not `api/`. Django scaffolding is not a
        domain, and an import graph with no domain package in it has no boundary to erode.

        A package, not the directory. `domains/` holding nothing is a directory someone created; the
        first `__init__.py` under it is the first thing `ARC-001` could analyse. The distinction is
        what stops `mkdir domains` from making thirteen unwritten checks due.
        """
        for name in self._DOMAIN_ROOTS:
            root = self.root / name
            if not root.is_dir():
                continue
            if any(root.rglob("__init__.py")):
                return True
        return False

    def endpoint_package_exists(self) -> bool:
        """True once the tenant API has an endpoint module beyond its liveness router.

        `ARC-013`'s required evidence is "The endpoint set crossed with the role templates". Until
        that endpoint set exists the product has one empty factor, so the check is inert rather than
        passing over an empty product. The signal is a module under `api/v1/endpoints/`, the package
        `config/urls.py` routes the tenant plane through; the package's `__init__.py` alone is not
        the artifact.
        """
        root = self.root / "api" / "v1" / "endpoints"
        if not root.is_dir():
            return False
        return any(
            path.suffix == ".py" and path.name != "__init__.py" for path in root.rglob("*.py")
        )

    def migration_files(self) -> list[Path]:
        """Django migration modules, which are the prerequisite for a built schema.

        `CI_GATES.md` section 2.1 states the prerequisite for `ARC-017` and `ARC-018` as "A schema
        built by migrations" and the activation event as "The first migration". Migration modules are
        that event in the filesystem: `0001_initial.py` under a `migrations/` package.

        `__init__.py` is excluded because an empty `migrations/` package is created by convention when
        an app is created, before any migration is written.
        """
        return self.migration_modules_under(self.root)

    def business_migration_files(self) -> list[Path]:
        """Migration modules under `domains/`, the business-domain schema.

        Distinct from `migration_files()` on purpose. The platform-core schema the identity, tenancy
        and authorization primitives build is not the business resource registry `ARC-012` reads, and
        a capability that flipped both on together would make every business obligation due the day
        the first primitive migration landed. That is the all-or-nothing activation `APPLICABILITY.md`
        section 4 rejects in favour of named primitives; the schema is now split the same way.
        """
        return self.migration_modules_under(self.root / "domains")

    def business_domain_names(self) -> list[str]:
        """The names of objectively present business-domain packages under `domains/`.

        The objective signal `ARC-012` scopes itself with. A package is `domains/<name>/__init__.py`;
        an empty `domains/` or a bare `domains/<name>/` directory is not a module someone wrote. The
        name is what `TENANT_ISOLATION_TEST_REGISTER.md` section 8 labels a registry row, so a present
        package that no row names is itself a finding rather than something to ignore.

        Objective means filesystem, not a hand-maintained list: the founder's binding semantic is
        that applicability is cross-checked against repository evidence, so a domain cannot evade the
        resource registry by declining to list itself. `platform_core/` is excluded because its
        primitives are the platform's own tenancy machinery, not a tenant-owned business domain.
        """
        root = self.root / "domains"
        if not root.is_dir():
            return []
        return sorted(
            child.name
            for child in root.iterdir()
            if child.is_dir()
            and child.name not in self._EXCLUDED_DIRS
            and (child / "__init__.py").is_file()
        )

    def business_domain_present(self) -> bool:
        """True once a business domain is present by module or by migration.

        Broader on purpose than `business_migration_files()`. A domain package that exists without a
        migration has still begun to implement the business model set `ARC-012` polices, and a check
        that only woke on the migration would let that module's resources stay unparameterised until a
        later commit chose to write one - the activation gap. The schema gates still require the
        migration; this precondition decides only whether `ARC-012` is due, and a present package with
        no migration is a finding the schema gates raise, not an exemption from the resource registry.
        """
        return bool(self.business_domain_names()) or bool(self.business_migration_files())

    def business_module_present(self) -> bool:
        """True once a business domain package marker exists: `domains/<name>/__init__.py`.

        The stage 3 prerequisite. Narrower than `business_domain_present()` on purpose: a package that
        exists is a domain someone is writing behaviour in, whereas a migration-only directory is not
        yet a package. Keeping the two signals separate is what lets stage 3 and stage 4 activate
        independently.
        """
        return bool(self.business_domain_names())

    def business_migration_present(self) -> bool:
        """True once a business migration exists under `domains/`.

        The stage 4 prerequisite, and the schema the isolation and authorization suites assert against.
        Separate from `business_module_present()` so a migration-only domain makes stage 4 due without
        dragging stage 3 due.
        """
        return bool(self.business_migration_files())

    def business_service_present(self) -> bool:
        """True once a business domain exposes a service module.

        The stage 5 prerequisite. Services are where a domain's operations live, so integrity and
        security have something to assert against exactly when one exists. A service module is
        `domains/<name>/services.py` or a non-`__init__` module under `domains/<name>/services/`;
        independent of the package marker and of migrations.
        """
        root = self.root / "domains"
        if not root.is_dir():
            return False
        for domain in root.iterdir():
            if not domain.is_dir() or domain.name in self._EXCLUDED_DIRS:
                continue
            if (domain / "services.py").is_file():
                return True
            services = domain / "services"
            if services.is_dir() and any(
                path.suffix == ".py" and path.name != "__init__.py"
                for path in services.rglob("*.py")
            ):
                return True
        return False

    _TOP_LEVEL_CLASS = re.compile(r"^class\s+([A-Za-z_]\w*)\s*(?:\(([^)]*)\))?\s*:")
    _ABSTRACT_TRUE = re.compile(r"^\s*abstract\s*=\s*True\b", re.MULTILINE)

    @staticmethod
    def _persistent_models_in(source: str) -> list[str]:
        """Concrete model class names in one `models` module, by bounded top-level parsing.

        An objective, deliberately shallow reading: a module in the `models` package is where
        persistence lives, so every top-level class in it is a candidate, and a class body carrying
        `abstract = True` is not (an abstract base has no table and owes no cross-tenant pair of its
        own). This is intentionally over-inclusive rather than clever: matching on a base class name
        would miss a model whose base is an imported mixin, and a missed model is an invisible
        resource. A helper class a domain puts in `models.py` is instead classified explicitly in the
        register. No import graph, no metaclass resolution and no field introspection - those are the
        unbounded analyses the repair scope excludes, and they are unnecessary because `ARC-012` fails
        closed on anything it cannot classify rather than guessing.
        """
        lines = source.splitlines()
        names: list[str] = []
        index = 0
        while index < len(lines):
            match = Context._TOP_LEVEL_CLASS.match(lines[index])
            if not match:
                index += 1
                continue
            start = index
            index += 1
            while index < len(lines):
                line = lines[index]
                if line.strip() and not line[0].isspace():
                    break
                index += 1
            body = "\n".join(lines[start:index])
            if not Context._ABSTRACT_TRUE.search(body):
                names.append(match.group(1))
        return names

    def business_model_classes(self) -> dict[str, list[str]]:
        """Concrete model classes per objectively present business domain, from source.

        The independent completeness signal `ARC-012` was missing: the section 8 registry is a manual
        declaration, and a declaration cannot prove its own completeness. This enumerates the actual
        persistence candidates under `domains/<domain>/models.py` and `domains/<domain>/models/*.py`,
        so a model a row fails to mention is a finding rather than an invisible resource. It is
        separate from `business_domain_names()` on purpose: a domain directory can hold a model before
        an `__init__.py` is committed, and that model is no less an obligation.
        """
        root = self.root / "domains"
        if not root.is_dir():
            return {}
        found: dict[str, list[str]] = {}
        for domain in sorted(root.iterdir()):
            if not domain.is_dir() or domain.name in self._EXCLUDED_DIRS:
                continue
            modules: list[Path] = []
            single = domain / "models.py"
            if single.is_file():
                modules.append(single)
            package = domain / "models"
            if package.is_dir():
                modules.extend(
                    path for path in sorted(package.rglob("*.py")) if path.name != "__init__.py"
                )
            names: list[str] = []
            for module in modules:
                try:
                    names.extend(self._persistent_models_in(self.text(module)))
                except UnicodeDecodeError:
                    continue
            if names:
                found[domain.name] = sorted(set(names))
        return found

    def migration_modules_under(self, root: Path) -> list[Path]:
        if not root.is_dir():
            return []
        found: list[Path] = []
        for directory in root.rglob("migrations"):
            if not directory.is_dir():
                continue
            if any(part in self._EXCLUDED_DIRS for part in directory.parts):
                continue
            found.extend(
                p for p in directory.glob("*.py") if p.name != "__init__.py" and p.is_file()
            )
        return sorted(found)

    def test_dirs(self) -> list[Path]:
        tests = self.root / "tests"
        if not tests.exists():
            return []
        return sorted(
            p for p in tests.iterdir() if p.is_dir() and p.name not in self._EXCLUDED_DIRS
        )
