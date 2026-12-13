"""Core modules must be usable without loading the app, providers or the research graph."""

import ast
from graphlib import TopologicalSorter
from importlib.util import resolve_name
from pathlib import Path


def test_core_imports_stay_acyclic_and_independent_of_application_layers():
    root = Path(__file__).resolve().parents[1] / "backend" / "core"
    modules = {"backend.core." + source.stem: source for source in root.glob("*.py")}
    imports = TopologicalSorter()
    for module, source in modules.items():
        for node in ast.walk(ast.parse(source.read_bytes(), filename=str(source))):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                base = resolve_name("." * node.level + (node.module or ""), "backend.core")
                names = (
                    [base + "." + alias.name for alias in node.names]
                    if base in {"backend", "backend.core"}
                    else [base]
                )
            else:
                continue
            for name in names:
                if name.startswith("backend."):
                    assert name.startswith("backend.core."), f"{source.name}:{node.lineno} imports {name}"
                    if name in modules:
                        imports.add(module, name)
    imports.prepare()
