"""A list read that was launched in one language lands after the app switched to another: the rows
it built are worded for the language it was launched in (and its plural comes from whatever
translator is installed when the worker gets there), so they are not shown; the rows are worded
again, on the window thread, in the language the app speaks now. The read is held at its start,
before it words a row, so the switch always falls in the middle of it."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from tests.bridges_support import Set, until
from tests.runs_support import Held, Rig
from tests.bridges.test_analysis_names_app import (
    I18N,
    MANY,
    analysis,
    names,
    set_language,
)

pytest_plugins = ("tests.bridges_support", "tests.runs_support")

WORDED = {
    "en": "Threshold voltage · 2 runs",
    "it": "Tensione di soglia · 2 misure",
}
EXPERIMENT = {"en": "Threshold voltage", "it": "Tensione di soglia"}


@pytest.fixture
def bridges(make_set: Callable[..., Set]) -> Set:
    return make_set(i18n=I18N)


@pytest.mark.parametrize(("before", "after"), [("en", "it"), ("it", "en")])
def test_a_list_read_across_a_switch_of_language_shows_the_new_language_whole(
    bridges: Set,
    rig: Callable[..., Rig],
    held: Callable[[str], Held],
    before: str,
    after: str,
) -> None:
    project = rig()
    set_language(bridges, before)
    bridges.language.languageChanged.connect(project.runs.relabel)
    analysis(project, "many", MANY, WORDED["en"])
    gate = held("_read_list")
    project.runs.reload()
    until(gate.started.is_set, what="the read")
    set_language(
        bridges, after
    )  # the translator swaps while the read waits to word a row
    gate.let_go()
    project.settle()
    assert names(project)["many"] == WORDED[after]
    (row,) = project.runs.rows
    assert row["experiment"] == EXPERIMENT[after]
