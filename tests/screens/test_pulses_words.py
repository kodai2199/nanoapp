"""The pulses run on screen (M9.2 D2): U1 to U4 through the app on the simulated source meter, real
worker, and no raw "vg", "ids" or "_" in any word the window shows, before, while and after."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt

from tests.bridges_support import until, worker_token  # noqa: F401
from tests.conftest import ShownApp
from tests.harness.items import walk
from tests.harness.keys import Keys
from tests.screens.test_experiment_page_live_real import END, leave, open_experiment

pytest_plugins = ("tests.bridges_support",)

Start = Callable[..., ShownApp]
PULSES = "pulses:pulses.form:pulses"
RAW = re.compile(r"\b(vg|vds|ids|ig)\b|_")
FILE_NAME = re.compile(
    r"YYYY-MM-DD|\d{4}-\d\d-\d\d_"
)  # a run folder's name, and its pattern


def shown_words(keys: Keys) -> list[str]:
    """Every text of a visible item, as drawn: a subscript (`V<sub>g</sub>`) is the quantity name
    done right, so it is cut out; what stays is what a reader sees as plain letters. A file name
    (the run folder, its pattern) keeps its underscores by Q5."""
    found = []
    for item in walk(keys.shown.window.contentItem(), "reading the words"):
        text = item.property("text")
        if isinstance(text, str) and item.isVisible():
            if not FILE_NAME.search(text):
                found.append(
                    re.sub(r"<[^>]+>", "", re.sub(r"<sub>.*?</sub>", "", text))
                )
    return found


def raw(keys: Keys) -> list[str]:
    return [t for t in shown_words(keys) if RAW.search(t)]


def test_a_pulses_run_shows_no_raw_names(start_app: Start, tmp_path: Path) -> None:
    levels = tmp_path / "pulses.csv"
    levels.write_text("level\n0\n1\n2\n0\n", encoding="utf-8")
    keys = open_experiment(
        start_app, tmp_path, PULSES, "Pulses",
        (1280, 900), files={"file": levels}, wait="0.05", other_wait="0.05",
        other_use="swept", other_start="0", other_stop="0.2", other_points="2",
    )  # fmt: skip
    assert not (found := raw(keys)), found  # U1, U2: the form, the preview, the summary
    keys.ctrl(Qt.Key.Key_Return)
    keys.wait(lambda: keys.run.confirmReady, "the summary")
    keys.wait(
        lambda: bool(keys.shown.find("beforeRunDialog").property("opened")),
        "the summary open",
    )
    keys.shown.settle()
    assert not (found := raw(keys)), found
    keys.ctrl(Qt.Key.Key_Return)
    keys.wait(lambda: keys.run.view["state"] in ("starting", "running"), "the run")
    keys.wait(lambda: keys.run.view["state"] in END, "the run's end")
    assert keys.run.view["state"] == "done", {
        k: v
        for k, v in keys.run.view.items()
        if k in ("reason", "error", "log", "problem", "message")
    } or keys.run.view
    for _ in range(3):
        keys.shown.window.grabWindow()
        keys.shown.settle()
    assert not (found := raw(keys)), (
        found
    )  # U3, U4: Live, the readings, the progress, the log
    assert keys.shown.bridges.language.setLanguage("it")
    keys.shown.settle()
    assert not (found := raw(keys)), found  # the same words in Italian
    leave(keys)
