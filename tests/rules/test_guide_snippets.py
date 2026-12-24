"""The Python in "Writing an analysis" runs: each page's own code blocks, in order, in one namespace.

Blocks that pull a file in with `--8<--` are real plugin files, checked by the guide build and by the plugin's own
tests; only the code written in the page itself is run here.
"""

from __future__ import annotations

import re
import sys
import types
from pathlib import Path

import pytest

GUIDE = Path(__file__).resolve().parent.parent.parent / "guide"
FENCE = re.compile(r"^```python\n(.*?)^```$", re.S | re.M)
PAGES = [GUIDE / lang / "write" / "analysis.md" for lang in ("en", "it")]


EXAMPLE = re.compile(
    r'^--8<-- "(packages/nanoapp-core/src/nanoapp_core/examples/[^":]+)"$', re.M
)


def blocks(page: Path) -> list[str]:
    """The page's Python; a whole example it includes runs too."""
    text = EXAMPLE.sub(
        lambda m: (GUIDE.parent / m[1]).read_text("utf-8").rstrip(),
        page.read_text(encoding="utf-8"),
    )
    found = FENCE.findall(text)
    return [code for code in found if "--8<--" not in code]


@pytest.mark.parametrize("page", PAGES, ids=lambda page: page.parent.parent.name)
def test_the_python_of_writing_an_analysis_runs(page: Path) -> None:
    code = blocks(page)
    assert len(code) >= 3, "the page lost its examples"
    namespace: dict[str, object] = {"__name__": "guide_snippet"}
    for number, block in enumerate(code, 1):
        exec(compile(block, f"{page.name} block {number}", "exec"), namespace)  # noqa: S102
    assert "peak_current" in namespace


CLASS_PAGES = [
    GUIDE / lang / "write" / name
    for name in ("classes.md", "form.md")
    for lang in ("en", "it")
]


@pytest.mark.parametrize(
    "page", CLASS_PAGES, ids=lambda page: f"{page.parent.parent.name}-{page.name}"
)
def test_the_python_of_the_class_form_and_the_form_runs(
    page: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each page's own blocks run in order, in one namespace that starts with the SDK's names.

    Compiled without this file's `from __future__ import annotations`: a class's annotations
    must be the objects themselves, as in a plugin file, for the SDK to read them."""
    code = blocks(page)
    assert len(code) >= 3, "the page lost examples"
    module = types.ModuleType(
        "guide_snippet"
    )  # a class's module must be one `sys.modules` has
    monkeypatch.setitem(sys.modules, module.__name__, module)
    namespace = module.__dict__
    exec("from nanoapp_sdk import *", namespace)  # noqa: S102
    for number, block in enumerate(code, 1):
        source = compile(
            block, f"{page.name} block {number}", "exec", dont_inherit=True
        )
        exec(source, namespace)  # noqa: S102
