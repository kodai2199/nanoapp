"""The analyse form of the real `fet-analyses` plugin reads in the app's language, also when the language
is switched while it is open (what was typed stays). The form is the one the Use button of an analysis
result opens, found by the real plugin path (no test plugin)."""

from __future__ import annotations

from typing import Any


from tests.harness.runs import Make, RunsScreen
from tests.screens.test_runs_analysis_parameters import (
    LABELS,
    card,
    form_cards,
    form_cells,
    headings,
    read_two,
)
from tests.bridges_support import act

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.runs",
    "tests.runs_support",
)


def open_use_form(screen: RunsScreen) -> Any:
    screen.shown.click(screen.visible("view.useButton"))
    form = screen.handle("analyseForm")
    screen.wait(lambda: form.property("opened"), "the form")
    return form


def words(screen: RunsScreen, form: Any) -> dict[str, Any]:
    return {
        "title": form.property("title"),
        "labels": [str(c.part("label").property("text")) for c in form_cells(screen)],
        "headings": [t for card in form_cards(screen) for t in headings(card)],
    }


def test_the_open_analysis_form_follows_a_language_switch_and_keeps_what_was_typed(
    runs_screen: Make,
) -> None:
    screen = card(runs_screen(read_two))
    assert act(screen.shown.bridges.language, "setLanguage", code="en")["ok"]
    form = open_use_form(screen)
    assert words(screen, form)["title"] == "Threshold voltage"
    # settings first (two), then the first sample's fields: the third is S1's channel length
    length = form_cells(screen)[2]
    screen.type_into(length, "2e-5")
    typed = form.property("values").toVariant()["channel_length"]
    assert typed["S1"] == "2e-5"
    assert act(screen.shown.bridges.language, "setLanguage", code="it")["ok"]
    screen.wait(lambda: form.property("title") == "Tensione di soglia", "the title")
    screen.shown.settle()
    shown = words(screen, form)
    assert set(shown["headings"]) == {"Dispositivo"}
    assert set(LABELS["it"]) <= set(shown["labels"])
    assert not set(LABELS["en"][2:]) & set(shown["labels"])
    assert form.property("values").toVariant()["channel_length"] == typed
