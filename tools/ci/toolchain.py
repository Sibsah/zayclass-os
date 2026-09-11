"""The stage 1 toolchain, declared once.

`docs/testing/CI_GATES.md` section 3 requires six things of stage 1: format, lint, type check, secret
scan, dependency vulnerability scan and SAST. Three of them were running before this module existed -
`ruff format`, `ruff check` and `SEC-SCAN` - and three were named in the table with nothing behind them.

This module is the single declaration of what stage 1 runs and how it is pinned. It exists rather than
the obvious alternative, which would have been to add three lines to `run.sh` and a requirements file,
for two reasons:

    A tool named in `run.sh` and pinned in `pyproject.toml` is named twice, and the two copies drift.
    `CFG-002` reads this declaration and asserts both copies still agree with it, so removing a tool
    from the pipeline is a diff to a checked-in list rather than a quiet deletion from a shell script
    nobody reads to the bottom.

    A dependency scan needs a requirements file. Committing one duplicates the pins in
    `pyproject.toml`, and a duplicated pin is a pin that can be lowered in one place only. `--requirements`
    emits the file from `pyproject.toml` at run time instead, so there is one version of the truth.

`AGENTS.md` section 8 requires exact pins for this toolchain, and the reason is specific to a gate: an
open range means the gate's behaviour can change with no diff in this repository. A rule that appears in
`ruff` 0.7 and fires on existing code would arrive as a red build nobody authored.
"""

from __future__ import annotations

import argparse
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Tool:
    """One stage 1 tool, with the obligation it discharges and the way it is invoked.

    `invocation` is the token `CFG-002` looks for in `run.sh`. It is the command as written rather
    than the package name, because those differ where it matters: the SAST rules are enforced by
    `ruff check`, so a pipeline that dropped `ruff check` while keeping `ruff format --check` would
    still contain the string "ruff".
    """

    package: str
    pin: str
    invocation: str
    obligation: str

    @property
    def requirement(self) -> str:
        return f"{self.package}=={self.pin}"


# The pins are exact and the pytest pin is worth a note, because the dependency scan earned its place
# by failing on the first run. `pytest==8.3.3` - the pin this repository carried before stage 1 could
# scan anything - has PYSEC-2026-1845 against it: predictable `/tmp/pytest-of-{user}` directories, local
# privilege escalation, fixed in 9.0.3. Nothing in this repository was exploitable through it, and that
# is not the point. The point is that the pin sat here for as long as the scan was a word in a table.
STAGE1_TOOLS: tuple[Tool, ...] = (
    Tool(
        package="pytest",
        pin="9.1.1",
        invocation="pytest tools/ci/selftest",
        obligation="CI_GATES.md section 9: the hostile-change demonstrations",
    ),
    Tool(
        package="ruff",
        pin="0.6.9",
        invocation="ruff check",
        obligation="CI_GATES.md section 3 stage 1: lint and SAST",
    ),
    Tool(
        package="mypy",
        pin="1.11.2",
        invocation="mypy --strict",
        obligation="CI_GATES.md section 3 stage 1: type check",
    ),
    Tool(
        package="pip-audit",
        pin="2.7.3",
        invocation="pip-audit",
        obligation="CI_GATES.md section 3 stage 1: dependency vulnerability scan",
    ),
)

# `ruff format --check` is a distinct obligation from linting and has no package of its own, so it is
# declared separately rather than given a `Tool` entry with a duplicate pin.
REQUIRED_INVOCATIONS: tuple[tuple[str, str], ...] = tuple(
    [(t.invocation, t.obligation) for t in STAGE1_TOOLS]
    + [("ruff format --check", "CI_GATES.md section 3 stage 1: format")]
)

# The stage 1 row of `CI_GATES.md` section 3, phrase by phrase, mapped to the thing that discharges it.
# `CFG-002` parses that row and asserts every phrase in it appears here and resolves to an invocation
# `run.sh` makes or a check this pipeline runs.
#
# This mapping is what stops the declaration above from being self-certifying. Deleting `mypy` from
# `STAGE1_TOOLS` would satisfy every other assertion in `CFG-002` - nothing missing, nothing unpinned -
# and fail this one, because the document still says stage 1 type-checks. The document is the authority
# and the code is what has to match it, which is the direction `AGENTS.md` section 10 puts them in.
STAGE1_REQUIREMENTS: tuple[tuple[str, str], ...] = (
    ("format", "ruff format --check"),
    ("lint", "ruff check"),
    ("type check", "mypy --strict"),
    ("secret scan", "SEC-SCAN"),
    ("dependency vulnerability scan", "pip-audit"),
    ("sast", "ruff check"),
)

# The rule families that make `ruff check` a SAST step rather than a style step. `S` is
# `flake8-bandit`, which is bandit's rule set reimplemented; `PGH` is what stops a bare suppression
# directive carrying no rule code from switching any of it off invisibly. Removing either family from
# `select` would leave a pipeline that still runs `ruff check` and no longer performs the SAST the
# stage 1 table requires, which is precisely the shape of weakening `CFG-002` exists to catch.
REQUIRED_RUFF_FAMILIES: tuple[tuple[str, str], ...] = (
    ("S", "flake8-bandit: the SAST rule set required by CI_GATES.md section 3 stage 1"),
    ("PGH", "blanket-noqa: a suppression with no rule code can switch off any of the above"),
)

# Security-family suppressions that are allowed, keyed by the path they are allowed in. Recorded here
# rather than read out of `pyproject.toml` and trusted, so that adding a suppression is a change to
# this list and therefore a change a reviewer sees next to the reason it is permitted.
#
# `S101` is `assert`. A test asserts; forbidding `assert` in the demonstration suite would mean
# rewriting every assertion in it into `if not ...: raise`, which is less readable and no more secure.
# No count is given here on purpose: the suite grows with every control, and a number in a comment no
# check reads would be stale within a commit. Note
# what is *not* here: the earlier version of this repository also suppressed `S105` and `S106` in that
# file, for the credential-shaped strings the secret-scan demonstrations need. It no longer does,
# because those vectors are assembled from fragments at run time - see the docstring on
# `TestCredentialIntroduced`. The suppression was removable, so it was removed.
ALLOWED_SECURITY_SUPPRESSIONS: dict[str, tuple[str, ...]] = {
    "tools/ci/selftest/test_hostile_changes.py": ("S101",),
    "tests/*.py": ("S101",),
}

# Type-check settings that must not be relaxed. `strict` is the setting; the other two are the ways
# `strict` gets defeated without being switched off, which is why they are named rather than left to a
# reviewer to notice.
REQUIRED_MYPY_SETTINGS: tuple[tuple[str, object], ...] = (
    ("strict", True),
    ("warn_unused_ignores", True),
    ("warn_unreachable", True),
)
FORBIDDEN_MYPY_SETTINGS: tuple[tuple[str, str], ...] = (
    ("ignore_errors", "switches off type checking while leaving strict = true in place"),
    ("disable_error_code", "switches off a category of error without switching off the check"),
    ("follow_imports", "'skip' or 'silent' makes an unchecked module look checked"),
)


def pyproject_path(root: Path) -> Path:
    return root / "pyproject.toml"


def read_pyproject(root: Path) -> dict[str, object]:
    with pyproject_path(root).open("rb") as handle:
        return tomllib.load(handle)


def ci_group(root: Path) -> list[str]:
    """The `ci` dependency group, as written.

    Returned as raw requirement strings rather than a parsed name-to-version mapping, because
    `CFG-002` needs to see a specifier that is not `==` in order to reject it. Parsing to a version
    would discard the distinction between `ruff==0.6.9` and `ruff>=0.6.9`, and that distinction is the
    whole of `AGENTS.md` section 8's dependency rule.
    """
    data = read_pyproject(root)
    groups = data.get("dependency-groups")
    if not isinstance(groups, dict):
        return []
    entries = groups.get("ci")
    if not isinstance(entries, list):
        return []
    return [str(entry) for entry in entries]


def app_dependencies(root: Path) -> list[str]:
    """Runtime dependencies from `[project]`, as written."""
    data = read_pyproject(root)
    project = data.get("project")
    if not isinstance(project, dict):
        return []
    entries = project.get("dependencies")
    if not isinstance(entries, list):
        return []
    return [str(entry) for entry in entries]


def requirements_text(root: Path) -> str:
    """The `ci` group as a requirements file, for the dependency scan to read on stdin.

    Emitted rather than committed. A committed copy is a second place a pin lives, and the failure
    mode is not hypothetical: the scan would report on the copy while the pipeline installed from the
    original.
    """
    return "".join(f"{line}\n" for line in ci_group(root))


def app_requirements_text(root: Path) -> str:
    return "".join(f"{line}\n" for line in app_dependencies(root))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="stage 1 toolchain declaration")
    parser.add_argument("--root", default=".", help="repository root")
    parser.add_argument(
        "--requirements",
        action="store_true",
        help="emit the pinned ci dependency group as a requirements file on stdout",
    )
    parser.add_argument(
        "--app-requirements",
        action="store_true",
        help="emit the pinned application dependencies as a requirements file on stdout",
    )
    args = parser.parse_args(argv)
    root = Path(args.root)

    if args.requirements:
        sys.stdout.write(requirements_text(root))
        return 0
    if args.app_requirements:
        sys.stdout.write(app_requirements_text(root))
        return 0

    for tool in STAGE1_TOOLS:
        print(f"{tool.requirement:24} {tool.invocation:24} {tool.obligation}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
