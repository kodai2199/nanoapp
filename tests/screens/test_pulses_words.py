"""The pulses run on screen (M9.2 D2): U1 to U4 through the app on the simulated source meter, real
worker, and no raw "vg", "ids" or "_" in any word the window shows, before, while and after, on each of the four plots, in English and Italian."""

from __future__ import annotations

import re
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest
from PySide6.QtCore import Qt

from tests.bridges_support import until, worker_token  # noqa: F401
from tests.conftest import ShownApp, require_pyarrow
from tests.harness.items import walk
from tests.harness.keys import Keys
from tests.screens.test_experiment_page_live_real import END, leave, open_experiment

pytest_plugins = ("tests.bridges_support",)

PYARROW = "pyarrow==26.0.1"  # what the plugin pins; its environment is built offline


def pyarrow_cached(folder: Path) -> bool:
    """Whether uv can install pyarrow with no network: CI's quick run has no such cache (D1 leaves
    the plugin out of the offline builds for that), the full run and a developer's machine have."""
    done = subprocess.run(
        ["uv", "pip", "install", "--offline", "--target", str(folder), PYARROW],
        capture_output=True,
        check=False,
    )
    return done.returncode == 0


Start = Callable[..., ShownApp]
PULSES = "pulses:pulses.form:pulses"
RAW = re.compile(r"\b(vg|vds|ids|ig)\b|_", re.IGNORECASE)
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


def drawn_titles(keys: Keys) -> list[str]:
    """The texts of the visible items that begin with a voltage (a plot title, an axis title), with their subscripts."""
    return [
        text
        for item in walk(keys.shown.window.contentItem(), "reading the titles")
        if isinstance(text := item.property("text"), str)
        and item.isVisible()
        and text.startswith("V<sub>")
    ]


def raw(keys: Keys) -> list[str]:
    return [t for t in shown_words(keys) if RAW.search(t)]


@pytest.mark.parametrize("pulsed", ["gate", "drain"])
@pytest.mark.parametrize("language", ["en", "it"])
def test_a_pulses_run_shows_no_raw_names(
    start_app: Start, tmp_path: Path, language: str, pulsed: str
) -> None:
    require_pyarrow(pyarrow_cached(tmp_path / "arrow"))
    levels = tmp_path / "pulses.csv"
    levels.write_text("level\n0\n1\n2\n0\n", encoding="utf-8")
    keys = open_experiment(
        start_app, tmp_path, PULSES, "Pulses",
        (1280, 900), files={"file": levels}, wait="0.05", other_wait="0.05",
        pulsed=pulsed, other_use="swept", other_start="0", other_stop="0.2", other_points="2",
    )  # fmt: skip
    assert keys.shown.bridges.language.setLanguage(language)
    keys.shown.settle()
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
    # a slow machine may first look when the run is over: the words are judged all the same
    keys.wait(lambda: keys.run.view["points"] > 0, "a first point")
    assert not (found := raw(keys)), found  # U3: Live while it goes
    keys.wait(lambda: keys.run.view["state"] in END, "the run's end")
    assert keys.run.view["state"] == "done", keys.run.view.get("error") or keys.run.view
    seen = []
    for plot in range(
        1, 5
    ):  # U4: each of the four plots, its axis titles and legend drawn
        keys.key(getattr(Qt.Key, f"Key_{plot}"), Qt.KeyboardModifier.AltModifier)
        for _ in range(3):
            keys.shown.window.grabWindow()
            keys.shown.settle()
        assert not (found := raw(keys)), (plot, found)
        seen.append(shown_words(keys))
        titles = drawn_titles(keys)
        wrong = "g" if pulsed == "drain" else "ds"
        assert not [t for t in titles if f"V<sub>{wrong}</sub>" in t], (plot, titles)
    # Alt+n shows plot n: no two plots say the same words
    assert all(a != b for i, a in enumerate(seen) for b in seen[i + 1 :]), seen
    leave(keys)
