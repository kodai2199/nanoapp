"""An analysis result's name in the app: the core records its parts (`name_parts`) beside the
English `name`; the Runs, Finder and Compare bridges word them in the app's language (the declared
name in that language, the count as a plural), again when the language changes. A record without
parts shows its stored name."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from nanoapp_core import compare as core_compare
from nanoapp_core.record import RUN_FILE
from nanoapp_core.store import Store, read_json
from nanoapp_core.table import StoredRun

from nanoapp.bridges import compare as compare_bridge
from nanoapp.bridges._text import analysis_name
from tests.bridges_support import Set, act, until
from tests.runs_support import Rig
from tests.bridges_support import make_user

pytest_plugins = ("tests.bridges_support", "tests.runs_support")

I18N = Path(__file__).resolve().parent.parent.parent / "src" / "nanoapp" / "i18n"
DECLARED = {"en": "Threshold voltage", "it": "Tensione di soglia"}
MANY = {"analysis": "fet:vth", "name": DECLARED, "runs": 2}
ONE = {"analysis": "fet:vth", "name": DECLARED, "runs": 1, "label": "S1"}


@pytest.fixture
def bridges(make_set: Callable[..., Set]) -> Set:
    """The bridges with the app's real translations, so a language switch words the plural."""
    return make_set(i18n=I18N)


def analysis(rig: Rig, folder: str, parts: dict | None, stored: str) -> Path:
    """A run the core wrote, made an analysis result with `parts` (none: an older record)."""
    path = rig.real(folder, name=stored)
    record = read_json(path / RUN_FILE)
    record["made_by"] = {**record["made_by"], "kind": "analysis", "name": DECLARED}
    if parts is not None:
        record["name_parts"] = parts
    Store(path / RUN_FILE, None).write(record)
    return path


def set_language(bridges: Set, code: str) -> None:
    act(bridges.language, "setLanguage", code=code)
    until(lambda: bridges.language.snapshot["language"] == code, what="the language")


def names(rig: Rig) -> dict[str, str]:
    return {Path(str(row["folder"])).name: row["name"] for row in rig.runs.rows}


def test_the_name_is_worded_in_each_language_with_its_plural(bridges: Set) -> None:
    set_language(bridges, "en")
    assert analysis_name("s", MANY, "en") == "Threshold voltage · 2 runs"
    assert analysis_name("s", {**MANY, "runs": 1, "label": "S1"}, "en") == (
        "Threshold voltage · S1"
    )
    assert analysis_name("s", {**MANY, "name": "Plain"}, "it") == "Plain · 2 runs"
    set_language(bridges, "it")
    assert analysis_name("s", ONE, "it") == "Tensione di soglia · S1"
    assert analysis_name("s", {**MANY, "name": "Plain"}, "it") == (
        "Plain · 2\u00a0misure"
    )
    assert analysis_name("s", {**MANY, "runs": 11}, "it") == (
        "Tensione di soglia · 11\u00a0misure"
    )
    assert analysis_name("s", {**MANY, "name": {"en": "Only"}}, "it") == (
        "Only · 2\u00a0misure"
    )


def test_a_name_without_whole_parts_is_the_stored_one() -> None:
    assert analysis_name("Stored · 2 runs", {}, "it") == "Stored · 2 runs"
    assert analysis_name("Stored", {"name": DECLARED, "runs": 0}, "it") == "Stored"
    assert analysis_name("Stored", {"name": "", "runs": 2}, "it") == "Stored"


def test_the_runs_list_words_the_name_and_follows_the_language(
    bridges: Set, rig: Callable[..., Rig]
) -> None:
    project = rig()
    set_language(bridges, "en")
    bridges.language.languageChanged.connect(project.runs.relabel)
    analysis(project, "many", MANY, "Threshold voltage · 2 runs")
    analysis(project, "one", ONE, "Threshold voltage · S1")
    analysis(project, "old", None, "Threshold voltage · 3 runs")
    project.reload()
    assert names(project) == {
        "many": "Threshold voltage · 2 runs",
        "one": "Threshold voltage · S1",
        "old": "Threshold voltage · 3 runs",
    }
    set_language(bridges, "it")
    until(lambda: names(project)["one"] == "Tensione di soglia · S1", what="Italian")
    found = names(project)
    assert found["many"] == "Tensione di soglia · 2 misure"
    assert found["old"] == "Threshold voltage · 3 runs"  # older: as stored
    set_language(bridges, "en")
    until(lambda: names(project)["one"] == "Threshold voltage · S1", what="English")


def test_the_filter_finds_the_declared_name_in_either_language(
    bridges: Set, rig: Callable[..., Rig]
) -> None:
    project = rig()
    analysis(project, "many", MANY, "Threshold voltage · 2 runs")
    project.reload()
    set_language(bridges, "it")
    project.reload()
    for text in ("soglia", "tensione", "threshold", "misure"):
        project.runs.filter = text
        assert [r["name"] for r in project.runs.rows] != [], text
    project.runs.filter = "nothing-like-it"
    assert project.runs.rows == []


def test_the_opened_result_and_its_analyses_card_word_the_name(
    bridges: Set, rig: Callable[..., Rig]
) -> None:
    project = rig()
    bridges.language.languageChanged.connect(project.runs.relabel)
    folder = analysis(project, "many", MANY, "Threshold voltage · 2 runs")
    project.reload()
    set_language(bridges, "it")
    assert project.open(folder) == []
    assert project.runs.opened["name"] == "Tensione di soglia · 2 misure"
    assert "nameParts" not in project.runs.opened
    set_language(bridges, "en")
    until(
        lambda: project.runs.opened["name"] == "Threshold voltage · 2 runs",
        what="the header in English",
    )


def test_an_analysis_result_lists_under_the_run_it_read_in_the_language(
    bridges: Set, rig: Callable[..., Rig]
) -> None:
    project = rig()
    source = project.real("source")
    record = read_json(source / RUN_FILE)
    result = analysis(project, "result", ONE, "Threshold voltage · S1")
    stored = read_json(result / RUN_FILE)
    stored["source"] = {
        "inputs": [
            {"run": record["run"], "name": "S1", "folder": "source", "columns": {}}
        ]
    }
    Store(result / RUN_FILE, None).write(stored)
    project.reload()
    set_language(bridges, "it")
    assert project.open(source) == []
    shown = project.runs.opened["analyses"]
    assert [item["name"] for item in shown] == ["Tensione di soglia · S1"]


def test_saving_an_unchanged_worded_name_keeps_the_parts_and_a_typed_one_drops_them(
    bridges: Set, rig: Callable[..., Rig]
) -> None:
    project = rig()
    keep = analysis(project, "keep", MANY, "Threshold voltage · 2 runs")
    typed = analysis(project, "typed", MANY, "Threshold voltage · 2 runs")
    project.reload()
    set_language(bridges, "it")
    project.reload()
    shown = "Tensione di soglia · 2 misure"
    project.runs.editDetails(str(keep), shown, "chip 4", "better notes")
    until(
        lambda: read_json(keep / RUN_FILE)["notes"] == "better notes", what="the edit"
    )
    record = read_json(keep / RUN_FILE)
    assert record["name"] == "Threshold voltage · 2 runs"  # the record's own text
    assert record["name_parts"] == MANY
    project.runs.editDetails(str(typed), "My fit", "chip 4", "")
    until(
        lambda: any(
            "name_parts" not in read_json(p / RUN_FILE) for p in typed.parent.iterdir()
        ),
        what="the new name",
    )
    typed_now = next(
        p for p in typed.parent.iterdir() if read_json(p / RUN_FILE)["name"] == "My fit"
    )
    assert "name_parts" not in read_json(typed_now / RUN_FILE)


def test_the_finder_words_the_run_and_finds_it_by_either_name(bridges: Set) -> None:
    folders = bridges.context.data_folder
    user = make_user(bridges, "u")
    assert bridges.shell.chooseUser(user)
    project = folders.project_folder(folders.user(bridges.shell.user), "g")
    path = project / "r"
    path.mkdir()
    record = {
        "format": 4,
        "source": {"bench": {}},
        "run": "r1",
        "name": "Threshold voltage · 2 runs",
        "name_parts": MANY,
        "made_by": {"kind": "analysis", "name": DECLARED},
        "started": "2026-05-01T10:00:00+02:00",
        "state": "done",
    }
    Store(path / RUN_FILE, None).write(record)
    set_language(bridges, "it")
    bridges.finder.refresh()
    found = [r for r in bridges.finder.find("soglia") if r["kind"] == "run"]
    assert found and found[0]["title"].startswith("Tensione di soglia · 2 misure")
    assert [r for r in bridges.finder.find("threshold") if r["kind"] == "run"]


def test_the_compare_names_follow_the_language(bridges: Set, rig: Callable[..., Rig]):
    project = rig()
    a = analysis(project, "a", MANY, "Threshold voltage · 2 runs")
    b = analysis(project, "b", ONE, "Threshold voltage · S1")
    runs = [StoredRun(p, read_json(p / RUN_FILE), False) for p in (a, b)]
    set_language(bridges, "it")
    worded = compare_bridge._names(runs, bridges.context)
    assert worded == ["Tensione di soglia · 2 misure", "Tensione di soglia · S1"]
    assert core_compare.legend(runs, (), None, worded)[0] == worded[0]
    assert core_compare.legend(runs, (), None)[0] == "Threshold voltage · 2 runs"
    set_language(bridges, "en")
    assert compare_bridge._names(runs, bridges.context)[1] == "Threshold voltage · S1"


def test_the_italian_catalogue_has_the_plural_the_name_borrows() -> None:
    text = (I18N / "app_it.ts").read_text(encoding="utf-8")
    context = text.split("<name>AnalyseForm</name>")[1].split("</context>")[0]
    assert "<source>%1 · %n run(s)</source>" in context
    assert "misure</numerusform>" in context
