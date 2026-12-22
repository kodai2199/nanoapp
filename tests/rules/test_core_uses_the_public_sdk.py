"""The core reads the SDK only through its public modules and public names.

`nanoapp_sdk.spec` is the door for declarations and parameter checks, `wire` for the
protocol, `problem`, `errors` and `kinds` for their own subjects and `tooling.cli` for the
command line the core extends. A name that starts with an underscore, or a module the
SDK keeps to itself (`declare`, `runtime`, `transport`, `tooling.manifest`), is not
imported: when the core needs it, it becomes public in one of those modules.
"""

import ast
from pathlib import Path

import pytest

CORE = Path(__file__).resolve().parents[2] / "packages" / "nanoapp-core" / "src"
PUBLIC = {
    "nanoapp_sdk",
    "nanoapp_sdk.InputRun",
    "nanoapp_sdk.manifest",
    "nanoapp_sdk.spec",
    "nanoapp_sdk.values",
    "nanoapp_sdk.file",
    "nanoapp_sdk.problem",
    "nanoapp_sdk.errors",
    "nanoapp_sdk.kinds",
    "nanoapp_sdk.wire",
    "nanoapp_sdk.tooling.cli",
}


def private_imports(source: str) -> list[str]:
    """What `source` imports from the SDK that is not public: one line per import."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom) and node.level == 0:
            module = node.module or ""
            if module.split(".")[0] != "nanoapp_sdk":
                continue
            if module not in PUBLIC:
                found.append(f"from {module}")
            found += [
                f"from {module} import {alias.name}"
                for alias in node.names
                if alias.name.startswith("_")
                or (module == "nanoapp_sdk" and f"{module}.{alias.name}" not in PUBLIC)
            ]
        elif isinstance(node, ast.Import):
            found += [
                f"import {alias.name}"
                for alias in node.names
                if alias.name.split(".")[0] == "nanoapp_sdk"
                and alias.name not in PUBLIC
            ]
    return found


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("from nanoapp_sdk.values import convert_values", []),
        ("from nanoapp_sdk import wire as _protocol", []),
        ("from nanoapp_sdk.kinds import by_name", []),
        (
            "from nanoapp_sdk.declare.form import check_each",
            ["from nanoapp_sdk.declare.form"],
        ),
        (
            "from nanoapp_sdk.spec import _hidden",
            ["from nanoapp_sdk.spec import _hidden"],
        ),
        (
            "from nanoapp_sdk.tooling.manifest import KindSpec",
            ["from nanoapp_sdk.tooling.manifest"],
        ),
        (
            "from nanoapp_sdk.transport import run_dispatch",
            ["from nanoapp_sdk.transport"],
        ),
        ("import nanoapp_sdk.declare.params", ["import nanoapp_sdk.declare.params"]),
        ("import json\nfrom pathlib import Path", []),
    ],
)
def test_the_checker_tells_public_from_private(
    source: str, expected: list[str]
) -> None:
    assert private_imports(source) == expected


def test_the_core_imports_nothing_private_from_the_sdk() -> None:
    assert CORE.is_dir(), f"{CORE} is missing"
    found = [
        f"{path.relative_to(CORE)}: {line}"
        for path in sorted(CORE.rglob("*.py"))
        # the example plugins are authors' code, not the core's
        if path.relative_to(CORE).parts[:2] != ("nanoapp_core", "examples")
        for line in private_imports(path.read_text(encoding="utf-8"))
    ]
    assert found == []
