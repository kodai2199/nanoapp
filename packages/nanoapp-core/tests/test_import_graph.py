"""The core's modules import each other in one direction only.

A cycle (even one dodged with a `TYPE_CHECKING` block or an import inside a function) means
a type or an error sits in the wrong module. The graph is read from the source with `ast`,
every import counted, wherever it stands; each module must also import alone.
"""

import ast
import subprocess
import sys
from pathlib import Path

import pytest

import nanoapp_core

CORE = Path(nanoapp_core.__file__).parent
MODULES = sorted(p.stem for p in CORE.glob("*.py") if p.stem != "__init__")


def _imports(module: str) -> set[str]:
    """The core modules `module` imports, anywhere in its source."""
    found: set[str] = set()
    for node in ast.walk(ast.parse((CORE / f"{module}.py").read_text())):
        if isinstance(node, ast.ImportFrom) and node.module:
            if node.module == "nanoapp_core":
                found.update(a.name for a in node.names if a.name in MODULES)
            elif node.module.startswith("nanoapp_core."):
                found.add(node.module.split(".")[1])
        elif isinstance(node, ast.Import):
            found.update(
                a.name.split(".")[1]
                for a in node.names
                if a.name.startswith("nanoapp_core.")
            )
    found.discard(module)
    return found & set(MODULES)


def _cycle(graph: dict[str, set[str]]) -> list[str] | None:
    """One import cycle as a list of modules (first repeated at the end), or None."""
    done: set[str] = set()

    def visit(module: str, path: list[str]) -> list[str] | None:
        if module in path:
            return path[path.index(module) :] + [module]
        if module in done:
            return None
        for other in sorted(graph[module]):
            found = visit(other, path + [module])
            if found:
                return found
        done.add(module)
        return None

    for module in sorted(graph):
        found = visit(module, [])
        if found:
            return found
    return None


def test_the_core_modules_import_each_other_without_a_cycle():
    graph = {module: _imports(module) for module in MODULES}
    cycle = _cycle(graph)
    assert cycle is None, "import cycle: " + " -> ".join(cycle or [])


def test_the_cycle_finder_sees_a_cycle():
    assert _cycle({"a": {"b"}, "b": {"c"}, "c": {"a"}}) == ["a", "b", "c", "a"]
    assert _cycle({"a": {"b", "c"}, "b": {"c"}, "c": set()}) is None


@pytest.mark.parametrize("module", [m for m in MODULES if m != "__main__"])
def test_each_core_module_imports_alone(module):
    done = subprocess.run(
        [sys.executable, "-c", f"import nanoapp_core.{module}"],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert done.returncode == 0, done.stderr[-600:]
