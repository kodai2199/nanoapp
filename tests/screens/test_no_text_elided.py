"""No visible text is cut off at the default window size, on every view the picture tool draws.

The Dev gallery drew every component at once and a test checked that nothing in it was elided. The
gallery is gone; this checks the real screens instead: each view of `tools/shots.py` (its own
window size, light theme), in English and in Italian. A text that is cut and is not listed here fails
the test, so a new elision is caught the day it is made.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from tests.harness.items import elided_texts, items_named

from tools import shots

pytest_plugins = ("tests.bridges_support",)

APP_VIEWS = sorted(
    name for name, view in shots.VIEWS.items() if isinstance(view, shots.AppView)
)

# Long data, cut on purpose with an ellipsis (its full text is the accessible name): a project name
# in the instruments breadcrumb, an experiment name in the Runs table, a run's settings line, a path (the data folder's, below).
MEANT_TO_ELIDE_PREFIXES = (
    "Project: ",
    "Progetto: ",
    "vds 0.1 V · Vg ",
    "Transfer curve",
    "Output curve",
    "Folder · ",
    "Cartella · ",
    "Cartella dei plugin dell’utente · ",  # the same, a path, of an author's plugin
    "3 projects · last opened ",
    "3\xa0progetti · ultimo aperto",
)


@pytest.mark.parametrize("language", ["en", "it"])
@pytest.mark.parametrize("name", APP_VIEWS)
def test_no_text_is_elided_at_the_default_size(
    name: str, language: str, qapp: Any, tmp_path: Path
) -> None:
    found: list[str] = []
    seen: list[bool] = []

    def inspect(window: Any, running: Any, recorded: Any) -> None:
        seen.append(True)
        content = window.contentItem()
        found.extend(elided_texts(content))
        # F9: a Runs table cell is given a share of the row and ends in "…" when its text is longer
        # (the tooltip says it whole), so the rows are the one place where a cut is by design.
        for row in items_named(content, "runRow"):
            for text in elided_texts(row):
                found.remove(text)
        # The data folder's path is cut in the middle by design (`SettingsData`): a runner's temp folder is
        # longer than the line, a short path is not, so whether it is cut depends on where the test runs.
        for path in items_named(content, "dataFolderPath"):
            for text in elided_texts(path):
                found.remove(text)

    problems: list[str] = []
    shots._draw_app(
        shots.VIEWS[name], "light", language, tmp_path, problems, name, inspect=inspect
    )
    assert not problems, problems
    assert seen, "the picture was never inspected"
    cut = [text for text in found if not text.startswith(MEANT_TO_ELIDE_PREFIXES)]
    assert cut == [], f"{name} {language}: text cut off: {cut}"
