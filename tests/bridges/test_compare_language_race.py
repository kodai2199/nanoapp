"""The Compare legend and names across a switch of the app's language: a comparison read that was
begun in one language and lands after the app switched to another is worded again, whole, in the
language of now (the worker read the language, and met the translator, at different moments). The
read is held after it worded the parameters' labels and before it words the names, so the switch
always falls in the middle of it. A choice that differs between the runs reads as its declared
label, in each language."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

import pytest
from nanoapp.bridges import compare as compare_bridge
from nanoapp.bridges.compare import Compare
from nanoapp_core.record import RUN_FILE
from nanoapp_core.store import Store, read_json

from tests.bridges_support import Set, until
from tests.harness.compare import compare_run
from tests.runs_support import Held, Rig
from tests.bridges.test_analysis_names_app import (
    DECLARED,
    I18N,
    MANY,
    ONE,
    set_language,
)
from tests.bridges.test_bridges_compare import ANALYSIS, _made_by

pytest_plugins = ("tests.bridges_support", "tests.runs_support")

LENGTHS = {
    "en": ["Channel length = 20 \u00b5m", "Channel length = 10 \u00b5m"],
    "it": ["Lunghezza del canale = 20 \u00b5m", "Lunghezza del canale = 10 \u00b5m"],
}
CHOICES = {
    "en": ["Regime = Linear", "Regime = Saturation"],
    "it": ["Regime = Lineare", "Regime = Saturazione"],
}
LENGTH = (
    {"name": "channel_length", "value": 2e-05, "unit": "m"},
    {"name": "channel_length", "value": 1e-05, "unit": "m"},
)
REGIME = (
    {"name": "regime", "value": "linear"},
    {"name": "regime", "value": "saturation"},
)
NAMES = {
    "en": ["Threshold voltage · 2 runs", "Threshold voltage · S1"],
    "it": ["Tensione di soglia · 2\u00a0misure", "Tensione di soglia · S1"],
}


@pytest.fixture
def bridges(make_set: Callable[..., Set]) -> Set:
    return make_set(i18n=I18N)


@pytest.fixture
def compare(bridges: Set, rig: Callable[..., Rig]) -> Iterator[tuple[Compare, Rig]]:
    project = rig()
    bridge = Compare(bridges.context, bridges.shell)
    bridges.language.languageChanged.connect(bridge.relabel)
    yield bridge, project
    bridge.shutdown()
    bridge.release()


def two(project: Rig, first: dict, second: dict) -> list[str]:
    """Two analysis results of the threshold voltage, with one parameter each, named by their parts."""
    found = []
    for folder, parameter, parts, stored in (
        ("a", first, MANY, NAMES["en"][0]),
        ("b", second, ONE, NAMES["en"][1]),
    ):
        path = _made_by(
            compare_run(project.project / folder, stored),
            {**ANALYSIS, "name": DECLARED},
            [parameter],
        )
        record = read_json(path / RUN_FILE)
        Store(path / RUN_FILE, None).write({**record, "name_parts": parts})
        found.append(str(path))
    return found


def legend(bridge: Compare) -> list[str]:
    plots = bridge.plots
    return [s["label"] for s in plots[0]["series"] if s["legend"]] if plots else []


@pytest.mark.parametrize(("before", "after"), [("en", "it"), ("it", "en")])
def test_a_comparison_read_across_a_switch_of_language_is_worded_whole_in_the_new_one(
    bridges: Set,
    compare: tuple[Compare, Rig],
    monkeypatch: pytest.MonkeyPatch,
    before: str,
    after: str,
) -> None:
    bridge, project = compare
    set_language(bridges, before)
    folders = two(project, *LENGTH)
    gate = Held()
    real = compare_bridge._names

    def waiting(*args: Any) -> Any:
        gate.started.set()
        assert gate.gate.wait(30)
        return real(*args)

    monkeypatch.setattr(compare_bridge, "_names", waiting)
    bridge.open(folders)
    until(gate.started.is_set, what="the read")
    set_language(
        bridges, after
    )  # the parameters' labels were worded in `before` already
    gate.let_go()
    until(
        lambda: legend(bridge) == LENGTHS[after], what="the legend in the new language"
    )
    until(lambda: bridge.runs == NAMES[after], what="the names in the new language")


@pytest.mark.parametrize("language", ["en", "it"])
def test_a_choice_that_differs_reads_as_its_declared_label(
    bridges: Set, compare: tuple[Compare, Rig], language: str
) -> None:
    bridge, project = compare
    set_language(bridges, language)
    bridge.open(two(project, *REGIME))
    until(lambda: legend(bridge), what="the comparison")
    assert legend(bridge) == CHOICES[language]
