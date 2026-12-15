"""Stage the first-party plugins where the wheel picks them up: `src/nanoapp/plugins/<name>/`, and the SDK
beside them at `src/nanoapp/packages/nanoapp-sdk/`, with the plugin index `src/nanoapp/plugins-index.toml`
(the copy the app falls back to offline).

uv run python scripts/ship_plugins.py [--out DIR]   # default src/nanoapp/plugins/

uv_build packs a package's folder only, and `plugins/` sits beside `src/`, so the plugins are copied in before
`uv build` (as the guide is built before it). What is copied is what a plugin needs to run: its project file,
its lock file, its licence and its sources; not its environment, caches or tests. The folders are gitignored.
The SDK is staged because each plugin's lock file takes it from the path `../../packages/nanoapp-sdk`, which
inside the wheel is `nanoapp/packages/nanoapp-sdk`; this lasts until the plugins take the SDK from PyPI (D1).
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
SDK_SKIPPED = shutil.ignore_patterns(
    ".*", "__pycache__", "*.pyc", "*.pyo", "tests", "*.egg-info", "dist", "build"
)


def plugin_folders(plugins: Path = PLUGINS) -> list[Path]:
    """The first-party plugin folders: each holds a `pyproject.toml`."""
    return sorted(
        path for path in plugins.iterdir() if (path / "pyproject.toml").is_file()
    )


def sdk_folder(out: Path) -> Path:
    """Where the SDK is staged for the plugins in `out`: where their `../../packages/nanoapp-sdk` points."""
    return out.parent / "packages" / "nanoapp-sdk"


def stage(
    out: Path = DEFAULT_OUT, plugins: Path = PLUGINS, sdk: Path | None = None
) -> list[str]:
    """Copy every plugin into `out` and the SDK beside it (both emptied first); the plugin names staged.

    `sdk` is the SDK's source folder, by default the one next to `plugins`.
    """
    sdk = plugins.parent / "packages" / "nanoapp-sdk" if sdk is None else sdk
    shutil.rmtree(out, ignore_errors=True)
    shutil.rmtree(sdk_folder(out), ignore_errors=True)
    out.mkdir(parents=True)
    shutil.copytree(sdk, sdk_folder(out), ignore=SDK_SKIPPED)
    shutil.copy2(
        plugins.parent / "plugins-index.toml", out.parent
    )  # the app's offline list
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
    print(f"plugins and the SDK staged into {args.out.parent}: {', '.join(names)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
