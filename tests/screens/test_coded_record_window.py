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
from tests.screens.test_analysis_wording_window import edit_record
from tests.bridges_support import act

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
CRASH = "The experiment’s process ended unexpectedly (exit code 3)."
LOST = "Instrument smu1 stopped answering: its process ended (exit code -9)."
# what the core writes for a run that lost an instrument: the loss's own code and the cause's code and facts
LOST_FACTS = {
    "name": "smu1",
    "reason": "its process ended (exit code -9)",
    "reasonCode": "process-ended",
    "reasonFacts": {"exit_code": -9},
}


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
    make_record_run(
        project / "r-wrong-kind",
        started=stamp(10),
        state="failed",
        error="The role 'gate' needs SourceMeter set_level; plays SourceMeter without: level.",
        error_code="wrong-kind",
        error_facts={
            "role": "gate",
            "kind": "SourceMeter",
            "bound": "SourceMeter",
            "lacking": ["level"],
        },
        name="Wk",
        log=(),
    )
    make_record_run(
        project / "r-crashed",
        started=stamp(20),
        state="failed",
        error=CRASH,
        error_code="worker-exited",
        error_facts={"exit_code": "3", "last": "", "noun": "experiment"},
        name="Cr",
        log=(),
    )
    make_record_run(
        project / "r-lost",
        started=stamp(30),
        state="failed",
        error=LOST,
        error_code="stopped-answering",
        error_facts=LOST_FACTS,
        name="Lo",
        log=(
            ("error", "core", LOST, "stopped-answering", LOST_FACTS),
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
    assert act(screen.shown.bridges.language, "setLanguage", code=code)["ok"]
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


def test_a_missing_method_names_the_methods_not_the_kind_twice(
    runs_screen: Make,
) -> None:
    screen = opened(runs_screen, "r-wrong-kind")
    assert (
        screen.visible("view.runResult").property("text")
        == "Failed: The instrument for gate lacks what the experiment needs: level"
    )
    say(screen, "it")
    assert (
        screen.visible("view.runResult").property("text")
        == "Fallita: Allo strumento per gate manca quanto serve all’esperimento: level"
    )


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


def test_a_crashed_worker_is_worded_from_its_code(runs_screen: Make) -> None:
    screen = opened(runs_screen, "r-crashed")
    assert screen.visible("view.runResult").property("text") == f"Failed: {CRASH}"
    say(screen, "it")
    assert screen.visible("view.runResult").property("text") == (
        "Fallita: Il processo dell’esperimento si è interrotto all’improvviso (codice di uscita 3)."
    )


def test_a_crashed_analysis_is_worded_from_its_code(runs_screen: Make) -> None:
    sentence = "The analysis’s process ended unexpectedly (exit code 3)."

    def written_analysis(project: Path) -> None:
        make_record_run(
            project / "ana",
            started=stamp(0),
            name="Breaks",
            sample="",
            state="failed",
            error=sentence,
            error_code="worker-exited",
            error_facts={"exit_code": "3", "last": "", "noun": "analysis"},
            log=(("error", "core", sentence),),
        )
        edit_record(
            project / "ana",
            lambda d: d["made_by"].update(
                kind="analysis", plugin="means", entry="means:breaks"
            ),
        )

    screen = runs_screen(written_analysis)
    screen.open_run("ana")
    screen.wait(lambda: screen.present("view.runResult"), "the result line")
    assert screen.visible("view.runResult").property("text") == f"Failed: {sentence}"
    say(screen, "it")
    assert screen.visible("view.runResult").property("text") == (
        "Fallita: Il processo dell’analisi si è interrotto all’improvviso (codice di uscita 3)."
    )


def test_an_instrument_lost_mid_run_reads_in_the_app_language_on_its_record(
    runs_screen: Make,
) -> None:
    screen = opened(runs_screen, "r-lost")
    assert (
        screen.visible("view.runResult")
        .property("text")
        .startswith("Failed: smu1 stopped answering: ")
    )
    say(screen, "it")
    assert screen.visible("view.runResult").property("text") == (
        "Fallita: Strumento smu1 non risponde più: Il processo del plugin è terminato (codice di uscita -9)."
    )
    text = details(screen)
    assert text.startswith("Strumento smu1 non risponde più")
    assert LOST not in text
    assert "stopped answering" not in log_words(screen)
    say(screen, "en")
    assert (
        screen.visible("view.runResult")
        .property("text")
        .startswith("Failed: smu1 stopped answering: ")
    )
