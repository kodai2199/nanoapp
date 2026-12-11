"""The Python in "Writing an analysis" runs: each page's own code blocks, in order, in one namespace.

Blocks that pull a file in with `--8<--` are real plugin files, checked by the guide build and by the plugin's own
tests; only the code written in the page itself is run here.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

GUIDE = Path(__file__).resolve().parent.parent.parent / "guide"
FENCE = re.compile(r"^```python\n(.*?)^```$", re.S | re.M)
PAGES = [GUIDE / lang / "write" / "analysis.md" for lang in ("en", "it")]


def blocks(page: Path) -> list[str]:
    found = FENCE.findall(page.read_text(encoding="utf-8"))
    return [code for code in found if "--8<--" not in code]


@pytest.mark.parametrize("page", PAGES, ids=lambda page: page.parent.parent.name)
def test_the_python_of_writing_an_analysis_runs(page: Path) -> None:
    code = blocks(page)
    assert len(code) >= 3, "the page lost its examples"
    namespace: dict[str, object] = {"__name__": "guide_snippet"}
    for number, block in enumerate(code, 1):
        exec(compile(block, f"{page.name} block {number}", "exec"), namespace)  # noqa: S102
    assert "peak" in namespace
