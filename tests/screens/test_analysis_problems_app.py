"""Why an analysis cannot run, in the app's language: the core gives a code and facts, the QML words
them (en and it), re-worded on a language switch while the form is open; a code nobody worded shows
the core's sentence; what the plugin's analysis said is quoted apart as the plugin's own words."""

from __future__ import annotations

import json
from typing import Any

import pytest

from nanoapp.bridges.analyses import NOT_FIT
from tests.item_walk import items_named
from tests.runs_screen_support import Make
from tests.screens.test_analyse_form_language import open_use_form
from tests.screens.test_runs_analysis_parameters import card, read_two

pytest_plugins = (
    "tests.bridges_support",
    "tests.bench_screen_support",
    "tests.runs_screen_support",
    "tests.runs_support",
)


def told(code: str, **facts: object) -> dict[str, Any]:
    return {
        "kind": "refusal",
        "action": "start",
        "code": "not-fit" if code in NOT_FIT else code,
        "detail": json.dumps({"code": code, **facts} if code in NOT_FIT else facts),
    }


# code -> (facts, english, italian)
CODED = {
    "still-recording": (
        {"run": "Live"},
        "“Live” is still being recorded; analyse it once it has finished.",
        "“Live” è ancora in registrazione: analizzarla a registrazione conclusa.",
    ),
    "few-runs": (
        {"name": {"en": "Mean", "it": "Media"}, "count": 2},
        "“Mean” needs at least 2 runs.",
        "“Media” richiede almeno 2 misure.",
    ),
    "column": (
        {"name": "Mean", "column": "vg", "unit": "V"},
        "“Mean” needs a column in V for “vg” in every run.",
        "“Mean” richiede una colonna in V per “vg” in ogni misura.",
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
        "A run could not be read. The reader says: “bad magic”",
        "Non si è potuta leggere una misura. Il lettore riporta: “bad magic”",
    ),
}


def say(form: Any, said: object) -> str:
    form.setProperty("said", said)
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


def test_a_code_nobody_worded_shows_the_cores_sentence(runs_screen: Make) -> None:
    screen = card(runs_screen(read_two))
    form = open_use_form(screen)
    said = {"kind": "refusal", "action": "start", "code": "from-the-future",
            "detail": "The core says it in English."}  # fmt: skip
    assert say(form, said) == "The core says it in English."


def test_what_the_plugin_said_is_quoted_apart_in_the_language_of_the_day(
    runs_screen: Make,
) -> None:
    screen = card(runs_screen(read_two))
    assert screen.shown.bridges.language.setLanguage("en")
    form = open_use_form(screen)
    said = {"kind": "failure", "error": "ValueError: the fit did not converge"}
    assert say(form, said) == (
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
        body = next(iter(items_named(screen.root(), "dialogBody")))
        label = screen.find("analyseFormError")
        top = label.mapToItem(body.property("contentItem"), 0, 0).y()
        return top + label.height(), body.property("contentY"), body.height()

    say(form, told("unreadable", reason="bad magic"))
    # the line is laid out below the fold, then the form scrolls to it
    screen.wait(lambda: place()[0] > place()[2], "the error laid out")
    screen.wait(
        lambda: place()[0] - place()[1] <= place()[2] + 1,
        "the error in view",
    )
