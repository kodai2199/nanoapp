"""Plugin and environment problems in the app's language: the bridge says a problem (code, facts and the
words in both languages), the page shows the words of the language of the day (re-worded on a switch);
what uv said is quoted apart, marked as theirs."""

from __future__ import annotations

from typing import Any

from nanoapp_core import doctor as core_doctor
from nanoapp_core.problems import Problem

from nanoapp.bridges.base import said
from tests.bridges_support import until
from tests.conftest import ShownApp
from tests.screens.test_settings_pages import Pages, lines, rows, section

pytest_plugins = ("tests.bridges_support", "tests.screens.test_settings_pages")


def switch(app: ShownApp, language: str) -> None:
    app.bridges.language.setLanguage(language)
    until(lambda: app.bridges.language.language == language)
    app.settle()


def why(app: ShownApp, title: str) -> str:
    return str(rows(app)[title]["why"])


def open_plugins(pages: Pages) -> ShownApp:
    """A broken plugin, one that cannot be built (uv's own words) and one to prepare."""
    broken = pages.folder_plugin("broken")
    (broken / "pyproject.toml").write_text(
        "[tool.nanoapp]\nentries = 3\n", encoding="utf-8"
    )
    pages.folder_plugin("failing")
    pages.folder_plugin("fresh")
    app = pages.open()
    plugins = app.bridges.plugins
    path = next(i["path"] for i in plugins.items if i["name"] == "failing")
    plugins._failed[path] = Problem(
        "environment",
        {
            "plugin": "failing",
            "cause": "build-failed",
            "detail": "error: No solution found",
        },
    )
    plugins.refresh()
    section(app, "plugins")
    app.wait_until(lambda: len(rows(app)) == 3, "the rows")
    return app


def test_a_broken_manifest_reads_in_english_and_italian(pages: Pages) -> None:
    app = open_plugins(pages)
    text = why(app, "Broken")
    assert text.startswith("The manifest reader says: “")
    assert "entries" in text  # the SDK's own sentence, quoted
    switch(app, "it")
    text = why(app, "Broken")
    assert text.startswith("Il lettore del manifesto riporta: “")
    assert "The manifest reader" not in text
    switch(app, "en")  # and back
    assert why(app, "Broken").startswith("The manifest reader says: “")


def test_a_failed_build_quotes_what_uv_said_apart(pages: Pages) -> None:
    app = open_plugins(pages)
    assert why(app, "Failing") == (
        "The plugin’s environment could not be built. uv says: “error: No solution found”"
    )
    switch(app, "it")
    assert why(app, "Failing") == (
        "Non si è potuto costruire l’ambiente del plugin. uv riporta: “error: No solution found”"
    )


def test_a_lock_that_is_out_of_date_is_worded_without_the_cores_english(
    pages: Pages,
) -> None:
    app = open_plugins(pages)
    plugins = app.bridges.plugins
    path = next(i["path"] for i in plugins.items if i["name"] == "failing")
    plugins._failed[path] = Problem(
        "environment", {"plugin": "failing", "cause": "lock-outdated", "detail": ""}
    )
    plugins.refresh()
    switch(app, "it")
    text = why(app, "Failing")
    assert text.startswith("Il file di blocco del plugin non è aggiornato.")
    assert "uv.lock" not in text and "does not match" not in text


CODED = {
    "wrong-system": (
        {"plugin": "ghost", "system": "windows", "systems": ["linux"]},
        "ghost is not made for Windows; it is made for Linux.",
        "ghost non è fatto per Windows, ma per Linux.",
    ),
    "duplicate": (
        {"name": "ghost", "other": "/a/ghost"},
        "ghost is already provided by /a/ghost; this folder is ignored.",
        "ghost è già fornito da /a/ghost: questa cartella viene ignorata.",
    ),
    "not-generated": (
        {"ref": "m:f", "file": "/a/pyproject.toml", "folder": "/a"},
        "m:f is not in the generated part of its manifest. Run “python -m nanoapp_sdk sync” in /a.",
        "m:f non è nella parte generata del manifesto. Eseguire “python -m nanoapp_sdk sync” in /a.",
    ),
    "plugin-unusable": (
        {"plugin": "ghost"},
        "The plugin “ghost” cannot be used; Settings, Plugins says why.",
        "Il plugin “ghost” non si può usare: Impostazioni, Plugin ne spiega il motivo.",
    ),
    "no-plugin": (
        {"plugin": "ghost", "found": ["a", "b"]},
        "There is no plugin named “ghost”. Plugins found: a, b.",
        "Non esiste nessun plugin chiamato “ghost”. Plugin trovati: a, b.",
    ),
    "no-entry": (
        {"plugin": "ghost", "kind": "driver", "entry": "", "have": ["m:a"]},
        "The plugin “ghost” has no driver entry. Its entries: m:a.",
        "Il plugin “ghost” non ha voci di tipo driver. Voci presenti: m:a.",
    ),
    "many-entries": (
        {"plugin": "ghost", "kind": "experiment", "refs": ["m:a", "m:b"]},
        "The plugin “ghost” has several experiment entries; name one as “ghost:module:object”. They are: m:a, m:b.",
        "Il plugin “ghost” ha più voci di tipo esperimento: indicarne una come “ghost:modulo:oggetto”. Sono: m:a, m:b.",
    ),
}


def test_every_problem_code_is_worded_in_both_languages(pages: Pages) -> None:
    app = open_plugins(pages)
    plugins = app.bridges.plugins
    for code, (facts, english, italian) in CODED.items():
        items: list[Any] = [dict(i) for i in plugins.items]
        for item in items:
            if item["name"] == "broken":
                item["why"] = item["problem"] = said(Problem(code, facts))
        plugins.items = items
        switch(app, "en")
        assert why(app, "Broken") == english, code
        switch(app, "it")
        assert why(app, "Broken") == italian, code


def test_the_diagnostics_words_a_failed_build_and_a_wrong_system(
    pages: Pages,
) -> None:
    app = open_plugins(pages)
    plugins = app.bridges.plugins
    failures = (
        ("failing", "lock-outdated", ""),
        ("fresh", "build-failed", "error: boom"),
    )
    items = [dict(item) for item in plugins.items]
    others = [item for item in items if item["name"] != "broken"]
    for item, (name, cause, detail) in zip(others, failures, strict=False):
        item.update(
            name=name,
            label=name.capitalize(),
            hidden=False,
            problem={},
            env="failed",
        )
        item["envProblem"] = said(
            Problem("environment", {"cause": cause, "detail": detail})
        )
    plugins.items = items
    app.bridges.health.checker = lambda **kw: [
        core_doctor.Check("env:failing", "missing", "env-lock-outdated", ("",)),
        core_doctor.Check("env:fresh", "missing", "env-failed", ("error: boom",)),
        core_doctor.Check(
            "system:broken", "warning", "system-not-declared", ("linux", "windows")
        ),
    ]
    section(app, "health")
    app.wait_until(lambda: lines(app), "the checks")
    texts = {title: text for title, _, text in lines(app)}
    assert texts["Failing"].startswith("The plugin’s lock file is out of date.")
    assert (
        texts["Fresh"]
        == "The plugin’s environment could not be built. uv says: “error: boom”"
    )
    switch(app, "it")
    texts = {title: text for title, _, text in lines(app)}
    assert texts["Failing"].startswith("Il file di blocco del plugin non è aggiornato.")
    assert texts["Fresh"] == (
        "Non si è potuto costruire l’ambiente del plugin. uv riporta: “error: boom”"
    )
    assert "Windows" in texts["Broken"]
