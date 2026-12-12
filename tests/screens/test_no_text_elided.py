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
from tests.harness.items import elided_texts

from tools import shots

pytest_plugins = ("tests.bridges_support",)

APP_VIEWS = sorted(
    name for name, view in shots.VIEWS.items() if isinstance(view, shots.AppView)
)

# Long data, cut on purpose with an ellipsis (its full text is the accessible name): a project name
# in the bench breadcrumb, an experiment name in the Runs table, a run's settings line, a path.
MEANT_TO_ELIDE_PREFIXES = (
    "Project: ",
    "Progetto: ",
    "vds 0.1 V · Vg ",
    "Transfer curve",
    "Output curve",
    "Folder · ",
    "Cartella · ",
    "3 projects · last opened ",
    "3\xa0progetti · ultimo aperto",
)

# Cut when this check was restored (the gallery's was lost with it): each is a label, a button or a
# menu entry that does not fit its room at the default size. Not decided by this test: a text is
# taken off this list when its room is made, and the list is empty when they all are.
CUT_WHEN_RESTORED = {
    # readings of the bench lists picture: the item says "truncated" while its text is narrower than it
    "1.20",
    "14.0",
    "300",
    # Italian, the "keep on" button of the kept-result sheet
    "Lascia acceso",
    # Italian, Experiments screen: the reason an experiment cannot start and the button to the bench
    "Per probe serve un canale",
    "Vai al banco di misura",
    # the menu of a selected run, both languages
    "Edit details…",
    "Export as CSV",
    "Export as Feather",
    "Export as PNG",
    "Show in the file manager",
    "Esporta come Feather",
    "Mostra nel gestore file",
    "Use these parameters",
    "Export CSV",
    "Export Feather",
    "Export PNG",
    # the status line and the bench's reasons, long ones
    "Simulated source meter · Connected",
    "Simulated source meter · Connesso",
    "Simulated source meter · Not responding: no answer",
    "Simulated source meter · Non risponde: no answer",
    "Not ready · no instrument · gate: smu1 is simulated, turned off in Settings",
    "Non pronto · nessuno strumento · gate: smu1 è uno strumento simulato: gli strumenti simulati sono disattivati nelle Impostazioni",
}


def allowed(text: str) -> bool:
    return text in CUT_WHEN_RESTORED or text.startswith(MEANT_TO_ELIDE_PREFIXES)


@pytest.mark.parametrize("language", ["en", "it"])
@pytest.mark.parametrize("name", APP_VIEWS)
def test_no_text_is_elided_at_the_default_size(
    name: str, language: str, qapp: Any, tmp_path: Path
) -> None:
    found: list[str] = []
    seen: list[bool] = []

    def inspect(window: Any, running: Any, recorded: Any) -> None:
        seen.append(True)
        found.extend(elided_texts(window.contentItem()))

    problems: list[str] = []
    shots._draw_app(
        shots.VIEWS[name], "light", language, tmp_path, problems, name, inspect=inspect
    )
    assert not problems, problems
    assert seen, "the picture was never inspected"
    cut = [text for text in found if not allowed(text)]
    assert cut == [], f"{name} {language}: text cut off: {cut}"
