"""Review of the worded plugin and environment problems: an instrument that cannot connect because its
plugin's environment cannot be built, the Add instrument sheet's searched lines, the Plugins rows' states
and the language note, in English and Italian, re-worded on a language switch."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest
from tools.fakes import bench as bench_fake
from nanoapp_core.environments import EnvironmentProblem
from nanoapp_core.plugins import environment_problem
from nanoapp_core.search import Searched

from nanoapp.bridges.base import said

from tests.harness.bench import BenchScreen, Make, open_add, ready
from tests.bridges_support import act, until
from tests.screens.test_core_texts_app import open_plugins, switch, why
from tests.screens.test_settings_pages import Pages, row
from nanoapp_sdk.problem import Problem

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.screens.test_settings_pages",
)


def failed_build(cause: str, detail: str = "", timeout: float | None = None) -> Problem:
    error = EnvironmentProblem("d-plug", cause, "English of the core.", detail, timeout)
    return environment_problem(error)


def language(screen: BenchScreen, code: str) -> None:
    act(screen.shown.bridges.language, "setLanguage", code=code)
    until(lambda: screen.shown.bridges.language.snapshot["language"] == code, what=code)
    screen.shown.settle()


# the core carries the cause and uv's words apart


def test_an_environment_problem_carries_its_cause_and_uvs_words() -> None:
    problem = failed_build("lock-outdated")
    assert (problem.code, dict(problem.facts)) == (
        "environment",
        {"plugin": "d-plug", "cause": "lock-outdated", "detail": ""},
    )
    slow = failed_build("build-failed", "downloading", timeout=30)
    assert dict(slow.facts)["cause"] == "build-timeout"
    assert dict(slow.facts)["detail"] == "downloading"


def test_the_tools_lines_are_said_stripped_and_joined_in_one_line() -> None:
    error = EnvironmentProblem(
        "p", "build-failed", "English.", "  × No solution:\n  ╰─▶ Because x\n\n"
    )
    assert said(environment_problem(error))["words"]["en"].endswith(
        "uv says: “× No solution: / ╰─▶ Because x”"
    )


# F2: the bench says why an instrument cannot connect, in the app's language

CAUSES = {
    "lock-outdated": (
        "",
        "Not reachable: The plugin’s lock file is out of date. Ask its author for a new one, or run “uv lock” in its folder, then prepare it again.",
        "Non raggiungibile: Il file di blocco del plugin non è aggiornato. Chiederne uno nuovo al suo autore, oppure eseguire “uv lock” nella sua cartella, poi prepararlo di nuovo.",
    ),
    "lock-missing": (
        "",
        "Not reachable: The plugin has no lock file. Ask its author for one, or run “uv lock” in its folder, then prepare it again.",
        "Non raggiungibile: Il plugin non ha un file di blocco. Chiederlo al suo autore, oppure eseguire “uv lock” nella sua cartella, poi prepararlo di nuovo.",
    ),
    "uv-missing": (
        "",
        "Not reachable: uv is not installed, and NanoApp needs it to prepare a plugin.",
        "Non raggiungibile: uv non è installato, e NanoApp ne ha bisogno per preparare un plugin.",
    ),
    "build-failed": (
        "Using CPython 3.14\nCreating virtual environment\nerror: no luck\nsecond line",
        "Not reachable: The plugin’s environment could not be built. uv says: “error: no luck / second line”",
        "Non raggiungibile: Non si è potuto costruire l’ambiente del plugin. uv riporta: “error: no luck / second line”",
    ),
    "build-timeout": (
        "downloading",
        "Not reachable: Building the plugin’s environment took too long and was stopped. uv says: “downloading”",
        "Non raggiungibile: La costruzione dell’ambiente del plugin è durata troppo ed è stata interrotta. uv riporta: “downloading”",
    ),
}


@pytest.mark.parametrize("cause", list(CAUSES))
def test_an_instrument_whose_environment_cannot_be_built_says_so_in_both_languages(
    bench_screen: Make, cause: str
) -> None:
    detail, english, italian = CAUSES[cause]
    timeout = 30 if cause == "build-timeout" else None
    why_not = failed_build(
        "build-failed" if cause == "build-timeout" else cause, detail, timeout
    )
    instrument = bench_fake.instrument(
        state="not reachable", reason=why_not, in_use=False
    )
    screen = ready(
        bench_screen, replace(bench_fake.add_view(), instruments=(instrument,))
    )
    assert screen.instrument("smu1").property("statusFull") == english
    language(screen, "it")
    assert screen.instrument("smu1").property("statusFull") == italian
    language(screen, "en")
    assert screen.instrument("smu1").property("statusFull") == english


def test_a_reason_without_a_code_shows_as_the_core_wrote_it(
    bench_screen: Make,
) -> None:
    instrument = bench_fake.instrument(
        state="not reachable",
        reason=Problem("error", {"detail": "nothing answers at SIM::7"}),
        in_use=False,
    )
    screen = ready(
        bench_screen, replace(bench_fake.add_view(), instruments=(instrument,))
    )
    language(screen, "it")
    assert (
        screen.instrument("smu1").property("statusText")
        == "Non raggiungibile: nothing answers at SIM::7"
    )


# F3: the Add instrument sheet's searched lines


def searched_lines(screen: BenchScreen) -> list[str]:
    return [str(x.property("text")) for x in screen.items("searchedLine")]


def sheet_view(*searched: Searched, drivers: tuple[Any, ...] = ()) -> Any:
    base = bench_fake.add_view()
    return replace(
        base,
        search=replace(base.search, searched=searched),
        drivers=base.drivers + drivers,
    )


def test_a_driver_that_could_not_be_prepared_is_worded_on_the_sheet(
    bench_screen: Make,
) -> None:
    view = sheet_view(
        Searched(
            "d-lockbad", "d-lockbad", "preparing-failed", failed_build("lock-outdated")
        ),
        Searched(
            "d-fail",
            "d-fail",
            "preparing-failed",
            failed_build("build-failed", "error: boom"),
        ),
    )
    screen = ready(bench_screen, view)
    open_add(screen)
    assert searched_lines(screen) == [
        "d-fail: The plugin’s environment could not be built. uv says: “error: boom”",
        "d-lockbad: The plugin’s lock file is out of date. Ask its author for a new one, or run “uv lock” in its folder, then prepare it again.",
    ]
    language(screen, "it")
    assert searched_lines(screen) == [
        "d-fail: Non si è potuto costruire l’ambiente del plugin. uv riporta: “error: boom”",
        "d-lockbad: Il file di blocco del plugin non è aggiornato. Chiederne uno nuovo al suo autore, oppure eseguire “uv lock” nella sua cartella, poi prepararlo di nuovo.",
    ]


def test_a_problem_the_model_list_already_says_is_not_said_again(
    bench_screen: Make,
) -> None:
    manifest = Problem("manifest", {"detail": "entries must be a list"})
    wrong = Problem(
        "wrong-system", {"plugin": "ghost", "system": "linux", "systems": ["windows"]}
    )
    view = sheet_view(
        Searched("broken", "broken", "failed", manifest),
        Searched("ghost", "ghost", "unsupported-system", wrong),
        drivers=(
            bench_fake.driver(
                driver="broken",
                name="broken",
                problem=manifest,
                can_search=False,
                simulated=False,
            ),
            bench_fake.driver(
                driver="ghost",
                name="ghost",
                problem=wrong,
                can_search=False,
                simulated=False,
            ),
        ),
    )
    screen = ready(bench_screen, view)
    open_add(screen)
    assert searched_lines(screen) == ["broken: not searched", "ghost: not searched"]
    language(screen, "it")
    assert searched_lines(screen) == ["broken: non cercato", "ghost: non cercato"]


def test_a_search_that_ran_out_of_time_or_could_not_start_is_worded_on_the_sheet(
    bench_screen: Make,
) -> None:
    view = sheet_view(
        Searched(
            "d-slow",
            "d-slow",
            "failed",
            Problem("search-timeout", {"seconds": 8}),
        ),
        Searched(
            "d-stuck",
            "d-stuck",
            "failed",
            Problem("start-timeout", {"seconds": 20}),
        ),
        Searched(
            "d-dead",
            "d-dead",
            "failed",
            Problem(
                "exited-early",
                {"exit_code": 1, "tail": ["ImportError: no module named visa"]},
            ),
        ),
    )
    screen = ready(bench_screen, view)
    open_add(screen)
    assert searched_lines(screen) == [
        "d-dead: The plugin’s process ended before it was ready (exit code 1). The process says: “ImportError: no module named visa”",
        "d-slow: Nothing answered within 8 s.",
        "d-stuck: The plugin’s process did not start within 20 s.",
    ]
    language(screen, "it")
    assert searched_lines(screen) == [
        "d-dead: Il processo del plugin è terminato prima di essere pronto (codice di uscita 1). Il processo riporta: “ImportError: no module named visa”",
        "d-slow: Nessuna risposta entro 8 s.",
        "d-stuck: Il processo del plugin non è partito entro 20 s.",
    ]


# F5 and F6: the Plugins row's state says the cause, its why the detail


def set_problem(app: Any, problem: dict[str, Any]) -> None:
    plugins = app.bridges.plugins
    items: list[Any] = [dict(i) for i in plugins.items]
    for item in items:
        if item["name"] == "broken":
            item["problem"] = problem
    plugins.items = items


def state_of(app: Any, title: str) -> str:
    return str(row(app, title).property("stateText"))


def test_a_broken_manifest_says_its_state_once(pages: Pages) -> None:
    app = open_plugins(pages)
    assert state_of(app, "Broken") == "Its manifest cannot be read"
    text = why(app, "Broken")
    assert text.startswith("The manifest reader says: “")
    assert "cannot be read" not in text
    switch(app, "it")
    text = why(app, "Broken")
    assert text.startswith("Il lettore del manifesto riporta: “")
    assert "non si può leggere" not in text


STATES = {
    "duplicate": (
        {"name": "ghost", "other": "/a/ghost"},
        "Ignored: same name as another",
        "Ignorato: stesso nome di un altro",
    ),
    "not-generated": (
        {"ref": "m:f", "file": "/a/pyproject.toml", "folder": "/a"},
        "Not generated",
        "Non generato",
    ),
    "from-the-future": ({}, "Cannot be used", "Non utilizzabile"),
}


@pytest.mark.parametrize("code", list(STATES))
def test_each_cause_has_its_own_state(pages: Pages, code: str) -> None:
    facts, english, italian = STATES[code]
    app = open_plugins(pages)
    if code == "from-the-future":  # a code this version has no words for
        said_it = {"code": code, "facts": {}, "words": {"en": "English."}, "short": {}}
    else:
        said_it = said(Problem(code, facts))
    set_problem(app, said_it)
    switch(app, "en")
    assert state_of(app, "Broken") == english
    assert why(app, "Broken") != ""
    switch(app, "it")
    assert state_of(app, "Broken") == italian


# F7: the language note


def set_note(app: Any, languages: list[str]) -> None:
    plugins = app.bridges.plugins
    items: list[Any] = [dict(i) for i in plugins.items]
    for item in items:
        if item["name"] == "fresh":
            item["notes"] = [
                said(Problem("language", {"languages": languages, "app": ["en", "it"]}))
            ]
    plugins.items = items


def test_the_language_note_follows_the_count_and_the_quote_style(
    pages: Pages,
) -> None:
    app = open_plugins(pages)
    set_note(app, ["fr"])
    assert str(row(app, "Fresh").property("note")) == (
        "Some texts are in “fr”, a language the app does not have (it has “en”, “it”). Those texts are never shown."
    )
    switch(app, "it")
    assert str(row(app, "Fresh").property("note")) == (
        "Alcuni testi sono in “fr”, una lingua che l’app non ha (ha “en”, “it”). Quei testi non vengono mai mostrati."
    )
    set_note(app, ["fr", "de"])
    assert str(row(app, "Fresh").property("note")) == (
        "Alcuni testi sono in “fr”, “de”, lingue che l’app non ha (ha “en”, “it”). Quei testi non vengono mai mostrati."
    )
    switch(app, "en")
    assert str(row(app, "Fresh").property("note")) == (
        "Some texts are in “fr”, “de”, languages the app does not have (it has “en”, “it”). Those texts are never shown."
    )
