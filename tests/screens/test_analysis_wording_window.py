"""The review of the analysis wording, walked in the window: a refusal of the Analyse sheet or
form is told in codes from every slot, a language switch re-words the same cause, a run that
is gone has one wording, the Use notice is worded in a binding, and an analysis that failed
says it was the plugin's text (never a path, never "experiment")."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from collections.abc import Callable
from typing import Any

import pytest
from PySide6.QtCore import Qt

from nanoapp.bridges import analyses as analyses_module
from nanoapp_core.bench import Bench as CoreBench
from nanoapp_core.runner import Runner, RunSettings
from tests.analyses_core_support import support
from tests.runs_screen_support import Make, RunsScreen
from tests.runs_support import make_record_run, stamp
from tests.screens.test_runs_analysis_parameters import analysis_run
from tests.screens.test_runs_screen_scope_and_moves import SHIFT, click_row

pytest_plugins = (
    "tests.bridges_support",
    "tests.bench_screen_support",
    "tests.runs_screen_support",
    "tests.runs_support",
)


# the world and what the walk does to it ------------------------------------------------------


def world(project: Path) -> None:
    for k in range(2):
        make_record_run(
            project / f"r{k}",
            started=stamp(k * 5),
            name=f"S{k + 1}",
            sample=f"chip {k + 1}",
            entry="a:exp",
        )


def edit_record(folder: Path, change: Callable[[dict], None]) -> None:
    path = folder / "run.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")


def recording(project: Path) -> None:
    edit_record(project / "r1", lambda d: d.update(state="running", ended=None))


def other_format(project: Path) -> None:
    edit_record(project / "r1", lambda d: d.__setitem__("format", 99))


def unreadable(project: Path) -> None:
    (project / "r1" / "run.json").write_text("{ not json", encoding="utf-8")


def ask(screen: RunsScreen) -> None:
    """Both runs chosen, then Analyse (Shift A)."""
    click_row(screen, 0)
    screen.key(Qt.Key.Key_Down, SHIFT)
    screen.wait(lambda: screen.focus_name() == "runTable", "the focus on the list")
    screen.key(Qt.Key.Key_A, SHIFT)


def pick(screen: RunsScreen, name: str) -> None:
    """Choose the analysis called `name` in the sheet, with the keyboard."""
    sheet = screen.find("analyseSheet")
    screen.wait(lambda: sheet.property("opened"), "the sheet")

    def entries() -> list[dict]:
        value = sheet.property("entries")
        return value.toVariant() if hasattr(value, "toVariant") else value

    screen.wait(lambda: len(entries()) > 0, "the entries")
    for _ in range(40):
        entry = entries()[sheet.property("current")]
        if entry["kind"] == "item" and entry["item"]["name"] == name:
            break
        screen.key(Qt.Key.Key_Down)
    else:
        raise AssertionError(f"{name} not reached")
    screen.key(Qt.Key.Key_Return)


def form_of(screen: RunsScreen) -> Any:
    return screen.find("analyseForm")


def start_form(screen: RunsScreen) -> None:
    button = screen.find("analyseFormStart")
    screen.wait(lambda: bool(button.property("enabled")), "Start enabled")
    screen.shown.click(button.item())


@pytest.fixture
def real(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    plugins = tmp_path / "extra"
    support.plugin_of(
        plugins,
        "cnt",
        [
            support.analysis_block("a:pair", "Pair", {"vg": "V"}, min=2),
            support.analysis_block("a:solo", "Solo", {"vg": "V"}, max=1),
        ],
    )
    folders = [support.TEST_PLUGINS, plugins / "plugins"]
    monkeypatch.setattr(analyses_module, "_folders", lambda c: list(folders))
    monkeypatch.setattr(
        analyses_module,
        "_runner",
        lambda found: Runner(
            found,
            CoreBench({}, {}),
            settings=RunSettings(env=support.ENV, stop_grace=2.0),
        ),
    )
    return plugins


def language(screen: RunsScreen, code: str) -> None:
    assert screen.shown.bridges.language.setLanguage(code)
    screen.shown.settle()


def sheet_said(screen: RunsScreen) -> str:
    sheet = screen.find("analyseSheet")
    screen.wait(lambda: sheet.property("opened"), "the sheet")
    return str(sheet.property("error"))


# the sheet ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("tamper", "english", "italian"),
    [
        (
            recording,
            "“S2” is still being recorded; analyse it once it has finished.",
            "“S2” è ancora in registrazione: analizzarla a registrazione conclusa.",
        ),
        (
            other_format,
            "A run was written by a version of NanoApp that this one cannot read.",
            "Una misura è stata scritta da una versione di NanoApp che questa non sa leggere.",
        ),
    ],
)
def test_the_sheet_says_why_a_run_cannot_be_analysed_and_rewords_it(
    runs_screen: Make, real: Path, tamper: Any, english: str, italian: str
) -> None:
    screen = runs_screen(world)
    tamper(screen.project)
    language(screen, "en")
    ask(screen)
    assert sheet_said(screen) == english
    language(screen, "it")
    screen.wait(lambda: sheet_said(screen) == italian, "the Italian words")


def test_the_sheet_on_an_unreadable_record_says_so(
    runs_screen: Make, real: Path
) -> None:
    screen = runs_screen(world)
    unreadable(screen.project)
    language(screen, "en")
    ask(screen)
    assert sheet_said(screen).startswith("A run could not be read.")
    language(screen, "it")
    screen.wait(
        lambda: sheet_said(screen).startswith("Non si è potuta leggere una misura."),
        "the Italian words",
    )


# the form -------------------------------------------------------------------------------------


def test_a_run_deleted_after_the_form_opened_has_one_wording_in_both_languages(
    runs_screen: Make, real: Path
) -> None:
    screen = runs_screen(world)
    language(screen, "en")
    ask(screen)
    pick(screen, "Pair")
    form = form_of(screen)
    screen.wait(lambda: form.property("opened"), "the form")
    shutil.rmtree(screen.project / "r1")
    start_form(screen)
    screen.wait(lambda: form.property("error") != "", "the reason")
    assert form.property("error") == "“r1” is not there any more."
    language(screen, "it")
    screen.wait(lambda: form.property("error") == "“r1” non c’è più.", "Italian")
    language(screen, "en")
    screen.wait(
        lambda: form.property("error") == "“r1” is not there any more.", "English"
    )


def test_a_language_switch_keeps_the_cause_the_form_said(
    runs_screen: Make, real: Path
) -> None:
    screen = runs_screen(world)
    language(screen, "en")
    ask(screen)
    pick(screen, "Pair")
    form = form_of(screen)
    screen.wait(lambda: form.property("opened"), "the form")
    form.setProperty(
        "said",
        {
            "kind": "refusal",
            "action": "start",
            "code": "unit-differs",
            "detail": json.dumps(
                {"run": "S2", "column": "vg", "unit": "s", "wanted": "V"}
            ),
        },
    )
    shutil.rmtree(screen.project / "r1")  # re-fetching the form now would be refused
    language(screen, "it")
    screen.wait(
        lambda: (
            form.property("error")
            == "In “S2” la colonna “vg” è in s, ma l’analisi richiede V."
        ),
        "the same cause, in Italian",
    )


# the Use notice -------------------------------------------------------------------------------


def test_the_notice_after_use_is_reworded_when_the_language_changes(
    runs_screen: Make, real: Path
) -> None:
    def build(project: Path) -> None:
        first = make_record_run(project / "in1", started=stamp(1), name="S1")
        second = make_record_run(project / "in2", started=stamp(2), name="S2")
        analysis_run(project / "ana", (first, second), [])
        edit_record(
            project / "ana",
            lambda d: d["made_by"].update(plugin="ghost", entry="a:x"),
        )

    screen = runs_screen(build)
    language(screen, "en")
    screen.settle_list()
    screen.open_run("ana")
    screen.wait(lambda: screen.items("runView"), "the run view")
    screen.shown.click(screen.one("useButton"))
    note = screen.find("runsMessage")
    screen.wait(
        lambda: str(note.property("text")).startswith("There is no plugin"),
        "the notice",
    )
    language(screen, "it")
    screen.wait(
        lambda: str(note.property("text")).startswith("Non esiste nessun plugin"),
        "the notice in Italian",
    )


# a failed analysis ----------------------------------------------------------------------------


def failed(project: Path, error: str, source: str) -> None:
    make_record_run(
        project / "ana",
        started=stamp(5),
        name="Breaks",
        sample="",
        state="failed",
        error=error,
        log=(("error", source, error),),
    )
    edit_record(
        project / "ana",
        lambda d: d["made_by"].update(
            kind="analysis", plugin="means", entry="means:breaks"
        ),
    )


def open_failed(runs_screen: Make, error: str, source: str) -> tuple[RunsScreen, Any]:
    screen = runs_screen(lambda p: failed(p, error, source))
    language(screen, "en")
    screen.settle_list()
    screen.open_run("ana")
    screen.wait(lambda: screen.items("runView"), "the run view")
    return screen, screen.find("runView")


def test_a_failed_analysis_quotes_what_the_plugin_said(runs_screen: Make) -> None:
    said = "RuntimeError: the analysis broke (means.py, line 45)"
    screen, view = open_failed(runs_screen, said, "experiment")
    screen.wait(
        lambda: (
            view.property("resultText")
            == f"The analysis failed. The plugin says: “{said}”"
        ),
        "the quote",
    )
    language(screen, "it")
    screen.wait(
        lambda: (
            view.property("resultText")
            == f"L’analisi è fallita. Il plugin riporta: “{said}”"
        ),
        "the quote in Italian",
    )


def test_a_crashed_analysis_is_not_quoted_as_the_plugin(runs_screen: Make) -> None:
    said = "The analysis's process ended unexpectedly (exit code 3)."
    screen, view = open_failed(runs_screen, said, "core")
    screen.wait(
        lambda: "ended unexpectedly" in str(view.property("resultText")), "text"
    )
    assert "plugin says" not in str(view.property("resultText"))
