"""Registry-as-source-of-truth guards.

PRM-009: no comparison against a role name anywhere in the codebase. Permissions are registry
codenames with scopes; a role is a configurable bundle (ADR-0013).
PRM-049: ``is_superuser`` is consulted in no authorization decision. Django's authentication flags
are not ZayClass authorization (ADR-0016).
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE_ROOTS = (ROOT / "platform_core", ROOT / "config", ROOT / "api")


def _python_files() -> Iterator[Path]:
    for base in SOURCE_ROOTS:
        yield from sorted(base.rglob("*.py"))


def _role_tokens() -> set[str]:
    text = (ROOT / "docs" / "security" / "PERMISSION-MATRIX.md").read_text(encoding="utf-8")
    for line in text.splitlines():
        if line.startswith("| Permission | Scope |"):
            cells = [cell.strip().strip("`") for cell in line.strip().strip("|").split("|")]
            return {cell for cell in cells[2:] if cell}
    raise AssertionError("the permission matrix must publish its role columns")


def _role_comparisons(tree: ast.AST, tokens: set[str]) -> Iterator[int]:
    for node in ast.walk(tree):
        if not isinstance(node, ast.Compare):
            continue
        for operand in [node.left, *node.comparators]:
            if isinstance(operand, ast.Constant) and operand.value in tokens:
                yield node.lineno
        for comparator in node.comparators:
            if isinstance(comparator, ast.Tuple | ast.Set | ast.List):
                for element in comparator.elts:
                    if isinstance(element, ast.Constant) and element.value in tokens:
                        yield node.lineno


def test_superuser_and_staff_flags_are_not_consulted() -> None:
    offenders = [
        str(path.relative_to(ROOT))
        for path in _python_files()
        if "is_superuser" in path.read_text(encoding="utf-8")
        or "is_staff" in path.read_text(encoding="utf-8")
    ]
    assert offenders == [], "Django auth flags must not drive authorization decisions"


def test_no_code_branches_on_a_role_name() -> None:
    tokens = _role_tokens()
    assert tokens, "role-name branching cannot be checked without the role columns"
    offenders = []
    for path in _python_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        offenders.extend(
            f"{path.relative_to(ROOT)}:{lineno}" for lineno in _role_comparisons(tree, tokens)
        )
    assert offenders == [], "role-name comparisons bypass the permission registry"
