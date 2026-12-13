"""A failed or refused run's reason, from a record on disk, read through the Runs bridge in the real window: the
result line, the Details and the log say it in the app's language, again after a language switch. (The facts
cross the bridge as a Qt list in a Qt map, which QML does not take for an array.)"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication

from tests.harness.items import checked, walk
from tests.harness.runs import Make, RunsScreen
from tests.runs_support import make_record_run, stamp

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.runs",
    "tests.runs_support",
)

SENTENCE = "Instrument smu1 is not on this bench."
FACTS = {"instrument": "smu1"}
ENGLISH = "smu1 is not on this bench"
ITALIAN = "smu1 non è su questo banco di misura"


def written(project: Path) -> None:
    make_record_run(
        project / "r-refused",
        started=stamp(0),
        state="failed",
        error=SENTENCE,
        error_code="instrument-missing",
        error_facts=FACTS,
        name="Re",
        log=(
            (
                "error",
                "core",
                SENTENCE,
                "run-error",
                {"code": "instrument-missing", "facts": FACTS},
            ),
            ("info", "core", "State: failed"),
        ),
    )


def log_words(screen: RunsScreen) -> str:
    log = screen.visible("view.runLog").item()
    return " | ".join(
        str(item.property("text"))
        for item in walk(checked(log, "the log"))
        if item.property("text")
    )


def opened(runs_screen: Make, folder: str = "r-refused") -> RunsScreen:
    screen = runs_screen(written)
    screen.open_run(folder)
    screen.wait(lambda: screen.present("view.runResult"), "the result line")
    screen.shown.settle()
    return screen


def say(screen: RunsScreen, code: str) -> None:
    assert screen.shown.bridges.language.setLanguage(code)
    screen.shown.settle()


def details(screen: RunsScreen) -> str:
    if not screen.present("view.detailsBlock"):
        screen.shown.click(screen.visible("view.detailsButton"))
        screen.wait(lambda: screen.present("view.detailsBlock"), "the details block")
    return str(screen.visible("view.plotCard.detailsText").property("text"))


def test_the_result_line_words_the_reason_and_follows_the_language(
    runs_screen: Make,
) -> None:
    screen = opened(runs_screen)
    assert screen.visible("view.runResult").property("text") == f"Failed: {ENGLISH}"
    say(screen, "it")
    assert screen.visible("view.runResult").property("text") == f"Fallita: {ITALIAN}"
    say(screen, "en")
    assert screen.visible("view.runResult").property("text") == f"Failed: {ENGLISH}"


def test_the_details_open_with_the_worded_reason_and_never_the_english_sentence(
    runs_screen: Make,
) -> None:
    screen = opened(runs_screen)
    text = details(screen)
    assert text.startswith(ENGLISH)
    assert SENTENCE not in text
    say(screen, "it")
    text = details(screen)
    assert text.startswith(ITALIAN)
    assert SENTENCE not in text
    assert "State: failed" in text


def test_the_log_line_of_the_reason_is_worded_in_the_window(runs_screen: Make) -> None:
    screen = opened(runs_screen)
    assert ENGLISH in log_words(screen)
    assert SENTENCE not in log_words(screen)
    say(screen, "it")
    assert ITALIAN in log_words(screen)
    assert SENTENCE not in log_words(screen)


def test_copy_details_carries_the_reason_once_in_both_kinds_of_record(
    runs_screen: Make,
) -> None:
    def written_both(project: Path) -> None:
        written(project)
        make_record_run(
            project / "r-old",
            started=stamp(20),
            state="failed",
            error="it broke",
            name="Old",
            log=(),
        )

    screen = runs_screen(written_both)
    for folder, reason in (("r-refused", ENGLISH), ("r-old", "it broke")):
        screen.open_run(folder)
        screen.wait(lambda: screen.present("view.runResult"), "the result line")
        QGuiApplication.clipboard().setText("before")
        screen.shown.click(screen.visible("view.copyDetailsButton"))
        screen.wait(
            lambda: QGuiApplication.clipboard().text() != "before",
            "the clipboard written",
        )
        copied = QGuiApplication.clipboard().text()
        assert copied.startswith(reason)
        assert copied.count(reason) == 1, copied
        screen.key(Qt.Key.Key_Escape)
        screen.wait(lambda: not screen.present("view"), "back to the list")
