"""Keyed core log lines in the app: the Run and Runs bridges carry `key` and `args`, and the QML words them in the
window's language (the saved run's log and the live log card); a line without a key shows as written."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication

from tools.fakes import run as run_fake
from nanoapp.bridges.run import lines as log_module

from tests.bridges_support import act, until
from tests.harness.page import open_run
from tests.harness.experiments import Make as ExperimentsMake
from tests.run_support import RunSet
from tests.harness.runs import Make, RunsScreen
from tests.runs_support import make_record_run, stamp
from tests.bridges.test_bridges_run_run import going, ready

pytest_plugins = (
    "tests.bridges_support",
    "tests.run_support",
    "tests.harness.bench",
    "tests.harness.runs",
    "tests.runs_support",
    "tests.harness.experiments",
)

ZEROED = {
    "outputs": [
        {"name": "gate", "value": 0.0, "unit": "V"},
        {"name": "drain", "value": 0.0, "unit": "V"},
    ]
}
KEYED: tuple[tuple, ...] = (
    ("info", "core", "State: done", "state", {"state": "done"}),
    (
        "info",
        "core",
        "Outputs brought to zero: gate 0.000 V, drain 0.000 V",
        "outputs-zeroed",
        ZEROED,
    ),
    (
        "info",
        "core",
        "gate kept on at 1.200 V",
        "kept-on",
        {"name": "gate", "value": 1.2, "unit": "V"},
    ),
    ("info", "core", "smu is at its safe state", "safe", {"name": "smu"}),
    ("info", "plugin", "a plugin line"),
    ("warning", "core", "An old file line, written before keys"),
)


def hub_line(text: str, key: str | None = None, args: Any = None) -> dict:
    line = run_fake.line(40, text)
    if key is not None:
        line.update(key=key, args=args)
    return line


def row(log: Any, index: int) -> tuple:
    """`(text, key, args)` of one row of a `LogModel`."""
    at = log.index(index, 0)
    return tuple(log.data(at, role) for role in (log.TEXT, log.KEY, log.ARGS))


# a. the Run bridge's log


def test_a_hub_line_keeps_its_key_and_args_and_an_unkeyed_one_has_none(
    run_set: RunSet,
) -> None:
    control = ready(run_set)
    going(control, run_set)
    log = run_set.run.log
    control.kwargs["on_log"]("r1", hub_line("State: done", "state", {"state": "done"}))
    control.kwargs["on_log"]("r1", hub_line("plain"))
    until(lambda: log.rowCount() == 2, what="the lines")
    assert row(log, 0) == ("State: done", "state", {"state": "done"})
    assert row(log, 1) == ("plain", "", {})


def test_the_older_lines_row_has_its_key(monkeypatch: Any) -> None:
    monkeypatch.setattr(log_module, "LOG_CAP", 3)
    log = log_module.LogModel()
    for first in (
        0,
        3,
    ):  # a batch over the cap keeps only its end: the second drops the oldest
        log.append(
            [
                {"time": "", "level": "info", "source": "s", "text": f"t{n}"}
                for n in range(first, first + 3)
            ]
        )
    assert row(log, 0) == (log_module.OLDER_LINES, "older-lines", {})
    assert row(log, 1)[1:] == ("", {})


# b. the Runs bridge's log


def test_the_opened_runs_log_lines_carry_key_and_args(rig: Any) -> None:
    project = rig()
    folder = project.real("keyed", log=KEYED)
    project.reload()
    assert project.open(folder) == []
    lines = project.runs.log
    assert [(line["key"], line["args"]) for line in lines] == [
        ("state", {"state": "done"}),
        ("outputs-zeroed", ZEROED),
        ("kept-on", {"name": "gate", "value": 1.2, "unit": "V"}),
        ("safe", {"name": "smu"}),
        ("", {}),
        ("", {}),
    ]
    assert lines[0]["text"] == "State: done"


# c. the saved run on screen


def prepare(project: Path) -> None:
    make_record_run(project / "keyed", started=stamp(0), name="K", log=KEYED)


def shown_lines(screen: RunsScreen) -> list[str]:
    rows = screen.visible("view.runLog").part("list").all()
    bodies = [row.part("bodyLabel") for row in rows]
    return [str(body.property("text")) for body in bodies if body.shown()]


def open_keyed(runs_screen: Make, language: str) -> RunsScreen:
    screen = runs_screen(prepare)
    if language != "en":
        act(screen.shown.bridges.language, "setLanguage", code=language)
        until(lambda: screen.shown.bridges.language.snapshot["language"] == language)
    screen.open_run("keyed")
    screen.wait(lambda: len(shown_lines(screen)) == len(KEYED), "the lines")
    return screen


def test_a_saved_runs_keyed_lines_read_in_italian(runs_screen: Make) -> None:
    screen = open_keyed(runs_screen, "it")
    lines = shown_lines(screen)
    assert lines[0] == "core: Stato: completata"
    assert lines[1] == "core: Uscite azzerate: gate 0.000 V, drain 0.000 V"
    assert lines[2] == "core: Canale gate lasciato acceso a 1.200 V"
    assert lines[3] == "core: Strumento smu in sicurezza"
    assert lines[4] == "plugin: a plugin line"
    assert lines[5] == "core: An old file line, written before keys"
    assert screen.shown.warnings == []


def test_a_saved_runs_keyed_lines_read_in_english(runs_screen: Make) -> None:
    screen = open_keyed(runs_screen, "en")
    lines = shown_lines(screen)
    assert lines[0] == "core: State: done"
    assert lines[1] == "core: Outputs brought to zero: gate 0.000 V, drain 0.000 V"
    assert lines[2] == "core: gate kept on at 1.200 V"
    assert lines[3] == "core: smu is at its safe state"
    assert lines[4:] == [
        "plugin: a plugin line",
        "core: An old file line, written before keys",
    ]


def test_a_saved_runs_lines_follow_the_language(runs_screen: Make) -> None:
    screen = open_keyed(runs_screen, "en")
    act(screen.shown.bridges.language, "setLanguage", code="it")
    screen.wait(lambda: shown_lines(screen)[0] == "core: Stato: completata", "Italian")


# d. the live log


def say_keyed(page: Any, text: str, key: str, args: dict) -> None:
    control = page.screen.seams.controls[-1]
    control.on_log(run_fake.RUN, hub_line(text, key, args))


def test_a_keyed_live_line_reads_in_italian_and_is_copied_so(
    experiments_screen: ExperimentsMake,
) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    act(screen.shown.bridges.language, "setLanguage", code="it")
    until(lambda: screen.shown.bridges.language.snapshot["language"] == "it")
    before = page.run.log.rowCount()
    say_keyed(page, "smu is at its safe state", "safe", {"name": "smu"})
    until(lambda: page.run.log.rowCount() == before + 1, what="the line")
    screen.wait(
        lambda: page.log_texts()[-1] == "core: Strumento smu in sicurezza",
        "the line in Italian",
    )
    screen.focus_on(page.visible("logCard.view.list"))
    screen.shown.key(Qt.Key.Key_Up)
    QGuiApplication.clipboard().setText("before")
    screen.shown.key(Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    screen.wait(lambda: QGuiApplication.clipboard().text() != "before", "the copy")
    assert (
        QGuiApplication.clipboard().text().endswith("core: Strumento smu in sicurezza")
    )
    act(screen.shown.bridges.language, "setLanguage", code="en")
    screen.wait(
        lambda: page.log_texts()[-1] == "core: smu is at its safe state",
        "the line in English",
    )


def test_an_unkeyed_live_line_shows_as_written_in_italian(
    experiments_screen: ExperimentsMake,
) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    act(screen.shown.bridges.language, "setLanguage", code="it")
    before = page.run.log.rowCount()
    page.screen.seams.controls[-1].on_log(run_fake.RUN, hub_line("Point 41"))
    until(lambda: page.run.log.rowCount() == before + 1, what="the line")
    screen.wait(lambda: page.log_texts()[-1] == "core: Point 41", "the line")


# e. what a worker and a plugin say, in the live log
WORKER_LINES: tuple[tuple, ...] = (
    (
        "smu1 stopped answering: the plugin's process ended",
        "stopped-answering",
        {
            "name": "smu1",
            "reason": "the plugin's process ended while it was asked 'read'",
            "reasonCode": "died-waiting",
            "reasonFacts": {"method": "read", "exit_code": 3, "tail": ""},
        },
        (
            "core: smu1 stopped answering: The plugin’s process ended while it was asked “read” (exit code 3).",
            "core: Strumento smu1 non risponde più: Il processo del plugin è terminato mentre gli si chiedeva “read” (codice di uscita 3).",
        ),
    ),
    (
        "keithley: could not be brought to its safe state: gate (keithley:a): relay stuck",
        "not-safe",
        {
            "name": "keithley",
            "problem": "gate (keithley:a): relay stuck",
            "problemCode": "driver-said",
            "problemFacts": {
                "detail": "relay stuck",
                "role": "gate",
                "where": "keithley:a",
            },
        },
        (
            "core: keithley: could not be brought to its safe state: gate (keithley:a): The plugin says: “relay stuck”",
            "core: Strumento keithley non portato in sicurezza: gate (keithley:a): Il plugin riporta: “relay stuck”",
        ),
    ),
    (
        "demo is not declared for linux",
        "not-declared",
        {"plugin": "demo", "system": "linux"},
        (
            "core: The plugin “demo” is not declared for Linux; it may not work here.",
            "core: Il plugin “demo” non è dichiarato per Linux: qui potrebbe non funzionare.",
        ),
    ),
)


def test_a_worker_or_plugin_line_reads_in_the_language_across_a_switch(
    experiments_screen: ExperimentsMake,
) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    control = screen.seams.controls[-1]
    for text, key, args, _ in WORKER_LINES:
        before = page.run.log.rowCount()
        # a plugin's warning is told before any run: no run goes with it
        run = None if key == "not-declared" else run_fake.RUN
        control.on_log(run, hub_line(text, key, args))
        until(lambda: page.run.log.rowCount() == before + 1, what="the line")
    for language in ("en", "it", "en"):
        act(screen.shown.bridges.language, "setLanguage", code=language)
        want = [line[3][0 if language == "en" else 1] for line in WORKER_LINES]
        screen.wait(
            lambda want=want: page.log_texts()[-len(want) :] == want,
            f"the lines in {language}",
        )
