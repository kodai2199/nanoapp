"""`scripts/translations.py --check` passes on the repository: the .ts files and the .qm files are current."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "scripts" / "translations.py"


def tools_found() -> bool:
    return all(
        (Path(sys.executable).parent / name).is_file() or shutil.which(name)
        for name in ("pyside6-lupdate", "pyside6-lrelease")
    )


def test_the_translation_files_are_current() -> None:
    if not tools_found():
        pytest.skip("pyside6-lupdate or pyside6-lrelease not found")
    done = subprocess.run(
        [sys.executable, str(SCRIPT), "--check"],
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert done.returncode == 0, done.stderr
