"""What the environment tests share: a tiny package to build and the `uv` guard."""

import shutil
import subprocess
from pathlib import Path

import pytest

needs_uv = pytest.mark.skipif(shutil.which("uv") is None, reason="uv is not installed")

BUILD_SYSTEM = """
[build-system]
requires = ["uv_build>=0.9,<0.14"]
build-backend = "uv_build"
"""


def make_thing(root: Path, name: str, version: str) -> Path:
    """A tiny pure-Python package `<name>` whose VERSION constant is `version`."""
    folder = root / f"{name}-{version}"
    (folder / "src" / name).mkdir(parents=True)
    (folder / "pyproject.toml").write_text(
        f'[project]\nname = "{name}"\nversion = "{version}"\n'
        f'requires-python = ">=3.11"\ndependencies = []\n{BUILD_SYSTEM}',
        encoding="utf-8",
    )
    (folder / "src" / name / "__init__.py").write_text(
        f'VERSION = "{version}"\n', encoding="utf-8"
    )
    return folder


def version_in(python: Path) -> str:
    out = subprocess.run(
        [str(python), "-c", "import thing; print(thing.VERSION)"],
        capture_output=True,
        text=True,
        check=True,
    )
    return out.stdout.strip()
