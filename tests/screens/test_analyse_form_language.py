"""The analyse form of the real `fet-analyses` plugin reads in the app's language, also when the language
is switched while it is open (what was typed stays). The form is the one the Use button of an analysis
result opens, found by the real plugin path (no test plugin)."""

from __future__ import annotations

from typing import Any

import pytest

from tests.item_walk import Handle, items_named
from tests.runs_screen_support import Make, RunsScreen
from tests.screens.test_runs_analysis_parameters import LABELS, card, read_two

pytest_plugins = (
    "tests.bridges_support",
    "tests.bench_screen_support",
    "tests.runs_screen_support",
    "tests.runs_support",
)


def open_use_form(screen: RunsScreen) -> Any:
    screen.shown.click(screen.one("useButton"))
    form = screen.find("analyseForm")
    screen.wait(lambda: form.property("opened"), "the form")
    return form


def named(screen: RunsScreen, form: Any, name: str) -> list[Any]:
    """The visible items called `name` that sit inside the form (the result page behind it has its own
    Parameters card)."""
    content = form.property("contentItem")

    def inside(item: Any) -> bool:
        while item is not None:
            if item == content:
                return True
            item = item.parentItem()
        return False

    return items_named(screen.root(), name, where=inside)


def words(screen: RunsScreen, form: Any) -> dict[str, Any]:
    return {
        "title": form.property("title"),
        "labels": [
            str(i.property("text")) for i in named(screen, form, "parameterLabel")
        ],
        "headings": [
            str(i.property("text")) for i in named(screen, form, "groupHeading")
        ],
    }


@pytest.mark.parametrize("code", ["en", "it"])
def test_the_real_analysis_form_reads_in_the_apps_language(
    runs_screen: Make, code: str
) -> None:
    screen = card(runs_screen(read_two))
    assert screen.shown.bridges.language.setLanguage(code)
    form = open_use_form(screen)
    shown = words(screen, form)
    title, heading = {
        "en": ("Threshold voltage", "Device"),
        "it": ("Tensione di soglia", "Dispositivo"),
    }[code]
    assert shown["title"] == title
    assert set(shown["headings"]) == {heading}
    assert set(LABELS[code]) <= set(shown["labels"])


def test_the_open_analysis_form_follows_a_language_switch_and_keeps_what_was_typed(
    runs_screen: Make,
) -> None:
    screen = card(runs_screen(read_two))
    assert screen.shown.bridges.language.setLanguage("en")
    form = open_use_form(screen)
    assert words(screen, form)["title"] == "Threshold voltage"
    # settings first (two), then the first sample's fields: the third is S1's channel length
    length = Handle.below(
        form, "S1's channel length", lambda _: named(screen, form, "runParameter")[2]
    )
    screen.type_into(length, "2e-5")
    typed = form.property("values").toVariant()["channel_length"]
    assert typed["S1"] == "2e-5"
    assert screen.shown.bridges.language.setLanguage("it")
    screen.wait(lambda: form.property("title") == "Tensione di soglia", "the title")
    screen.shown.settle()
    shown = words(screen, form)
    assert set(shown["headings"]) == {"Dispositivo"}
    assert set(LABELS["it"]) <= set(shown["labels"])
    assert not set(LABELS["en"][2:]) & set(shown["labels"])
    assert form.property("values").toVariant()["channel_length"] == typed
