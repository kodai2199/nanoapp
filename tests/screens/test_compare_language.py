"""The Compare legend follows the app's language, in the real app (a switch while a comparison
is open): the parameters' labels change, as the axis titles do."""

from __future__ import annotations

from pathlib import Path

from tests.bridges_support import act, until
from tests.harness.compare import compare_run
from tests.harness.runs import Make
from tests.bridges.test_bridges_compare import ANALYSIS, _made_by

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.runs",
    "tests.runs_support",
)


def test_the_compare_legend_follows_a_language_switch(runs_screen: Make) -> None:
    def made(project: Path) -> None:
        _made_by(
            compare_run(project / "a", "A"),
            ANALYSIS,
            [{"name": "channel_length", "value": 2e-05, "unit": "m"}],
        )
        _made_by(
            compare_run(project / "b", "B", scale=2.0),
            ANALYSIS,
            [{"name": "channel_length", "value": 1e-05, "unit": "m"}],
        )

    screen = runs_screen(made)
    bridges = screen.shown.bridges
    folders = [str(screen.project / name) for name in ("a", "b")]
    bridges.compare.open(folders)

    def legend() -> list[str]:
        plots = bridges.compare.plots
        return [s["label"] for s in plots[0]["series"] if s["legend"]] if plots else []

    until(lambda: legend(), what="the comparison")
    assert legend() == ["Channel length = 20 \u00b5m", "Channel length = 10 \u00b5m"]
    assert act(bridges.language, "setLanguage", code="it")["ok"]
    until(
        lambda: legend()[0].startswith("Lunghezza del canale"),
        what="the legend in Italian",
    )
    assert legend() == [
        "Lunghezza del canale = 20 \u00b5m",
        "Lunghezza del canale = 10 \u00b5m",
    ]
    assert act(bridges.language, "setLanguage", code="en")["ok"]
    until(
        lambda: legend()[0].startswith("Channel length"), what="the legend in English"
    )
