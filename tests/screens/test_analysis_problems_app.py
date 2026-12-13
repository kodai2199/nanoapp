"""Why an analysis cannot run, in the app's language: the bridge says the problem with its words in
both languages, the QML shows the one of the language of the day, re-worded on a language switch while
the form is open; what the plugin's analysis said is quoted apart as the plugin's own words."""

from __future__ import annotations

from typing import Any

import pytest

from nanoapp.bridges.base import said
from nanoapp_core.problems import Problem
from tests.harness.runs import Make
from tests.screens.test_analyse_form_language import open_use_form
from tests.screens.test_runs_analysis_parameters import card, read_two

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.runs",
    "tests.runs_support",
)


def told(code: str, **facts: object) -> dict[str, Any]:
    """The problem as the bridge says it; a role's `name` is shown in both languages."""
    shown = {"name": facts.pop("name")} if isinstance(facts.get("name"), dict) else {}
    return said(Problem(code, facts), **shown)


# code -> (facts, english, italian)
CODED = {
    "still-recording": (
        {"run": "Live"},
        "“Live” is still being recorded; it can be used once it has ended.",
        "“Live” è ancora in registrazione: si può usare quando è finita.",
    ),
    "few-runs": (
        {"count": 2},
        "This analysis needs at least 2 runs.",
        "Questa analisi richiede almeno 2 misure.",
    ),
    "column": (
        {"column": "vg", "unit": "V"},
        "No run has a column “vg” in V.",
        "Nessuna misura ha una colonna “vg” in V.",
    ),
    "no-run-column": (
        {"run": "R1", "column": "nope"},
        "“R1” has no column “nope”.",
        "“R1” non ha la colonna “nope”.",
    ),
    "unit-differs": (
        {"run": "R1", "column": "elapsed", "unit": "s", "wanted": "A"},
        "In “R1” the column “elapsed” is in s, but the analysis needs A.",
        "In “R1” la colonna “elapsed” è in s, ma l’analisi richiede A.",
    ),
    "no-plugin": (
        {"plugin": "ghost", "found": ["a"]},
        "There is no plugin named “ghost”. Plugins found: a.",
        "Non esiste nessun plugin chiamato “ghost”. Plugin trovati: a.",
    ),
    "unreadable": (
        {"reason": "bad magic"},
        "The record cannot be read: bad magic",
        "Il registro non si può leggere: bad magic",
    ),
}


def say(form: Any, problem: object) -> str:
    form.setProperty("said", problem)
    return str(form.property("error"))


@pytest.mark.parametrize("code", sorted(CODED))
def test_every_analysis_code_is_worded_in_both_languages(
    runs_screen: Make, code: str
) -> None:
    screen = card(runs_screen(read_two))
    assert screen.shown.bridges.language.setLanguage("en")
    form = open_use_form(screen)
    facts, english, italian = CODED[code]
    assert say(form, told(code, **facts)) == english
    assert screen.shown.bridges.language.setLanguage("it")
    screen.wait(lambda: form.property("error") == italian, "the Italian words")


def test_what_the_plugin_said_is_quoted_apart_in_the_language_of_the_day(
    runs_screen: Make,
) -> None:
    screen = card(runs_screen(read_two))
    assert screen.shown.bridges.language.setLanguage("en")
    form = open_use_form(screen)
    failure = said(Problem("error", {"detail": "ValueError: the fit did not converge"}))
    assert say(form, {"kind": "failure", "error": failure}) == (
        "The analysis failed. The plugin says: “ValueError: the fit did not converge”"
    )
    assert screen.shown.bridges.language.setLanguage("it")
    screen.wait(
        lambda: (
            form.property("error")
            == "L’analisi è fallita. Il plugin riporta: “ValueError: the fit did not converge”"
        ),
        "the Italian words",
    )


def test_an_error_below_the_fold_of_the_form_is_scrolled_into_view(
    runs_screen: Make,
) -> None:
    screen = card(runs_screen(read_two))
    screen.shown.window.resize(960, 600)
    screen.wait(lambda: screen.shown.window.width() == 960, "the size")
    form = open_use_form(screen)

    def place() -> tuple[float, float, float]:
        """Bottom of the error line, the scroll and the height of the body (items found anew)."""
        body = screen.handle("analyseForm.body")
        label = screen.handle("analyseForm.errorLine")
        top = label.mapToItem(body.property("contentItem"), 0, 0).y()
        return top + label.height(), body.property("contentY"), body.height()

    say(form, told("unreadable", reason="bad magic"))
    # the line is laid out below the fold, then the form scrolls to it
    screen.wait(lambda: place()[0] > place()[2], "the error laid out")
    screen.wait(
        lambda: place()[0] - place()[1] <= place()[2] + 1,
        "the error in view",
    )
