"""The SDK must parse on every Python a plugin may use, not only on the app's.

CI runs this file on Python 3.11 to 3.14; newer syntax fails here before it reaches a lab.
"""

import ast
from pathlib import Path

SOURCE = Path(__file__).resolve().parent.parent / "src" / "nanoapp_sdk"


def test_every_source_file_parses_on_this_python() -> None:
    files = sorted(SOURCE.rglob("*.py"))
    assert files, f"no source files under {SOURCE}"
    for path in files:
        ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
