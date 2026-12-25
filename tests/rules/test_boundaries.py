"""Import boundaries between the packages (M0 spec, F3).

The SDK may import the standard library and itself, nothing else; the core may also import the SDK,
and its table and export modules pyarrow and matplotlib (M3 spec, Q1).
The app may import the standard library, itself, PySide6 and the core, but not the SDK or a
plugin (M4 spec).
A plugin may import whatever its own environment holds, but of NanoApp only the SDK
(M1 spec, F18).
The check reads `import` statements, wherever they are in a file. It does not see
modules loaded by name at run time (`importlib.import_module("x")`).
"""

import ast
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent.parent / "src"
PACKAGES = SRC.parent / "packages"
PLUGINS = PACKAGES.parent / "plugins"
NANOAPP = {"nanoapp", "nanoapp_core", "nanoapp_sdk"}
# Extra imports allowed in single core modules, by file name (M3 spec, Q1).
CORE_EXTRA = {
    "table.py": {"pyarrow"},
    "export.py": {"pyarrow", "matplotlib"},
}


def foreign_imports(
    source: str, own: str, allowed: frozenset[str] | set[str] = frozenset()
) -> list[str]:
    """Top-level names imported by `source` that are not standard library, `own` or `allowed`."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            names = [node.module or ""]
        else:
            continue
        for name in names:
            top = name.split(".")[0]
            if top != own and top not in allowed and top not in sys.stdlib_module_names:
                found.append(top)
    return found


def violations(
    package_dir: Path,
    own: str,
    allowed: frozenset[str] | set[str] = frozenset(),
    extra: dict[str, set[str]] | None = None,
) -> list[str]:
    """One `path: module` line for every foreign import under `package_dir`.

    `extra` adds allowed names for single files, by path relative to `package_dir`.
    """
    lines = []
    for path in sorted(package_dir.rglob("*.py")):
        # The plugins and the SDK staged for the wheel (scripts/ship_plugins.py) are not the app's own code:
        # they are checked where they live.
        if own == "nanoapp" and path.relative_to(package_dir).parts[:1] in (
            ("plugins",),
            ("packages",),
        ):
            continue
        # The core's example plugins are plugins: they are checked as such below.
        if (
            own == "nanoapp_core"
            and path.relative_to(package_dir).parts[0] == "examples"
        ):
            continue
        here = set(allowed) | (extra or {}).get(
            path.relative_to(package_dir).as_posix(), set()
        )
        for name in foreign_imports(path.read_text(encoding="utf-8"), own, here):
            lines.append(f"{path.relative_to(package_dir).as_posix()}: {name}")
    return lines


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("import json, os.path\nfrom pathlib import Path", []),
        ("from . import kinds\nfrom .errors import LimitError", []),
        ("import nanoapp_sdk.kinds\nfrom nanoapp_sdk import run", []),
        ("import PySide6.QtCore", ["PySide6"]),
        ("from numpy import array", ["numpy"]),
        ("import nanoapp_core", ["nanoapp_core"]),
        ("from nanoapp.main import main", ["nanoapp"]),
        ("def late():\n    import pyvisa\n", ["pyvisa"]),
    ],
)
def test_checker_tells_foreign_imports_apart(source: str, expected: list[str]) -> None:
    assert foreign_imports(source, own="nanoapp_sdk") == expected


@pytest.mark.parametrize(
    ("folder", "own", "allowed", "extra"),
    [
        ("nanoapp-core", "nanoapp_core", {"nanoapp_sdk"}, CORE_EXTRA),
        ("nanoapp-sdk", "nanoapp_sdk", set(), None),
    ],
)
def test_package_imports_only_what_it_may(
    folder: str, own: str, allowed: set[str], extra: dict[str, set[str]] | None
) -> None:
    source_dir = PACKAGES / folder / "src" / own
    assert source_dir.is_dir(), f"{source_dir} is missing"
    assert violations(source_dir, own, allowed, extra) == []


def test_pyarrow_and_matplotlib_only_in_their_modules(tmp_path: Path) -> None:
    (tmp_path / "table.py").write_text("import pyarrow.parquet\n", encoding="utf-8")
    (tmp_path / "export.py").write_text(
        "import pyarrow\ndef png():\n    import matplotlib\n", encoding="utf-8"
    )
    (tmp_path / "another.py").write_text("import pyarrow\n", encoding="utf-8")
    (tmp_path / "third.py").write_text("import matplotlib\n", encoding="utf-8")
    found = violations(tmp_path, "nanoapp_core", {"nanoapp_sdk"}, CORE_EXTRA)
    assert found == [
        "another.py: pyarrow",
        "third.py: matplotlib",
    ]


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("import nanoapp_sdk.manifest\nfrom nanoapp_sdk import manifest", []),
        ("import json\nfrom nanoapp_core import runs", []),
        ("import PySide6.QtCore", ["PySide6"]),
        ("from numpy import array", ["numpy"]),
        ("from nanoapp.main import main", ["nanoapp"]),
        ("import transfer_curve", ["transfer_curve"]),
    ],
)
def test_core_may_import_the_sdk_and_nothing_else(
    source: str, expected: list[str]
) -> None:
    found = foreign_imports(source, own="nanoapp_core", allowed={"nanoapp_sdk"})
    assert found == expected


def test_sdk_may_not_import_the_core() -> None:
    assert foreign_imports("import nanoapp_core", own="nanoapp_sdk") == ["nanoapp_core"]


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("import json\nfrom nanoapp import app\nfrom . import theme", []),
        ("from PySide6.QtGui import QGuiApplication\nimport PySide6", []),
        ("from nanoapp_core import datafolder\nimport nanoapp_core.settings", []),
        ("from nanoapp_sdk import kinds", ["nanoapp_sdk"]),
        ("def late():\n    import transfer_curve\n", ["transfer_curve"]),
        ("from numpy import array", ["numpy"]),
    ],
)
def test_app_may_import_pyside6_and_the_core_and_nothing_else(
    source: str, expected: list[str]
) -> None:
    found = foreign_imports(source, own="nanoapp", allowed={"PySide6", "nanoapp_core"})
    assert found == expected


def test_app_imports_only_what_it_may() -> None:
    source_dir = SRC / "nanoapp"
    assert source_dir.is_dir(), f"{source_dir} is missing"
    # shiboken6 ships with PySide6: the app checks its Python wrappers are alive before use.
    allowed = {"PySide6", "shiboken6", "nanoapp_core"}
    assert violations(source_dir, "nanoapp", allowed) == []


@pytest.mark.parametrize(
    "source",
    [
        "from tools import shots",
        "import tools.shots",
        "from tools.fakes import run",
    ],
)
def test_the_app_checker_refuses_tools(source: str) -> None:
    found = foreign_imports(source, own="nanoapp", allowed={"PySide6", "nanoapp_core"})
    assert found == ["tools"]


def test_the_app_never_imports_tools() -> None:
    """`tools/` (the picture tool and the fakes) is not shipped: the app must run without it."""
    source_dir = SRC / "nanoapp"
    found = [
        path.relative_to(source_dir).as_posix()
        for path in sorted(source_dir.rglob("*.py"))
        if "tools" in foreign_imports(path.read_text(encoding="utf-8"), own="nanoapp")
    ]
    assert found == []


def test_the_plugins_staged_in_the_app_are_not_the_apps_own_code(
    tmp_path: Path,
) -> None:
    for name in ("plugins/fet-sweeps", "packages/nanoapp-sdk/src/nanoapp_sdk"):
        staged = tmp_path / name
        staged.mkdir(parents=True)
        (staged / "staged.py").write_text(
            "import numpy\nimport nanoapp_sdk\n", encoding="utf-8"
        )
    (tmp_path / "shell.py").write_text("import numpy\n", encoding="utf-8")
    assert violations(tmp_path, "nanoapp", {"PySide6"}) == ["shell.py: numpy"]


def nanoapp_imports(source: str) -> list[str]:
    """The parts of NanoApp other than the SDK that `source` imports."""
    return [
        name for name in foreign_imports(source, own="nanoapp_sdk") if name in NANOAPP
    ]


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("from nanoapp_sdk import Param, experiment, kinds\nimport numpy", []),
        ("import qcodes\nfrom helpers import sweep", []),
        ("import nanoapp_core.runs", ["nanoapp_core"]),
        ("def late():\n    from nanoapp.main import main\n", ["nanoapp"]),
    ],
)
def test_checker_tells_the_sdk_from_the_rest_of_nanoapp(
    source: str, expected: list[str]
) -> None:
    assert nanoapp_imports(source) == expected


def test_plugins_import_nothing_from_nanoapp_but_the_sdk() -> None:
    examples = PACKAGES / "nanoapp-core" / "src" / "nanoapp_core" / "examples"
    files = [
        p
        for folder in (PLUGINS, examples)
        for p in sorted(folder.rglob("*.py"))
        if ".venv" not in p.parts
    ]
    assert any(PLUGINS in p.parents for p in files), f"no plugin files under {PLUGINS}"
    assert examples / "iv-curve" / "iv_curve.py" in files
    found = [
        f"{p.relative_to(PACKAGES.parent)}: {n}"
        for p in files
        for n in nanoapp_imports(p.read_text(encoding="utf-8"))
    ]
    assert found == []
