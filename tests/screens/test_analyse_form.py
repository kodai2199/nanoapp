"""The analysis form (M8 step 7a): column dropdowns, settings, sample fields, Start, by real QML and
QTest events. The job that runs the analysis is a fake (`_work`); the core's own run is tested elsewhere."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from nanoapp_core.problems import Problem
from PySide6.QtCore import Qt

from nanoapp.bridges import analyses as analyses_module
from tests.harness.runs import Make, RunsScreen
from tests.runs_support import quick_run, stamp
from tests.screens.test_analyse_sheet import ask, gone, install, plain, sheet  # noqa: F401
from tests.screens.test_runs_analysis_parameters import (
    form_cards,
    form_cells,
    headings,
)

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.runs",
    "tests.runs_support",
)

FIT = {"vg": "V", "i": "A", "elapsed": "s"}
WIDTH = {"name": "width", "type": "float", "unit": "m"}
LENGTH = {"name": "length", "type": "float", "unit": "m", "remember": "sample"}


def world(project: Path) -> None:
    for n in range(3):
        quick_run(
            project / f"r{n}",
            started=stamp(n * 5),
            name=f"S{n + 1}",
            entry="a:exp",
            sample="chip 4",
        )


def apart(project: Path) -> None:
    """Three runs of three samples."""
    for n in range(3):
        quick_run(
            project / f"r{n}",
            started=stamp(n * 5),
            name=f"S{n + 1}",
            entry="a:exp",
            sample=f"chip {n + 1}",
        )


@pytest.fixture
def lab(install: Callable[..., None]) -> None:  # noqa: F811
    install(
        lab=[
            analysis_block(
                "a:cond",
                "Conductance",
                FIT,
                optional=("elapsed",),
                parameters=[WIDTH, LENGTH],
            )
        ]
    )


def analysis_block(*args: Any, **kwargs: Any) -> dict:
    from core_support import analyses as support

    return support.analysis_block(*args, **kwargs)


class Started:
    """What the fake job was asked to run."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.folder = ""


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> Started:
    found = Started()

    class Runner:
        def stop(self) -> None:
            pass

    def work(runner, ref, folders, params, chosen, owner, per_sample, stopped):
        found.calls.append((ref, [str(f) for f in folders], params, chosen, per_sample))
        return found.folder, "done", ""

    monkeypatch.setattr(analyses_module, "_runner", lambda _folders: Runner())
    monkeypatch.setattr(analyses_module, "_work", work)
    return found


def form(screen: RunsScreen) -> Any:
    return screen.handle("analyseForm")


def open_form(screen: RunsScreen, count: int = 1) -> None:
    ask(screen, count)
    screen.key(Qt.Key.Key_Return)
    screen.open_at("analyseForm")
    gone(screen, "analyseSheet")


def sample_cards(screen: RunsScreen) -> list[Any]:
    """The sample cards the form draws now, in sample order."""
    return [c for c in screen.handle("analyseForm.sampleCards").all() if c.shown()]


def picker(screen: RunsScreen, column: str) -> Any:
    """The dropdown that picks the column for input `column`."""
    return screen.handle("analyseForm.pickers").where(column=column).part("box.field")


def fields(screen: RunsScreen) -> dict[str, list[Any]]:
    """The parameter fields by label, handles (a label twice: once for each sample)."""
    found: dict[str, list[Any]] = {}
    for cell in form_cells(screen):
        found.setdefault(cell.part("label").property("text"), []).append(cell)
    return found


def fill(screen: RunsScreen, label: str, text: str, index: int = 0) -> None:
    screen.type_into(fields(screen)[label][index], text)


def start_enabled(screen: RunsScreen) -> bool:
    return bool(screen.handle("analyseForm.startButton").property("enabled"))


def test_enter_opens_the_form_with_the_columns_picked_and_start_waits_for_what_is_needed(
    runs_screen: Make, lab: None
) -> None:
    screen = runs_screen(world)
    open_form(screen)
    assert form(screen).property("title") == "Conductance"
    # the columns are picked, the optional one may be left out
    assert picker(screen, "vg").property("currentText") == "vg"
    assert picker(screen, "i").property("currentText") == "i"
    assert picker(screen, "elapsed").property("currentText") in (
        "elapsed",
        "None",
    )
    # the setting and the sample field are empty: Start waits
    assert sorted(fields(screen)) == ["length", "width"]
    assert not start_enabled(screen)
    assert sample_cards(screen)[0].property("title") == "Sample chip 4"
    fill(screen, "width", "1e-6")
    assert not start_enabled(screen)
    fill(screen, "length", "2e-6")
    screen.wait(lambda: start_enabled(screen), "Start enabled")
    fill(screen, "length", "abc")
    screen.wait(lambda: not start_enabled(screen), "Start disabled again")
    screen.key(Qt.Key.Key_Escape)
    gone(screen, "analyseForm")
    screen.wait(lambda: screen.focus_name() == "runTable", "the focus is back")


def test_start_runs_the_analysis_with_the_form_and_the_result_opens_in_the_run_view(
    runs_screen: Make, lab: None, started: Started
) -> None:
    screen = runs_screen(world)
    started.folder = screen.rows()[1]["folder"]
    open_form(screen, 2)
    fill(screen, "width", "1e-6")
    fill(screen, "length", "3e-6")
    screen.wait(lambda: start_enabled(screen), "Start enabled")
    screen.shown.click(screen.handle("analyseForm.startButton").item())
    screen.wait(lambda: screen.is_opened(), "the result opened")
    assert screen.runs.opened["folder"] == started.folder
    ref, folders, params, chosen, per_sample = started.calls[0]
    assert ref.endswith("a:cond")
    assert folders == [r["folder"] for r in screen.rows()[:2]]
    assert chosen["vg"] == "vg" and chosen["i"] == "i"
    assert params == {"width": 1e-6}  # a sample field goes with its sample
    assert [v["length"] for v in per_sample.values()] == [3e-6]
    gone(screen, "analyseForm")


def device_params() -> list[dict]:
    """The SDK's three device fields as the manifest carries them."""
    heading = {"en": "Device", "it": "Dispositivo"}
    return [
        {
            "name": name,
            "type": "float",
            "unit": unit,
            "remember": "sample",
            "label": {"en": en, "it": it},
            "heading": heading,
        }
        for name, unit, en, it in (
            ("channel_length", "m", "Channel length", "Lunghezza del canale"),
            ("channel_width", "m", "Channel width", "Larghezza del canale"),
            ("oxide_capacitance", "F/m2", "Oxide capacitance", "Capacità dell'ossido"),
        )
    ]


@pytest.mark.parametrize("code", ["en", "it"])
@pytest.mark.parametrize("several", [False, True])
def test_the_sample_cards_draw_the_device_fields_and_their_values_reach_the_request(
    runs_screen: Make,
    install: Callable[..., None],  # noqa: F811
    started: Started,
    code: str,
    several: bool,
) -> None:
    install(
        lab=[analysis_block("a:cond", "Conductance", FIT, parameters=device_params())]
    )
    screen = runs_screen(apart if several else world)
    assert screen.shown.bridges.language.setLanguage(code)
    started.folder = screen.rows()[0]["folder"]
    open_form(screen, 3 if several else 2)
    labels = {
        "en": ["Channel length", "Channel width", "Oxide capacitance"],
        "it": ["Lunghezza del canale", "Larghezza del canale", "Capacità dell'ossido"],
    }[code]
    cards = sample_cards(screen)
    assert len(cards) == (3 if several else 1)
    found = fields(screen)
    assert sorted(found) == sorted(labels)
    assert all(len(items) == len(cards) for items in found.values())
    heading = {"en": "Device", "it": "Dispositivo"}[code]
    drawn = [text for card in form_cards(screen) for text in headings(card)]
    assert drawn == [heading] * len(cards)
    for label, number in zip(labels, ("2e-5", "1e-4", "3e-8")):
        for at in range(len(cards)):
            assert found[label][at].property("visible")
            fill(screen, label, number, at)
    screen.wait(lambda: start_enabled(screen), "Start enabled")
    screen.shown.click(screen.handle("analyseForm.startButton").item())
    screen.wait(lambda: bool(started.calls), "the analysis asked")
    per_sample = started.calls[0][4]
    want = {"channel_length": 2e-5, "channel_width": 1e-4, "oxide_capacitance": 3e-8}
    if several:
        assert sorted(per_sample) == ["chip 1", "chip 2", "chip 3"]
        assert all(v == want for v in per_sample.values())
    else:
        assert per_sample == {"chip 4": want}


def test_a_newer_save_stops_start_and_never_changes_the_open_form(
    runs_screen: Make,
    install: Callable[..., None],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install(lab=[analysis_block("a:cond", "Conductance", FIT, parameters=[WIDTH])])
    screen = runs_screen(world)
    open_form(screen)
    fill(screen, "width", "2")
    screen.wait(lambda: start_enabled(screen), "Start enabled")
    analyses = screen.shown.bridges.analyses
    kept = analyses._form
    mistake = [Problem("plugin-mistake", {"text": "line 3"})]
    monkeypatch.setattr(
        analyses, "_newer_problem", lambda _: mistake[0] if mistake else None
    )
    analyses.pluginsChanged.emit()
    screen.wait(lambda: not start_enabled(screen), "Start off")
    line = screen.handle("analyseForm.errorLine")
    assert line.property("visible") and "line 3" in line.property("text")
    mistake.clear()
    analyses.pluginsChanged.emit()
    screen.wait(lambda: start_enabled(screen), "Start on again")
    assert not line.property("visible")
    # the words and the defaults come from the form as it was opened
    form(screen).invoke("defaults")
    assert screen.shown.bridges.language.setLanguage("it")
    screen.shown.settle()
    assert analyses._form is kept
