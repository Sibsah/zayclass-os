"""Migration safety for the academic models (ERD.md section 2, 01-MODULE-BOUNDARIES.md section 14).

INT-110  - no migration drops or alters the type of a column on an academic model without a
           referenced ADR. This module reads the ``academics`` and ``enrollment`` migration sources
           themselves and refuses a ``RemoveField``, a ``DeleteModel`` or a type-changing
           ``AlterField`` that is not accompanied by an ``ADR-NNNN`` citation.

The analyst is exercised against a hostile synthetic migration as a negative control, so the passing
verdict over the real files is an inspection that can fail rather than a rule that never fires.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_APPS = ("academics", "enrollment")
_ADR_REFERENCE = re.compile(r"\bADR-\d{4}\b")
_COLUMN_DESTRUCTION = ("RemoveField", "DeleteModel")


@dataclass(frozen=True)
class _Migration:
    app: str
    name: str
    label: str
    source: str
    dependencies: tuple[tuple[str, str], ...]
    operations: tuple[ast.Call, ...]


def _assigned_value(class_node: ast.ClassDef, name: str) -> ast.AST | None:
    for statement in class_node.body:
        if isinstance(statement, ast.AnnAssign) and isinstance(statement.target, ast.Name):
            if statement.target.id == name:
                return statement.value
        elif isinstance(statement, ast.Assign):
            for target in statement.targets:
                if isinstance(target, ast.Name) and target.id == name:
                    return statement.value
    return None


def _dotted(node: ast.AST | None) -> str:
    if isinstance(node, ast.Call):
        return _dotted(node.func)
    if isinstance(node, ast.Attribute):
        parent = _dotted(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr
    if isinstance(node, ast.Name):
        return node.id
    return ""


def _keyword(call: ast.Call, name: str) -> ast.AST | None:
    for keyword in call.keywords:
        if keyword.arg == name:
            return keyword.value
    return None


def _string(node: ast.AST | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _created_fields(call: ast.Call) -> list[tuple[str, str]]:
    fields_node = _keyword(call, "fields")
    fields: list[tuple[str, str]] = []
    if isinstance(fields_node, ast.List | ast.Tuple):
        for element in fields_node.elts:
            if isinstance(element, ast.Tuple | ast.List) and len(element.elts) == 2:
                field_name = _string(element.elts[0])
                if field_name is not None:
                    fields.append((field_name, _dotted(element.elts[1])))
    return fields


def _parse_migration(app: str, path: Path, source: str) -> _Migration | None:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    class_node = next(
        (node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "Migration"),
        None,
    )
    if class_node is None:
        return None

    dependencies: list[tuple[str, str]] = []
    deps_node = _assigned_value(class_node, "dependencies")
    if isinstance(deps_node, ast.List):
        for element in deps_node.elts:
            try:
                pair = ast.literal_eval(element)
            except (ValueError, SyntaxError):
                continue
            if isinstance(pair, tuple) and len(pair) == 2:
                dependencies.append((str(pair[0]), str(pair[1])))

    operations: list[ast.Call] = []
    ops_node = _assigned_value(class_node, "operations")
    if isinstance(ops_node, ast.List):
        operations = [element for element in ops_node.elts if isinstance(element, ast.Call)]

    return _Migration(
        app=app,
        name=path.stem,
        label=f"domains/{app}/migrations/{path.name}",
        source=source,
        dependencies=tuple(dependencies),
        operations=tuple(operations),
    )


def _domain_migrations(app: str) -> list[_Migration]:
    directory = ROOT / "domains" / app / "migrations"
    modules: list[_Migration] = []
    for path in sorted(directory.glob("*.py")):
        if path.name == "__init__.py":
            continue
        parsed = _parse_migration(app, path, path.read_text(encoding="utf-8"))
        if parsed is not None:
            modules.append(parsed)
    return modules


def _in_dependency_order(modules: list[_Migration]) -> list[_Migration]:
    """Order the modules so a field's prior definition is seen before it is altered."""
    by_node = {(module.app, module.name): module for module in modules}
    ordered: list[_Migration] = []
    visited: set[tuple[str, str]] = set()

    def visit(node: tuple[str, str]) -> None:
        if node in visited or node not in by_node:
            return
        visited.add(node)
        for dependency in by_node[node].dependencies:
            visit(dependency)
        ordered.append(by_node[node])

    for node in sorted(by_node):
        visit(node)
    return ordered


def _violations(modules: list[_Migration]) -> list[str]:
    """Migration operations that destroy an academic column or change its type without an ADR."""
    field_types: dict[tuple[str, str], str] = {}
    findings: list[str] = []
    for module in _in_dependency_order(modules):
        adr_cited = bool(_ADR_REFERENCE.search(module.source))
        for call in module.operations:
            operation = _dotted(call.func).rsplit(".", 1)[-1]
            if operation == "CreateModel":
                model = _string(_keyword(call, "name"))
                if model is None:
                    continue
                for field_name, field_class in _created_fields(call):
                    field_types[(model.lower(), field_name)] = field_class
            elif operation == "AddField":
                model = _string(_keyword(call, "model_name"))
                field_name = _string(_keyword(call, "name"))
                if model is None or field_name is None:
                    continue
                field_types[(model.lower(), field_name)] = _dotted(_keyword(call, "field"))
            elif operation == "AlterField":
                model = _string(_keyword(call, "model_name"))
                field_name = _string(_keyword(call, "name"))
                if model is None or field_name is None:
                    continue
                key = (model.lower(), field_name)
                previous = field_types.get(key)
                new_class = _dotted(_keyword(call, "field"))
                if previous is not None and previous != new_class and not adr_cited:
                    findings.append(
                        f"{module.label}: AlterField {model}.{field_name} changes the column type "
                        f"from {previous} to {new_class} without citing an ADR"
                    )
                field_types[key] = new_class
            elif operation in _COLUMN_DESTRUCTION:
                if operation == "DeleteModel":
                    model = _string(_keyword(call, "name"))
                    field_name = None
                else:
                    model = _string(_keyword(call, "model_name"))
                    field_name = _string(_keyword(call, "name"))
                if operation == "RemoveField":
                    if model is not None and field_name is not None:
                        field_types.pop((model.lower(), field_name), None)
                elif model is not None:
                    for key in [key for key in field_types if key[0] == model.lower()]:
                        field_types.pop(key, None)
                if not adr_cited:
                    findings.append(f"{module.label}: {operation} on {model} without citing an ADR")
    return findings


_HOSTILE_SOURCE = """
from typing import Any, ClassVar

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies: ClassVar[list[tuple[str, str]]] = []

    operations: ClassVar[list[Any]] = [
        migrations.CreateModel(
            name="HostileRow",
            fields=[("amount", models.CharField(max_length=8))],
        ),
        migrations.AlterField(
            model_name="hostilerow",
            name="amount",
            field=models.IntegerField(),
        ),
        migrations.RemoveField(model_name="hostilerow", name="amount"),
    ]
"""

_PRECISE_SOURCE = """
from typing import Any, ClassVar

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies: ClassVar[list[tuple[str, str]]] = []

    operations: ClassVar[list[Any]] = [
        migrations.CreateModel(
            name="BenignRow",
            fields=[("amount", models.CharField(max_length=8))],
        ),
        migrations.AlterField(
            model_name="benignrow",
            name="amount",
            field=models.CharField(max_length=32),
        ),
    ]
"""


def test_academic_migrations_do_not_destroy_columns_without_an_adr() -> None:
    """INT-110.academic_model_migration_safety: the real migration sources are inspected, and no
    destructive or type-changing operation appears without an ADR citation."""
    modules = [module for app in _APPS for module in _domain_migrations(app)]
    nodes = {(module.app, module.name) for module in modules}
    assert ("academics", "0007_staff_tenant_fkeys") in nodes
    assert ("enrollment", "0006_guardian_relationship_lifecycle") in nodes
    assert sum(len(module.operations) for module in modules) > 0
    assert _violations(modules) == []


def test_the_safety_analyst_refuses_a_destructive_column_migration() -> None:
    """INT-110.academic_model_migration_safety: a hostile migration that drops a column or changes
    its type without a decision is reported, so the real-file verdict is not a tautology."""
    hostile = _parse_migration("academics", Path("0008_hostile.py"), _HOSTILE_SOURCE)
    assert hostile is not None
    findings = _violations([hostile])
    assert any(
        "AlterField" in finding and "changes the column type" in finding for finding in findings
    )
    assert any("RemoveField" in finding for finding in findings)


def test_the_safety_analyst_permits_a_metadata_change_and_an_adr_citation() -> None:
    """INT-110.academic_model_migration_safety: the analyst discriminates a type change from a
    metadata change, and accepts a destruction that cites an ADR."""
    precise = _parse_migration("academics", Path("0009_precise.py"), _PRECISE_SOURCE)
    assert precise is not None
    assert _violations([precise]) == []

    cited_source = _HOSTILE_SOURCE.replace(
        "operations: ClassVar[list[Any]] = [",
        "# Authorised by ADR-0017 (restriction and tombstoning).\n    operations: ClassVar[list[Any]] = [",
    )
    cited = _parse_migration("academics", Path("0010_cited.py"), cited_source)
    assert cited is not None
    assert _violations([cited]) == []
