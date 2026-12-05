"""No module of the app uses Qt Graphs: the plots are Qt Quick Shapes (M7 step 1b, D3)."""

from __future__ import annotations

import re
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
USES = re.compile(r"\bQtGraphs\b")


def test_no_python_or_qml_file_in_src_names_qtgraphs() -> None:
    found = [
        path.relative_to(SRC).as_posix()
        for path in sorted(SRC.rglob("*"))
        if path.suffix in {".py", ".qml"} and USES.search(path.read_text("utf-8"))
    ]
    assert found == []
