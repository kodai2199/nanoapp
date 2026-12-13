"""The line under an opened run's title does not say again what the title says: an analysis
result's name starts with its analysis (the title), so only the rest is new; a name equal to the
title leaves the date alone."""

from __future__ import annotations

import json
from pathlib import Path

from tests.bridges_support import until
from tests.harness.runs import Make, RunsScreen
from tests.screens.test_runs_analysis_parameters import card, read_two

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.runs",
    "tests.runs_support",
)

DECLARED = {"en": "Threshold voltage", "it": "Tensione di soglia"}
PARTS = {"analysis": "fet-analyses:threshold_voltage", "name": DECLARED, "runs": 2}


def named(project: Path, stored: str, parts: dict | None) -> None:
    """The analysis result `ana` of `read_two`, under the name `stored` with `parts`."""
    read_two(project)
    path = project / "ana" / "run.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    record["name"] = stored
    if parts is not None:
        record["name_parts"] = parts
    path.write_text(json.dumps(record), encoding="utf-8")


def language(screen: RunsScreen, code: str) -> None:
    screen.handle("shell.nav.languageSwitch").activated.emit(code)
    until(lambda: screen.shown.bridges.language.snapshot["language"] == code, what=code)
    screen.shown.settle()


def subtitle(screen: RunsScreen) -> str:
    return str(screen.visible("view.header").property("subtitle"))


def test_an_analysis_subtitle_says_only_what_its_title_does_not(
    runs_screen: Make,
) -> None:
    screen = card(
        runs_screen(lambda project: named(project, "Threshold voltage · 2 runs", PARTS))
    )
    assert screen.visible("view.header").property("title") == "Threshold voltage"
    assert subtitle(screen).startswith("2 runs · ")
    assert "Threshold voltage" not in subtitle(screen)
    language(screen, "it")
    assert screen.visible("view.header").property("title") == "Tensione di soglia"
    assert subtitle(screen).startswith("2 misure · ")
    assert "soglia" not in subtitle(screen)


def test_a_name_equal_to_the_title_leaves_the_date_alone(runs_screen: Make) -> None:
    screen = card(
        runs_screen(lambda project: named(project, "Threshold voltage", None))
    )
    assert screen.visible("view.header").property("title") == "Threshold voltage"
    assert "Threshold voltage" not in subtitle(screen)
    assert not subtitle(screen).startswith("Run")
    assert subtitle(screen) != ""
