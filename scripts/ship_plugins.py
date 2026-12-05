"""Stage the first-party plugins where the wheel picks them up: `src/nanoapp/plugins/<name>/`.

uv run python scripts/ship_plugins.py [--out DIR]   # default src/nanoapp/plugins/

uv_build packs a package's folder only, and `plugins/` sits beside `src/`, so the plugins are copied in before
`uv build` (as the guide is built before it). What is copied is what a plugin needs to run: its project file,
its lock file, its licence and its sources; not its environment, caches or tests. The folder is gitignored.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PLUGINS = REPO / "plugins"
DEFAULT_OUT = REPO / "src" / "nanoapp" / "plugins"
# Not shipped: the plugin's environment, caches and its own tests (a plugin's tests run in the repository).
SKIPPED = shutil.ignore_patterns(
    ".*",
    "__pycache__",
    "*.pyc",
    "*.pyo",
    "tests",
    "test_*.py",
    "*_test.py",
    "conftest.py",
)


def plugin_folders(plugins: Path = PLUGINS) -> list[Path]:
    """The first-party plugin folders: each holds a `pyproject.toml`."""
    return sorted(
        path for path in plugins.iterdir() if (path / "pyproject.toml").is_file()
    )


def stage(out: Path = DEFAULT_OUT, plugins: Path = PLUGINS) -> list[str]:
    """Copy every plugin into `out` (emptied first); the names staged."""
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    names = []
    for folder in plugin_folders(plugins):
        shutil.copytree(folder, out / folder.name, ignore=SKIPPED)
        names.append(folder.name)
    return names


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--out", type=Path, default=DEFAULT_OUT, help="default: src/nanoapp/plugins"
    )
    args = parser.parse_args(argv)
    names = stage(args.out.resolve())
    print(f"plugins staged into {args.out}: {', '.join(names)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
