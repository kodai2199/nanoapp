"""The Runs screen with one run opened (M6 step 7b): the cards, the result line, the actions, the focus, the geometry.

Everything on a real data folder: the runs are written the way the core writes them, opened by keyboard, read back from
the screen. Trash, file manager and clipboard are never the user's.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QRectF, Qt

import nanoapp.bridges.experiments as experiments_module

from tests.harness.page import card_fields, shown_in_order
from tests.harness.screen import overflows
from tests.bridges_support import until
from tests.harness.items import address_of, checked, walk
from tests.harness.runs import Make, RunsScreen
from tools.fakes.run import make_offer
from tests.runs_support import make_record_run, stamp

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.runs",
    "tests.runs_support",
)

LOG = (
    ("info", "core", "started"),
    ("warning", "m", "slow reply"),
    ("error", "plugin", "it broke"),
)


def written(project: Path) -> None:
    """One run of each outcome, `r-done` the full one: oldest is `r-done`, newest `r-cut`."""
    make_record_run(
        project / "r-done",
        started=stamp(0),
        name="S12",
        sample="chip 4",
        notes="first line\nsecond line",
        simulated=True,
        no_limits=("m",),
        plots=(("vg", "i"), ("vg", "elapsed")),
        points=5,
        log=LOG,
    )
    make_record_run(
        project / "r-stopped", started=stamp(10), state="stopped", name="St"
    )
    make_record_run(
        project / "r-failed",
        started=stamp(20),
        state="failed",
        error="it broke",
        name="Fa",
        log=LOG,
    )
    make_record_run(
        project / "r-unsafe",
        started=stamp(30),
        safe=False,
        not_safe=("gate", "drain"),
        name="Un",
    )
    make_record_run(
        project / "r-cut", started=stamp(40), state="running", ended=None, name="In"
    )


def opened(runs_screen: Make, folder: str = "r-done") -> RunsScreen:
    screen = runs_screen(written)
    screen.open_run(folder)
    screen.wait(lambda: screen.present("view"), "the run view")
    screen.wait(lambda: screen.present("view.runResult"), "the result line")
    screen.shown.settle()
    return screen


ROLE_PARTS = ("roleName", "roleChannel", "roleLimits", "roleSimulated", "roleNoLimits")


PARAMETER_PARTS = {
    "parameterLabel": "label",
    "parameterValue": "valueLine",
    "parameterUnit": "unit",
}


def texts(screen: RunsScreen, name: str) -> list[str]:
    """The `text` of every visible item called `name`, top to bottom, left to right."""
    if name == "runTag":
        tags = screen.handle("view.tagList").all()
        return [str(t.property("text")) for t in tags if t.shown()]
    if name in ROLE_PARTS:
        roles = screen.handle("view.instrumentsCard.list").all()
        found = [row.part(name) for row in roles]
        return [str(p.property("text")) for p in found if p.shown()]
    if name == "instrumentsSimulated":
        tag = screen.handle("view.instrumentsCard.simulatedTag")
        return [str(tag.property("text"))] if tag.shown() else []
    if name in PARAMETER_PARTS:
        fields = card_fields(screen, "view.parametersCard")
        found = shown_in_order([f.part(PARAMETER_PARTS[name]) for f in fields])
        return [str(p.property("text")) for p in found]
    raise AssertionError(f"no handle for {name!r}")


def clipboard() -> str:
    from PySide6.QtGui import QGuiApplication

    return QGuiApplication.clipboard().text()


def set_clipboard(text: str) -> None:
    from PySide6.QtGui import QGuiApplication

    QGuiApplication.clipboard().setText(text)


# --- the cards ---------------------------------------------------------------------------------


def test_the_parameters_card_says_each_label_value_and_unit_as_they_ran(
    runs_screen: Make,
) -> None:
    screen = opened(runs_screen)
    assert texts(screen, "parameterLabel") == ["vds", "start", "stop"]
    assert texts(screen, "parameterValue") == ["0.1", "0", "2"]
    assert texts(screen, "parameterUnit") == ["V", "V", "V"]
    assert (
        screen.visible("view.parametersCard.parametersCorner").property("text")
        == "as they ran"
    )
    assert screen.visible("view.parametersCard").property("title") == "Parameters"
    # read-only: no field to type in
    fields = card_fields(screen, "view.parametersCard")
    assert shown_in_order([f.part("input") for f in fields]) == []


def test_the_run_card_says_name_sample_notes_and_the_folder_name(
    runs_screen: Make,
) -> None:
    screen = opened(runs_screen)
    assert screen.visible("view.details.runName").property("text") == "S12"
    assert screen.visible("view.details.runSample").property("text") == "chip 4"
    assert (
        screen.visible("view.details.notesField").property("text")
        == "first line\nsecond line"
    )
    assert screen.visible("view.details.runFolder").property("text") == "r-done"
    assert screen.present("view.details.notesSaved") == []
    # name and sample are not fields on an opened run
    assert screen.present("view.details.nameField") == []
    assert screen.present("view.details.sampleField") == []
    notes = screen.visible("view.details.notesField").part("field")
    assert notes.property("readOnly") is False


def test_the_instruments_card_says_channel_limits_simulated_and_no_limits_accepted(
    runs_screen: Make,
) -> None:
    screen = opened(runs_screen)
    assert texts(screen, "roleName") == ["gate", "drain"]
    assert texts(screen, "roleChannel") == ["m · channel a", "m"]
    assert texts(screen, "roleLimits") == ["Maximum voltage 10 V · Largest jump 0.5 V"]
    assert texts(screen, "roleSimulated") == []  # the corner says it once
    assert texts(screen, "roleNoLimits") == ["No limits, accepted"] * 2
    assert texts(screen, "instrumentsSimulated") == ["Simulated"]


LABELS = (
    {"name": "vds", "label": "Vds", "type": "float", "unit": "V"},
    {"name": "start", "label": "Vg from", "type": "float", "unit": "V"},
    {"name": "stop", "type": "float", "unit": "V"},  # no label: its name
)


def test_a_run_of_a_found_experiment_shows_the_declared_labels_and_worded_limits(
    runs_screen: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Every read of the offers (the first, and any a bench change brings later) finds this one,
    # so no read still out can put the project's own offers back over it.
    real = experiments_module._read

    def read(*args: Any) -> tuple[list, str, dict]:
        _, newest, declared, values = real(*args)
        offer = make_offer(
            plugin="scenarios", entry="scenarios:scenarios:tagged", parameters=LABELS
        )
        return [offer], newest, declared, values

    monkeypatch.setattr(experiments_module, "_read", read)
    screen = opened(runs_screen)
    screen.wait(
        lambda: texts(screen, "parameterLabel") == ["Vds", "Vg from", "stop"],
        "the declared labels",
    )
    assert texts(screen, "roleLimits") == ["Maximum voltage 10 V · Largest jump 0.5 V"]
    assert texts(screen, "parameterValue") == [
        "0.1",
        "0",
        "2",
    ]  # the values stay as they ran


def test_a_run_of_an_experiment_that_is_gone_shows_names_and_still_worded_limits(
    runs_screen: Make,
) -> None:
    screen = opened(runs_screen)
    # the experiments found (the first-party plugins) are not this run's: no `scenarios` entry among them
    assert all(
        o["plugin"] != "scenarios" for o in screen.shown.bridges.experiments.offers
    )
    assert texts(screen, "parameterLabel") == ["vds", "start", "stop"]
    limits = texts(screen, "roleLimits")
    assert limits == ["Maximum voltage 10 V · Largest jump 0.5 V"]
    assert "max_" not in " ".join(limits)


def test_a_run_without_the_oddities_shows_no_such_tags(runs_screen: Make) -> None:
    screen = opened(runs_screen, "r-stopped")
    assert texts(screen, "roleSimulated") == []
    assert texts(screen, "roleNoLimits") == []
    assert texts(screen, "instrumentsSimulated") == []
    assert texts(screen, "roleLimits") == ["Maximum voltage 10 V · Largest jump 0.5 V"]
    assert screen.visible("view.details.runName").property("text") == "St"


def test_the_header_names_the_run_its_ending_and_its_tags(runs_screen: Make) -> None:
    screen = opened(runs_screen)
    header = screen.visible("view.header")
    assert [c for c in header.property("crumbs").toVariant()] == ["Runs", "S12"]
    assert header.property("title") == "Transfer curve"
    assert header.property("subtitle").startswith("Run S12 · ")
    assert screen.visible("view.outcomeTag").property("text") == "Done"
    assert texts(screen, "runTag") == ["Simulated", "No limits"]
    assert screen.visible("view").property("visible") is True
    assert screen.present("list") == []
    assert screen.present("view.runNotSafe") == []


# --- the plot, the log, the result line ----------------------------------------------------------


def test_the_plot_is_drawn_from_the_saved_points(runs_screen: Make) -> None:
    screen = opened(runs_screen)
    assert screen.visible("view.runPlot").property("count") == 5
    assert screen.visible("view.runPlot").property("accessibleTitle") == "i against vg"
    assert screen.present("view.runPlot.emptyLabel") == []
    assert screen.visible("view.runResult").property("text") == "Done"
    assert (
        screen.visible("view.runResult").property("detail") == "5 points · 01:04 · safe"
    )
    assert screen.visible("view.runResult").property("tone") == "done"


def test_alt_digits_choose_a_plot_from_anywhere_in_the_run_view(
    runs_screen: Make,
) -> None:
    screen = opened(runs_screen)
    screen.visible("view.backButton").forceActiveFocus(Qt.FocusReason.TabFocusReason)
    screen.wait(lambda: screen.focus_name() == "backButton", "the back button")
    screen.shown.key(Qt.Key.Key_2, Qt.KeyboardModifier.AltModifier)
    screen.wait(
        lambda: (
            screen.visible("view.runPlot").property("accessibleTitle")
            == "elapsed against vg"
        ),
        "second plot",
    )
    screen.shown.key(Qt.Key.Key_1, Qt.KeyboardModifier.AltModifier)
    screen.wait(
        lambda: (
            screen.visible("view.runPlot").property("accessibleTitle") == "i against vg"
        ),
        "first plot",
    )


def test_with_several_plots_a_chooser_picks_one_and_the_log_switch_follows_it(
    runs_screen: Make,
) -> None:
    screen = opened(runs_screen)
    assert screen.visible("view.plotChooser").property("visible") is True
    assert [
        e["text"]
        for e in screen.visible("view.plotChooser").property("model").toVariant()
    ] == [
        "i against vg",
        "elapsed against vg",
    ]
    screen.shown.key(Qt.Key.Key_2, Qt.KeyboardModifier.AltModifier)
    # Alt+2 is the card's own key once the focus is inside the page: else click the segment
    if (
        screen.visible("view.runPlot").property("accessibleTitle")
        != "elapsed against vg"
    ):
        screen.shown.click(
            screen.visible("view.plotChooser").with_text("elapsed against vg")
        )
    screen.wait(
        lambda: (
            screen.visible("view.runPlot").property("accessibleTitle")
            == "elapsed against vg"
        ),
        "second plot",
    )
    assert screen.visible("view.runPlot").property("count") == 5
    screen.shown.click(screen.visible("view.logSwitch"))
    screen.wait(
        lambda: screen.visible("view.logSwitch").property("checked") is True,
        "log axis on",
    )
    assert screen.runs.plots[1]["feed"].logY is True
    assert screen.runs.plots[0]["feed"].logY is False
    screen.shown.click(screen.visible("view.plotChooser").with_text("i against vg"))
    screen.wait(
        lambda: (
            screen.visible("view.runPlot").property("accessibleTitle") == "i against vg"
        ),
        "first plot",
    )
    assert screen.visible("view.logSwitch").property("checked") is False
    screen.shown.click(
        screen.visible("view.plotChooser").with_text("elapsed against vg")
    )
    screen.wait(
        lambda: screen.visible("view.logSwitch").property("checked") is True,
        "still log on",
    )


@pytest.mark.parametrize("code", ["en", "it"])
def test_the_plot_chooser_names_are_not_elided_at_the_minimum_size(
    runs_screen: Make, code: str
) -> None:
    screen = opened(runs_screen)
    resize(screen, SIZES["minimum"])
    if code != "en":
        language(screen, code)
    screen.shown.window.grabWindow()
    screen.shown.settle()
    labels = [
        item
        for item in walk(
            checked(screen.visible("view.plotChooser").item(), "the chooser")
        )
        if isinstance(item.property("text"), str)
        and item.property("text")
        not in ("", "Alt", "Alt 1", "Alt 2", "1", "2")  # key caps
    ]
    assert len(labels) == 2
    for label in labels:
        assert label.property("truncated") is False, label.property("text")


def test_one_plot_has_no_chooser(runs_screen: Make) -> None:
    def prepare(project: Path) -> None:
        make_record_run(project / "solo", started=stamp(0), name="One")

    screen = runs_screen(prepare)
    screen.open_run("solo")
    screen.wait(lambda: screen.present("view.runPlot"), "the plot")
    assert screen.present("view.plotChooser") == []
    assert screen.present("view.logSwitch") != []


def test_a_run_without_points_says_so_instead_of_drawing(runs_screen: Make) -> None:
    def prepare(project: Path) -> None:
        make_record_run(project / "none", started=stamp(0), name="Empty", points=0)

    screen = runs_screen(prepare)
    screen.open_run("none")
    screen.wait(lambda: screen.present("view.runResult"), "the result")
    assert screen.visible("view.runResult").property("detail").startswith("0 points")
    screen.wait(lambda: screen.present("view.runPlot.emptyLabel"), "the empty plot")
    assert (
        screen.visible("view.runPlot.emptyLabel").property("text")
        == "No points were saved"
    )


def test_the_log_card_shows_the_lines_the_run_wrote(runs_screen: Make) -> None:
    screen = opened(runs_screen)
    assert screen.visible("view.runLog").property("lineCount") == 3
    assert screen.present("view.logCard.emptyLabel") == []


def test_the_log_shows_a_clock_time_not_the_whole_stamp(runs_screen: Make) -> None:
    screen = opened(runs_screen)
    stamps = [
        str(item.property("text"))
        for item in walk(checked(screen.visible("view.runLog").item(), "the log"))
        if re.fullmatch(r"[0-9T:.+\- ]+", str(item.property("text") or "")) is not None
        and item.property("text") != ""
    ]
    assert len(stamps) == 3
    for text in stamps:
        assert re.fullmatch(r"\d\d:\d\d:\d\d", text), text


def test_a_run_with_no_log_says_the_log_is_empty(runs_screen: Make) -> None:
    def prepare(project: Path) -> None:
        make_record_run(project / "mute", started=stamp(0), name="Mute", log=())

    screen = runs_screen(prepare)
    screen.open_run("mute")
    screen.wait(lambda: screen.present("view.logCard.emptyLabel"), "the empty log")
    assert (
        screen.visible("view.logCard.emptyLabel").property("text") == "The log is empty"
    )


def test_a_stopped_run_says_stopped(runs_screen: Make) -> None:
    screen = opened(runs_screen, "r-stopped")
    assert screen.visible("view.runResult").property("text") == "Stopped"
    assert screen.visible("view.runResult").property("tone") == "stopped"
    assert screen.visible("view.outcomeTag").property("text") == "Stopped"
    assert screen.present("view.detailsButton") == []
    assert screen.present("view.runNotSafe") == []


def test_a_failed_run_says_why_and_opens_its_details(runs_screen: Make) -> None:
    screen = opened(runs_screen, "r-failed")
    assert screen.visible("view.runResult").property("text") == "Failed: it broke"
    assert screen.visible("view.runResult").property("tone") == "failed"
    assert screen.visible("view.outcomeTag").property("text") == "Failed"
    assert screen.present("view.detailsBlock") == []
    screen.shown.click(screen.visible("view.detailsButton"))
    screen.wait(lambda: screen.present("view.detailsBlock"), "the details block")
    detail = screen.visible("view.plotCard.detailsText").property("text")
    assert detail.startswith("it broke")
    assert "plugin: it broke" in detail
    screen.shown.click(screen.visible("view.detailsButton"))
    screen.wait(lambda: not screen.present("view.detailsBlock"), "the block closes")


def test_copy_details_puts_the_detail_text_on_the_clipboard(runs_screen: Make) -> None:
    screen = opened(runs_screen, "r-failed")
    set_clipboard("before")
    screen.shown.click(screen.visible("view.copyDetailsButton"))
    screen.wait(lambda: clipboard() != "before", "the clipboard written")
    assert clipboard() == screen.runs.opened["errorDetail"]
    assert clipboard().startswith("it broke")
    assert screen.focus_name() == "copyDetailsButton"


def test_a_run_that_is_not_safe_has_the_red_banner_and_says_so_in_the_result(
    runs_screen: Make,
) -> None:
    screen = opened(runs_screen, "r-unsafe")
    assert (
        screen.visible("view.runNotSafe").property("text") == "NOT safe · gate; drain"
    )
    assert screen.visible("view.runResult").property("tone") == "notsafe"
    assert screen.visible("view.runResult").property("detail").endswith("NOT safe")
    assert "NOT safe" in texts(screen, "runTag")


def test_what_a_driver_said_when_a_run_could_not_be_made_safe_is_the_plugin_s_in_both_languages(
    runs_screen: Make,
) -> None:
    said = "relay stuck closed on channel a"
    facts = {"detail": said, "role": "gate", "where": "keithley:a"}
    text = f"gate (keithley:a): {said}"

    def written_said(project: Path) -> None:
        make_record_run(
            project / "r-said",
            started=stamp(0),
            safe=False,
            not_safe=(text, "drain: plain sentence"),
            name="Sa",
            log=(
                ("info", "core", "started"),
                (
                    "info",
                    "core",
                    f"keithley: could not be brought to its safe state: {text}",
                    "not-safe",
                    {
                        "name": "keithley",
                        "problem": text,
                        "problemCode": "driver-said",
                        "problemFacts": facts,
                    },
                ),
            ),
        )

    screen = runs_screen(written_said)
    screen.open_run("r-said")
    screen.wait(lambda: screen.present("view.runResult"), "the result line")
    screen.shown.settle()
    assert screen.visible("view.runNotSafe").property("text") == (
        f"NOT safe · gate (keithley:a): The plugin says: \u201c{said}\u201d; drain: plain sentence"
    )
    language(screen, "it")
    shown = screen.visible("view.runNotSafe").property("text")
    assert f"gate (keithley:a): Il plugin riporta: \u201c{said}\u201d" in shown
    assert shown.endswith("; drain: plain sentence")
    assert "The plugin says" not in shown and "NOT safe" not in shown


def test_an_interrupted_run_says_interrupted_in_the_result_line(
    runs_screen: Make,
) -> None:
    screen = opened(runs_screen, "r-cut")
    assert screen.visible("view.runResult").property("text") == "Interrupted"
    assert screen.visible("view.outcomeTag").property("text") == "Interrupted"
    assert screen.visible("view.runResult").property("tone") == "stopped"
    assert screen.present("view.runNotSafe") == []


def test_every_outcome_is_one_word_in_the_header_the_result_and_the_list(
    runs_screen: Make,
) -> None:
    screen = runs_screen(written)
    by_folder: dict[str, str] = {}
    for folder, word in (
        ("r-done", "Done"),
        ("r-stopped", "Stopped"),
        ("r-failed", "Failed"),
        ("r-cut", "Interrupted"),
    ):
        screen.open_run(folder)
        screen.wait(lambda: screen.present("view.outcomeTag"), "the tag")
        screen.wait(
            lambda word=word: (
                screen.visible("view.outcomeTag").property("text") == word
            ),
            f"{word}",
        )
        by_folder[folder] = screen.visible("view.outcomeTag").property("text")
        result = screen.visible("view.runResult").property("text")
        assert result == word or result.startswith(f"{word}:"), (folder, result)
        screen.key(Qt.Key.Key_Escape)
        screen.wait(lambda: not screen.is_opened(), "back to the list")
        screen.wait(lambda: screen.focus_name() == "runTable", "the list focused")
    assert by_folder == {
        "r-done": "Done",
        "r-stopped": "Stopped",
        "r-failed": "Failed",
        "r-cut": "Interrupted",
    }


# --- notes ---------------------------------------------------------------------------------------


def notes_field(screen: RunsScreen) -> Any:
    return screen.visible("view.details.notesField").part("field")


def retype_notes(screen: RunsScreen, text: str) -> None:
    screen.focus_on(notes_field(screen))
    screen.key(Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    screen.shown.type(text)


def saved_notes(screen: RunsScreen, folder: str = "r-done") -> str:
    return json.loads(
        (screen.project / folder / "run.json").read_text(encoding="utf-8")
    )["notes"]


def test_notes_are_saved_when_the_field_loses_the_focus_and_saying_so_quietly(
    runs_screen: Make,
) -> None:
    screen = opened(runs_screen)
    retype_notes(screen, "kept")
    assert screen.present("view.details.notesSaved") == []
    assert (
        saved_notes(screen) == "first line\nsecond line"
    )  # nothing before the field is left
    screen.key(Qt.Key.Key_Tab)
    screen.wait(lambda: screen.present("view.details.notesSaved"), "the Saved line")
    assert screen.visible("view.details.notesSaved").property("text") == "Saved"
    assert saved_notes(screen) == "kept"
    assert screen.runs.opened["notes"] == "kept"
    assert screen.visible("view.details.notesField").property("text") == "kept"
    assert screen.present("messageBox") == []  # quietly: no message, no dialog
    assert screen.focus_name() != ""
    assert screen.is_opened()


def test_ctrl_enter_saves_the_notes_and_keeps_the_focus_in_the_field(
    runs_screen: Make,
) -> None:
    screen = opened(runs_screen)
    retype_notes(screen, "by key")
    screen.key(Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
    screen.wait(lambda: screen.present("view.details.notesSaved"), "the Saved line")
    assert saved_notes(screen) == "by key"
    assert screen.focus_name() == "runNotesInput"
    assert (
        screen.visible("view.details.notesField").property("text") == "by key"
    )  # no stray new line either


def test_leaving_the_notes_unchanged_saves_nothing(runs_screen: Make) -> None:
    screen = opened(runs_screen)
    screen.focus_on(notes_field(screen))
    screen.key(Qt.Key.Key_Tab)
    screen.shown.settle()
    assert screen.present("view.details.notesSaved") == []


def test_the_saved_line_goes_when_another_run_is_opened(runs_screen: Make) -> None:
    screen = opened(runs_screen)
    retype_notes(screen, "kept")
    screen.key(Qt.Key.Key_Tab)
    screen.wait(lambda: screen.present("view.details.notesSaved"), "the Saved line")
    screen.key(Qt.Key.Key_Escape)
    screen.wait(lambda: not screen.is_opened(), "back to the list")
    screen.open_run("r-stopped")
    screen.wait(lambda: screen.present("view.runResult"), "the other run")
    assert screen.present("view.details.notesSaved") == []
    assert screen.visible("view.details.notesField").property("text") == ""


def test_esc_with_notes_typed_saves_them_and_goes_back(runs_screen: Make) -> None:
    screen = opened(runs_screen)
    retype_notes(screen, "typed last")
    screen.key(Qt.Key.Key_Escape)
    screen.wait(lambda: not screen.is_opened(), "back to the list")
    screen.wait(lambda: saved_notes(screen) == "typed last", "the notes saved")
    screen.wait(lambda: screen.focus_name() == "runTable", "the list focused")


def test_a_refused_save_says_what_was_refused_and_the_focus_stays(
    runs_screen: Make,
) -> None:
    screen = opened(runs_screen)
    (screen.project / "r-done" / "run.json").write_text(
        "{", encoding="utf-8"
    )  # the record is spoiled
    retype_notes(screen, "lost")
    screen.key(Qt.Key.Key_Tab)
    screen.wait(lambda: screen.present("messageBox"), "the refusal")
    assert (
        screen.visible("messageBox")
        .property("text")
        .startswith("Could not save the notes")
    )
    assert screen.visible("messageBox").property("tone") == "error"
    assert screen.present("view.details.notesSaved") == []
    assert screen.focus_name() != ""
    assert screen.shown.focus_names().count("runView") == 1


# --- the header and the card actions reach the bridge --------------------------------------------


def choose(screen: RunsScreen, menu: str, item_id: str) -> None:
    items = screen.handle(menu).property("items").toVariant()
    for _ in range(len(items) + 1):
        index = screen.handle(menu).property("currentIndex")
        if 0 <= index < len(items) and items[index].get("id") == item_id:
            break
        screen.key(Qt.Key.Key_Down)
    else:
        raise AssertionError(f"{item_id} not reached")
    screen.key(Qt.Key.Key_Return)


def test_use_these_values_asks_for_the_values_of_the_run(runs_screen: Make) -> None:
    screen = opened(runs_screen)
    wanted: list[tuple] = []
    screen.runs.parametersWanted.connect(lambda *a: wanted.append(a))
    screen.shown.click(screen.visible("view.useButton"))
    screen.wait(lambda: wanted, "the values asked for")
    experiment, values, sample, _picks = wanted[0]
    assert experiment == "scenarios:scenarios:tagged"
    assert dict(values) == {"vds": 0.1, "start": 0.0, "stop": 2.0}
    assert sample == "chip 4"
    assert screen.focus_name() == "useButton"


def test_export_writes_the_chosen_format_and_says_so(runs_screen: Make) -> None:
    screen = opened(runs_screen)
    screen.shown.click(screen.visible("view.exportButton"))
    screen.wait(
        lambda: screen.handle("view.runExportMenu").property("opened"), "the menu"
    )
    ids = [
        i["id"]
        for i in screen.handle("view.runExportMenu").property("items").toVariant()
    ]
    assert ids == ["csv", "feather", "png"]
    choose(screen, "view.runExportMenu", "csv")
    screen.wait(lambda: screen.present("messageBox"), "the export done")
    assert screen.visible("messageBox").property("text").startswith("Exported: ")
    assert screen.visible("messageBox").property("tone") == "success"
    assert list((screen.project / "r-done").rglob("*.csv"))
    screen.wait(lambda: screen.focus_name() == "exportButton", "the focus is back")
    assert screen.is_opened()


def test_ctrl_e_opens_the_export_menu_and_esc_closes_only_the_menu(
    runs_screen: Make,
) -> None:
    screen = opened(runs_screen)
    screen.key(Qt.Key.Key_E, Qt.KeyboardModifier.ControlModifier)
    screen.wait(
        lambda: screen.handle("view.runExportMenu").property("opened"), "the menu"
    )
    screen.key(Qt.Key.Key_Escape)
    screen.wait(
        lambda: not screen.handle("view.runExportMenu").property("opened"),
        "the menu closed",
    )
    assert screen.is_opened()
    assert "runView" in screen.shown.focus_names()


def test_show_in_the_file_manager_names_the_folder_of_the_run(
    runs_screen: Make, shown_folders: list[Path]
) -> None:
    screen = opened(runs_screen)
    screen.shown.click(screen.visible("view.showButton"))
    screen.wait(lambda: shown_folders, "the file manager asked")
    assert shown_folders == [screen.project / "r-done"]
    assert screen.focus_name() == "showButton"
    assert screen.present("messageBox") == []


FOCUSED = {
    "runNotesInput": "view.details.notesField.field",
    "lines": "view.runLog.lineView",
    "showButton": "view.showButton",
}


# --- Esc, focus, Tab -----------------------------------------------------------------------------


def test_esc_from_anywhere_in_the_page_goes_back_to_the_same_row(
    runs_screen: Make,
) -> None:
    screen = runs_screen(written)
    for names in (["useButton"], ["runNotesInput"], ["lines"], ["showButton"]):
        screen.key(Qt.Key.Key_Home)
        screen.key(Qt.Key.Key_Down, None)
        screen.key(Qt.Key.Key_Down, None)
        assert screen.current() == 2
        screen.key(Qt.Key.Key_Return)
        screen.wait(screen.is_opened, "opened")
        assert screen.runs.opened["folderName"] == "r-failed"
        screen.wait(lambda: screen.present("view.runResult"), "the page")
        screen.wait(lambda: screen.focus_name() == "useButton", "the page focused")
        if names[0] != "useButton":
            screen.focus_on(screen.visible(FOCUSED[names[0]]))
        assert screen.focus_name() == names[0]
        screen.key(Qt.Key.Key_Escape)
        screen.wait(lambda: not screen.is_opened(), "back to the list")
        screen.wait(lambda: screen.focus_name() == "runTable", "the list focused")
        assert screen.current() == 2, names
        assert screen.section() == "runs"


def test_focus_starts_on_use_values_and_tab_walks_the_page_in_reading_order(
    runs_screen: Make,
) -> None:
    screen = opened(runs_screen, "r-failed")
    assert screen.focus_name() == "useButton"
    walked = [screen.focus_name()]
    for _ in range(13):
        screen.key(Qt.Key.Key_Tab)
        walked.append(screen.focus_name())
    assert walked == [
        "useButton",
        "runNotesInput",
        "logSwitch",
        "detailsButton",
        "copyDetailsButton",
        "exportButton",
        "showButton",
        "analyseButton",
        "editButton",
        "moveButton",
        "trashButton",
        "runPlot",
        "lines",
        "onlyProblems",
    ]
    screen.key(
        Qt.Key.Key_Tab
    )  # leaves the page for the side bar, then comes round to it
    assert "sidebar" in screen.shown.focus_names()
    screen.key(Qt.Key.Key_Backtab)
    assert screen.focus_name() == "onlyProblems"


def test_shift_tab_from_the_first_control_leaves_to_the_side_bar_and_back(
    runs_screen: Make,
) -> None:
    screen = opened(runs_screen)
    screen.key(Qt.Key.Key_Backtab)
    assert screen.focus_name() == "backButton"
    screen.key(Qt.Key.Key_Backtab)
    assert (
        screen.focus_name() == "runHeaderCrumb0"
    )  # the crumb that links to the list (U21)
    screen.key(Qt.Key.Key_Backtab)
    assert "sidebar" in screen.shown.focus_names()
    screen.key(Qt.Key.Key_Tab)
    assert screen.focus_name() == "runHeaderCrumb0"


def test_the_focus_stays_in_the_page_after_each_action(
    runs_screen: Make, shown_folders: list[Path]
) -> None:
    screen = opened(runs_screen, "r-failed")
    for name in ("detailsButton", "detailsButton", "copyDetailsButton", "showButton"):
        screen.shown.click(screen.visible(f"view.{name}"))
        screen.shown.settle()
        assert screen.focus_name() == name, name
        assert "runView" in screen.shown.focus_names()
    screen.shown.click(screen.visible("view.logSwitch"))
    screen.shown.settle()
    assert "runView" in screen.shown.focus_names()
    screen.shown.click(screen.visible("view.useButton"))
    assert screen.focus_name() == "useButton"
    screen.key(Qt.Key.Key_Return)  # Enter on the focused button asks again, focus kept
    assert screen.focus_name() == "useButton"
    assert screen.is_opened()


def test_the_all_runs_button_goes_back_like_esc(runs_screen: Make) -> None:
    screen = opened(runs_screen)
    screen.shown.click(screen.visible("view.backButton"))
    screen.wait(lambda: not screen.is_opened(), "back to the list")
    screen.wait(lambda: screen.focus_name() == "runTable", "the list focused")
    assert screen.current() == 4  # r-done is the oldest of the five


# --- the language switch with a run open ---------------------------------------------------------


def language(screen: RunsScreen, code: str) -> None:
    screen.handle("shell.nav.languageSwitch").activated.emit(code)
    until(lambda: screen.shown.bridges.language.snapshot["language"] == code, what=code)
    screen.shown.settle()


def test_the_language_switch_with_a_run_open_keeps_the_run_the_focus_and_what_was_typed(
    runs_screen: Make,
) -> None:
    screen = opened(runs_screen)
    english = {
        "subtitle": screen.visible("view.header").property("subtitle"),
        "result": screen.visible("view.runResult").property("detail"),
        "back": screen.visible("view.backButton").property("text"),
    }
    retype_notes(screen, "draft")
    focus = screen.focus_id()
    assert screen.focus_name() == "runNotesInput"
    language(screen, "it")
    # the date is written the way the language writes it (no translation needed for that)
    assert screen.visible("view.header").property("subtitle") != english["subtitle"]
    assert screen.is_opened()
    assert screen.runs.opened["folderName"] == "r-done"
    assert screen.focus_id() == focus
    assert (
        screen.visible("view.details.notesField").property("text") == "draft"
    )  # the draft is not thrown away
    assert texts(screen, "parameterLabel") == [
        "vds",
        "start",
        "stop",
    ]  # data, not words
    assert screen.visible("view.details.runName").property("text") == "S12"
    language(screen, "en")
    assert screen.visible("view.header").property("subtitle") == english["subtitle"]
    assert screen.visible("view.runResult").property("detail") == english["result"]
    assert screen.visible("view.backButton").property("text") == english["back"]
    assert screen.focus_id() == focus
    assert screen.visible("view.details.notesField").property("text") == "draft"
    screen.key(Qt.Key.Key_Tab)  # leaving the field still saves the draft
    screen.wait(lambda: saved_notes(screen) == "draft", "the draft saved")
    assert screen.shown.warnings == []


def test_the_words_of_the_endings_follow_the_language(runs_screen: Make) -> None:
    screen = opened(runs_screen, "r-failed")
    language(screen, "it")
    # whatever the Italian word is, it is one word in the tag, the result line and the list
    word = screen.visible("view.outcomeTag").property("text")
    assert word != ""
    language(screen, "en")
    assert screen.visible("view.outcomeTag").property("text") == "Failed"
    assert screen.visible("view.runResult").property("text") == "Failed: it broke"


# --- geometry: nothing overlaps or clips ---------------------------------------------------------

LONG = "N" * 60
LABEL = "a_very_long_parameter_label_that_goes_on_and_on_and_on_and_on_x"
SIZES = {"minimum": (960, 600), "1120": (1120, 700), "1400": (1400, 800)}
PARTS = (
    "runNotSafe",
    "runHeader",
    "runParametersCard",
    "runDetailsCard",
    "runInstrumentsCard",
    "runPlotCard",
    "runLogCard",
)
SLACK = 1


def long_runs(project: Path) -> None:
    """Runs with 60-character names, long parameter labels, a long error and a long instrument."""
    plain = ("vds", 0.1, "V")
    parameters = (
        (LABEL, 123456.789, "V"),
        ("L" * 60, 1.0, "A" * 10),
        plain,
        ("short", 2, ""),
    )
    for folder, fields in (
        (
            "d" * 60,
            {"state": "done", "started": stamp(0)},
        ),
        (
            "f" * 60,
            {
                "state": "failed",
                "started": stamp(10),
                "error": "boom " * 40,
            },
        ),
        (
            "u" * 60,
            {
                "state": "done",
                "started": stamp(20),
                "safe": False,
                "not_safe": ("G" * 60, "D" * 60),
            },
        ),
    ):
        make_record_run(
            project / folder,
            name=LONG,
            sample="S" * 60,
            experiment="X" * 60,
            notes="word " * 60,
            parameters=parameters,
            simulated=True,
            no_limits=("m",),
            plots=(("vg", "i"), ("vg", "elapsed")),
            log=(("info", "core", "long " * 40),) + LOG,
            **fields,
        )
        path = project / folder / "run.json"
        record = json.loads(path.read_text(encoding="utf-8"))
        bench = record["source"]["bench"]
        bench["roles"][0]["name"] = "G" * 60
        bench["roles"][0]["channel"] = "C" * 60
        for role in bench["roles"]:
            role["instrument"] = "M" * 60
        bench["instruments"][0]["name"] = "M" * 60
        path.write_text(json.dumps(record), encoding="utf-8")


def rect_of(item: Any) -> QRectF:
    return item.mapRectToScene(QRectF(0, 0, item.width(), item.height()))


def problems(screen: RunsScreen) -> list[str]:
    """What is wrong with the drawn page: a text outside the window, wider than itself or outside its card,
    two texts or two cards over each other."""
    window = screen.shown.window
    found: list[str] = []
    texts_seen: list[tuple[str, QRectF, tuple[int, ...], str, QRectF]] = []
    cards: list[tuple[str, QRectF]] = []
    everything = QRectF(-1e6, -1e6, 2e6, 2e6)
    stack: list[tuple[Any, tuple[tuple[int, str], ...], QRectF]] = [
        (window.contentItem(), (), everything)
    ]
    while stack:
        item, chain, clip = stack.pop()
        item = checked(item, "the page")
        if (
            not item.isVisible()
            or item.opacity() == 0
            or item.objectName() == "focusRing"
        ):
            continue
        here = (*chain, (address_of(item), item.objectName()))
        if item.width() <= 0 or item.height() <= 0:
            continue
        rect = rect_of(item)
        below = clip.intersected(rect) if item.clip() else clip
        stack.extend((child, here, below) for child in item.childItems())
        if item.objectName() in PARTS:
            cards.append((item.objectName(), rect))
        text = item.property("text")
        if not (
            isinstance(text, str)
            and text != ""
            and item.property("contentWidth") is not None
        ):
            continue
        name = text[:14]
        if rect.left() < -SLACK or rect.right() > window.width() + SLACK:
            found.append(f"{name!r} outside the window: {rect}")
        if overflows(item):
            found.append(f"{name!r}: the text is wider than its item")
        owner = next(
            (n for _, n in reversed(chain) if n in PARTS),
            "",
        )
        painted = clip.intersected(
            rect
        )  # a scrolled text is cut by its view: what is seen is what counts
        if painted.width() <= 0 or painted.height() <= 0:
            continue  # cut away by a view: not drawn
        texts_seen.append((name, painted, tuple(a for a, _ in here), owner, painted))
        names = {n for _, n in chain}
        if owner == "":
            continue
        if "runPlot" in names or "runLog" in names:
            texts_seen.pop()
    if len(texts_seen) < 25:
        found.append(
            f"only {len(texts_seen)} texts drawn: the page is not what is checked"
        )
    box = {n: [] for n in PARTS}
    for name, rect in cards:
        box[name].append(rect)
    for name, rect, _, owner, _ in texts_seen:
        if owner and not any(
            rect.left() >= card.left() - SLACK
            and rect.right() <= card.right() + SLACK
            and rect.top() >= card.top() - SLACK
            and rect.bottom() <= card.bottom() + SLACK
            for card in box[owner]
        ):
            found.append(f"{name!r} outside its card {owner}: {rect}")
    for i, (first, _, chain_one, _, one) in enumerate(texts_seen):
        for second, _, chain_two, _, two in texts_seen[i + 1 :]:
            if chain_one[-1] in chain_two or chain_two[-1] in chain_one:
                continue
            both = one.intersected(two)
            if both.width() > 2 and both.height() > 2:
                found.append(f"{first!r} and {second!r} overlap: {both}")
    for i, (first, one) in enumerate(cards):
        for second, two in cards[i + 1 :]:
            both = one.intersected(two)
            if both.width() > 2 and both.height() > 2:
                found.append(f"{first} and {second} overlap: {both}")
    return found


def resize(screen: RunsScreen, size: tuple[int, int]) -> None:
    window = screen.shown.window
    window.resize(*size)
    screen.wait(lambda: window.width() == size[0], "the size")
    screen.shown.settle()
    screen.shown.window.grabWindow()  # layouts are polished by the next frame
    screen.shown.settle()


@pytest.mark.parametrize("code", ["en", "it"])
@pytest.mark.parametrize("size", list(SIZES))
def test_long_names_and_labels_overlap_and_clip_nothing_at_every_size_and_language(
    runs_screen: Make, size: str, code: str
) -> None:
    screen = runs_screen(long_runs)
    resize(screen, SIZES[size])
    if code != "en":
        language(screen, code)
    for folder in ("u" * 60, "f" * 60, "d" * 60):
        screen.open_run(folder)
        screen.wait(lambda: screen.present("view.runResult"), "the page")
        if folder == "f" * 60:
            screen.shown.click(screen.visible("view.detailsButton"))
            screen.wait(lambda: screen.present("view.detailsBlock"), "the details")
        screen.shown.settle()
        screen.shown.window.grabWindow()
        screen.shown.settle()
        assert problems(screen) == [], (size, code, folder[:1])
        screen.key(Qt.Key.Key_Escape)
        screen.wait(lambda: not screen.is_opened(), "back to the list")
    assert screen.shown.warnings == []


@pytest.mark.parametrize("size", ["minimum", "1400"])
def test_the_cards_use_the_width_in_two_columns_and_keep_inside_the_body(
    runs_screen: Make, size: str
) -> None:
    screen = runs_screen(long_runs)
    resize(screen, SIZES[size])
    screen.open_run("d" * 60)
    screen.wait(lambda: screen.present("view.runResult"), "the page")
    screen.shown.window.grabWindow()
    body = screen.handle("view.body")
    inside = body.rect_in(screen.handle("view.body"))
    left = screen.handle("view.parametersCard").rect_in(screen.handle("view.body"))
    right = screen.handle("view.plotCard").rect_in(screen.handle("view.body"))
    log = screen.handle("view.logCard").rect_in(screen.handle("view.body"))
    assert left.right() <= right.left()  # two columns, side by side
    assert left.left() >= inside.left() and right.right() <= inside.right() + SLACK
    assert log.right() <= inside.right() + SLACK
    assert right.width() > left.width()  # the plot gets the wider column


def test_a_focused_control_is_always_scrolled_into_the_body_at_the_smallest_size(
    runs_screen: Make,
) -> None:
    screen = runs_screen(long_runs)
    resize(screen, SIZES["minimum"])
    screen.open_run("f" * 60)
    screen.wait(lambda: screen.present("view.runResult"), "the page")
    for _ in range(12):
        screen.key(Qt.Key.Key_Tab)
        if "runBody" not in screen.shown.focus_names():
            continue
        item = checked(screen.shown.focus_item(), "the focus")
        rect = rect_of(item)
        view = rect_of(checked(screen.handle("view.body").item(), "the body"))
        name = screen.focus_name()
        assert rect.top() >= view.top() - 2 or rect.height() > view.height(), name
        assert rect.bottom() <= view.bottom() + 2 or rect.height() > view.height(), name
