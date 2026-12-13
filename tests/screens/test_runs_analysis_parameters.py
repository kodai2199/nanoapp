"""The Parameters card of an opened analysis result reads like an experiment's: the labels the
analysis declares (in the app's language), the values it ran with, and a dash alone for a value
the record has none of (the sample fields of runs of several samples). Settings and the device
fields sit in the groups the analysis form shows.

The record is the one the core writes for `fet-analyses:threshold_voltage` (two samples with
different channel lengths: that field has no single value); the analysis is read from the
checkout's own plugin."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from nanoapp.bridges.base import said
from nanoapp_core.problems import Problem
from nanoapp_core.record import Input
from PySide6.QtCore import QRectF

from tests.bridges_support import until
from tests.harness.items import Handle
from tests.harness.runs import Make, RunsScreen
from tests.runs_support import Rig, make_record_run, stamp

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.runs",
    "tests.runs_support",
)

REF = "fet-analyses:fet_analyses:threshold_voltage"
RECORDED = [
    {"name": "window", "value": 5, "unit": ""},
    {"name": "regime", "value": "auto", "unit": ""},
    {"name": "channel_length", "value": None, "unit": "m"},
    {"name": "channel_width", "value": 0.001, "unit": "m"},
    {"name": "oxide_capacitance", "value": 1e-08, "unit": "F/m2"},
]
LABELS = {
    "en": [
        "Fit window (points)",
        "Regime",
        "Channel length",
        "Channel width",
        "Oxide capacitance",
    ],
    "it": [
        "Finestra del fit (punti)",
        "Regime",
        "Lunghezza del canale",
        "Larghezza del canale",
        "Capacità dell'ossido",
    ],
}


def analysis_run(
    folder: Path,
    inputs: tuple[Path, ...] = (),
    parameters: list[dict[str, Any]] = RECORDED,
) -> Path:
    """A finished analysis result: a sealed run whose record names the analysis and the runs
    (`inputs`, folders beside it) it read."""
    make_record_run(folder, started=stamp(5), name="Threshold voltage", sample="")
    path = folder / "run.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    record["made_by"] = {
        "kind": "analysis",
        "plugin": "fet-analyses",
        "version": "0.1.0",
        "entry": "fet_analyses:threshold_voltage",
        "name": {"en": "Threshold voltage", "it": "Tensione di soglia"},
        "sdk": "0.7.0",
    }
    record["parameters"] = parameters
    if inputs:
        record["source"] = {
            "inputs": [
                Input(_id_of(one), one.name, one.name, {"vg": "vg"}).to_json()
                for one in inputs
            ]
        }
    path.write_text(json.dumps(record), encoding="utf-8")
    return folder


def _id_of(folder: Path) -> str:
    return str(json.loads((folder / "run.json").read_text(encoding="utf-8"))["run"])


def written(project: Path) -> None:
    analysis_run(project / "ana")


def read_two(project: Path, parameters: list[dict[str, Any]] = RECORDED) -> None:
    """An analysis result and the two runs it read."""
    first = make_record_run(project / "in1", started=stamp(1), name="S1", sample="S1")
    second = make_record_run(project / "in2", started=stamp(2), name="S2", sample="S2")
    analysis_run(project / "ana", (first, second), parameters)


def by_name(parameters: Any) -> dict[str, dict[str, Any]]:
    return {str(item["name"]): dict(item) for item in parameters}


def cells(card: Handle) -> list[Handle]:
    """The parameter cells `card` draws now, in order: the loose ones, then each group's."""
    found = card.part("looseFields").all()
    for group in card.part("groupViews").all():
        found += group.part("fields").all()
    return [cell for cell in found if cell.shown()]


def headings(card: Handle) -> list[str]:
    """The group headings `card` draws now, top to bottom."""
    found = [g.part("heading") for g in card.part("groupViews").all() if g.shown()]
    return [str(h.property("text")) for h in found if h.shown()]


def form_cards(screen: RunsScreen) -> list[Handle]:
    """The cards the analysis form draws now: the settings, then one for each sample."""
    found = [
        screen.handle("analyseForm.card"),
        *screen.handle("analyseForm.sampleCards").all(),
    ]
    return [card for card in found if card.shown()]


def form_cells(screen: RunsScreen) -> list[Handle]:
    """Every parameter cell of the analysis form, in order."""
    return [cell for card in form_cards(screen) for cell in cells(card)]


def parts(screen: RunsScreen, name: str) -> list[Handle]:
    """What the opened run's parameters card draws of each cell (`label`, `value`, `unit`),
    cell by cell in order, the ones shown."""
    found = [cell.part(name) for cell in cells(screen.handle("view.parametersCard"))]
    return [part for part in found if part.shown()]


def row_parameters(screen: RunsScreen) -> list[str]:
    """The parameters text each run row of the list shows now, top to bottom."""
    return [
        r.property("parameters")
        for r in screen.row_items()
        if r.property("parametersOn")
    ]


def texts(screen: RunsScreen, name: str) -> list[str]:
    return [str(part.property("text")) for part in parts(screen, name)]


def card(screen: RunsScreen) -> RunsScreen:
    screen.open_run("ana")
    screen.wait(lambda: screen.present("view"), "the run view")
    screen.wait(lambda: screen.present("view.parametersCard"), "the parameters card")
    screen.shown.settle()
    return screen


# --- the bridge --------------------------------------------------------------------------------


def test_an_analysis_result_opens_with_the_declared_labels_and_groups(
    rig: Any,
) -> None:
    project: Rig = rig()
    analysis_run(project.project / "ana")
    project.reload()
    assert project.open(project.project / "ana") == []
    shown = by_name(project.runs.opened["parameters"])
    assert [p["label"] for p in shown.values()] == LABELS["en"]
    assert shown["window"]["group"] == "" and shown["regime"]["group"] == ""
    assert {shown[n]["group"] for n in list(shown)[2:]} == {"Device"}
    assert [g["name"] for g in project.runs.opened["groups"]] == ["Device"]
    assert shown["channel_width"]["text"] == "1 mm"
    # no value: no number, and no unit after a dash
    assert shown["channel_length"]["value"] is None
    assert shown["channel_length"]["text"] == "–"


def test_the_labels_follow_the_apps_language(rig: Any) -> None:
    project: Rig = rig()
    analysis_run(project.project / "ana")
    project.reload()
    assert project.open(project.project / "ana") == []
    project.runs._context.language = "it"
    project.runs.relabel()
    shown = project.runs.opened["parameters"]
    assert [p["label"] for p in shown] == LABELS["it"]


def test_an_experiment_result_keeps_the_names_it_always_had(rig: Any) -> None:
    project: Rig = rig()
    project.real("run", parameters=(("vds", 0.1, "V"),))
    project.reload()
    assert project.open(project.project / "run") == []
    assert "groups" not in project.runs.opened
    assert [p["label"] for p in project.runs.opened["parameters"]] == ["vds"]


DIFFERING = [
    *RECORDED[:2],
    {
        "name": "channel_length",
        "value": None,
        "unit": "m",
        "by_sample": {"S1": 1e-05, "S2": 2e-05},
    },
    *RECORDED[3:],
]


def test_a_field_the_samples_differ_on_names_each_sample_s_value(rig: Any) -> None:
    project: Rig = rig()
    analysis_run(project.project / "ana", parameters=DIFFERING)
    project.reload()
    assert project.open(project.project / "ana") == []
    shown = by_name(project.runs.opened["parameters"])
    assert shown["channel_length"]["value"] is None
    text = shown["channel_length"]["text"]
    assert text.startswith("S1: ") and " \u00b7 S2: " in text
    assert text.count("m") == 2 and "\u2013" not in text  # unit after each, no dash
    assert shown["channel_length"]["shown"] == text
    assert shown["channel_length"]["shownUnit"] == ""
    assert (
        shown["channel_width"]["shown"] == "1"
        and shown["channel_width"]["shownUnit"] == "mm"
    )
    (row,) = project.runs.rows
    listed = {v["name"]: v for v in row["values"]}
    assert listed["channel_length"]["value"] == text
    assert listed["channel_length"]["unit"] == ""


def test_the_filter_finds_a_sample_s_value_of_a_differing_field(rig: Any) -> None:
    project: Rig = rig()
    analysis_run(project.project / "ana", parameters=DIFFERING)
    project.real("run")
    project.reload()
    project.runs.filter = "S2"
    until(lambda: len(project.runs.rows) == 1, what="the filter")
    assert project.runs.rows[0]["kind"] == "analysis"


def test_the_card_reads_each_sample_s_value_of_a_differing_field(
    runs_screen: Make,
) -> None:
    def made(project: Path) -> None:
        read_two(project, DIFFERING)

    screen = card(runs_screen(made))
    shown = texts(screen, "valueLine")
    assert shown[2].startswith("S1: ") and " \u00b7 S2: " in shown[2]
    # the length's unit is in its text: the width's and the capacitance's stand apart
    assert texts(screen, "unit") == ["mm", "nF/m2"]


def test_an_analysis_without_parameters_has_no_parameters_card(
    runs_screen: Make,
) -> None:
    def made(project: Path) -> None:
        read_two(project, [])

    screen = runs_screen(made)
    screen.open_run("ana")
    screen.wait(lambda: screen.present("view"), "the run view")
    screen.wait(lambda: screen.present("view.details"), "the details card")
    screen.shown.settle()
    assert screen.present("view.parametersCard") == []


def test_an_analysis_with_parameters_keeps_its_parameters_card(
    runs_screen: Make,
) -> None:
    screen = card(runs_screen(written))
    assert screen.present("view.parametersCard")


TYPED = [
    {"name": "window", "value": 5, "unit": ""},
    {"name": "channel_width", "value": 1e-05, "unit": "m"},
    {"name": "vds", "value": 0.0002, "unit": "V"},
    {"name": "ratio", "value": 1e-08, "unit": ""},
    {"name": "smooth", "value": True, "unit": ""},
    {"name": "nested", "value": False, "unit": ""},
]


def test_values_are_written_as_typed_values_with_a_prefix_and_every_digit(
    rig: Any,
) -> None:
    project: Rig = rig()
    analysis_run(project.project / "ana", parameters=TYPED)
    project.reload()
    assert project.open(project.project / "ana") == []
    shown = by_name(project.runs.opened["parameters"])
    written = {n: (p["shown"], p["shownUnit"]) for n, p in shown.items()}
    assert written["window"] == ("5", "")
    assert written["channel_width"] == ("10", "\u00b5m")
    assert written["vds"] == ("0.0002", "V")  # volts stay plain
    assert written["ratio"] == ("0.00000001", "")  # never 1e-08 beside 0.00001
    assert shown["smooth"]["boolean"] is True and shown["nested"]["boolean"] is True
    (row,) = project.runs.rows
    listed = {v["name"]: (v["value"], v["unit"]) for v in row["values"]}
    assert listed["channel_width"] == ("10", "\u00b5m")
    assert listed["ratio"] == ("0.00000001", "")
    assert "boolean" not in shown["window"]


def test_the_card_writes_booleans_as_yes_and_no_in_the_apps_language(
    runs_screen: Make,
) -> None:
    def made(project: Path) -> None:
        read_two(project, TYPED)

    screen = runs_screen(made)
    assert screen.shown.bridges.language.setLanguage("it")
    screen = card(screen)
    shown = texts(screen, "valueLine")
    assert shown[3:5] == ["s\u00ec", "no"]
    assert "true" not in shown and "false" not in shown
    assert texts(screen, "unit") == ["V", "\u00b5m"]


def test_the_card_writes_booleans_as_yes_and_no_in_english(
    runs_screen: Make,
) -> None:
    def made(project: Path) -> None:
        read_two(project, TYPED)

    shown = texts(card(runs_screen(made)), "valueLine")
    assert shown == ["5", "0.0002", "0.00000001", "yes", "no", "10"]


def test_the_list_row_writes_the_values_the_same_way(runs_screen: Make) -> None:
    def made(project: Path) -> None:
        read_two(project, TYPED)

    screen = runs_screen(made)
    text = " ".join(row_parameters(screen))
    assert "10 \u00b5m" in text and "0.0002 V" in text and "0.00000001" in text
    assert "yes" in text and "true" not in text and "e-0" not in text


# --- the screen ----------------------------------------------------------------------------------


def test_the_card_reads_the_labels_values_and_groups_in_english(
    runs_screen: Make,
) -> None:
    screen = card(runs_screen(written))
    assert texts(screen, "label") == LABELS["en"]
    assert texts(screen, "valueLine") == ["5", "Auto", "–", "1", "10"]
    assert texts(screen, "unit") == ["mm", "nF/m2"]
    assert headings(screen.handle("view.parametersCard")) == ["Device"]
    assert "undefined" not in " ".join(texts(screen, "valueLine"))


def test_the_card_reads_the_labels_in_italian(runs_screen: Make) -> None:
    screen = runs_screen(written)
    assert screen.shown.bridges.language.setLanguage("it")
    screen = card(screen)
    assert texts(screen, "label") == LABELS["it"]
    assert texts(screen, "valueLine")[2] == "–"
    assert headings(screen.handle("view.parametersCard")) == ["Dispositivo"]
    assert "undefined" not in " ".join(texts(screen, "valueLine"))


# --- Use these parameters on an analysis result ---------------------------------------------------


def test_using_an_analysis_result_asks_for_the_form_of_its_analysis(rig: Any) -> None:
    project: Rig = rig()
    read_two(project.project)
    project.reload()
    asked: list[tuple] = []
    refused: list[tuple] = []
    wanted: list[tuple] = []
    project.runs.analysisWanted.connect(lambda *a: asked.append(a))
    project.runs.refusedProblem.connect(lambda *a: refused.append(a))
    project.runs.parametersWanted.connect(lambda *a: wanted.append(a))
    project.runs.useParameters(str(project.project / "ana"))
    until(lambda: asked or refused, what="the form")
    assert refused == [] and wanted == []
    ((ref, folders, values),) = asked
    assert ref == REF
    assert folders == [str(project.project / "in1"), str(project.project / "in2")]
    assert values["window"] == 5 and values["regime"] == "auto"
    assert values["channel_length"] is None


def test_using_an_analysis_result_whose_input_is_gone_says_so(rig: Any) -> None:
    project: Rig = rig()
    read_two(project.project)
    shutil.rmtree(project.project / "in2")
    project.reload()
    asked: list[tuple] = []
    refused: list[tuple] = []
    project.runs.analysisWanted.connect(lambda *a: asked.append(a))
    project.runs.refusedProblem.connect(lambda *a: refused.append(a))
    project.runs.useParameters(str(project.project / "ana"))
    until(lambda: refused, what="the refusal")
    assert asked == []
    assert refused[0][0] == "useParameters" and refused[0][1]["code"] == "no-inputs"


def test_the_button_opens_the_analyse_form_with_the_parameters(
    runs_screen: Make,
) -> None:
    screen = card(
        runs_screen(read_two),
    )
    button = screen.visible("view.useButton")
    assert button.property("enabled") is True
    screen.shown.click(button)
    form = screen.handle("analyseForm")
    screen.wait(lambda: form.property("opened"), "the form")
    assert form.property("runIds") == [
        str(screen.project / "in1"),
        str(screen.project / "in2"),
    ]
    values = form.property("values").toVariant()
    assert values["window"] == "5" and values["regime"] == "auto"


def test_the_button_is_off_with_a_reason_when_an_input_is_gone(
    runs_screen: Make,
) -> None:
    def gone(project: Path) -> None:
        read_two(project)
        shutil.rmtree(project / "in2")

    screen = card(runs_screen(gone))
    assert screen.visible("view.useButton").property("enabled") is False
    assert [str(h.property("text")) for h in screen.present("view.useReason")] == [
        "A run it read is gone"
    ]


def test_a_refused_use_of_parameters_is_never_silent(runs_screen: Make) -> None:
    screen = runs_screen(written)
    screen.shown.bridges.run.refusedProblem.emit(
        "useParameters", said(Problem("not-found", {"name": "x:y"}))
    )
    screen.wait(lambda: screen.present("messageBox"), "the refusal")
    assert "use the parameters" in screen.visible("messageBox").property("text")
    assert screen.visible("messageBox").property("tone") == "error"


def test_an_analysis_whose_runs_are_gone_says_so_from_the_list(
    runs_screen: Make,
) -> None:
    screen = runs_screen(written)
    screen.runs.useParameters(str(screen.project / "ana"))
    screen.wait(lambda: screen.present("messageBox"), "the refusal")
    assert "A run it read is gone" in screen.visible("messageBox").property("text")


# --- the list ------------------------------------------------------------------------------------


def test_the_list_row_of_an_analysis_uses_the_declared_labels(rig: Any) -> None:
    project: Rig = rig()
    analysis_run(project.project / "ana")
    project.reload()
    (row,) = project.runs.rows
    assert row["parameters"] == "Fit window (points) = 5, Regime = Auto"
    assert [v["label"] for v in row["values"]][:2] == ["Fit window (points)", "Regime"]
    project.runs._context.language = "it"
    project.runs.relabel()
    project.reload()
    (row,) = project.runs.rows
    assert row["parameters"] == "Finestra del fit (punti) = 5, Regime = Automatico"


def test_the_filter_finds_an_analysis_by_a_declared_label(rig: Any) -> None:
    project: Rig = rig()
    analysis_run(project.project / "ana")
    project.real("run")
    project.reload()
    project.runs.filter = "Fit window"
    until(lambda: len(project.runs.rows) == 1, what="the filter")
    assert project.runs.rows[0]["kind"] == "analysis"


def test_an_analysis_result_of_another_project_is_not_blocked_in_the_menu(
    rig: Any,
) -> None:
    project: Rig = rig()
    there = analysis_run(project.project.parent / "wafer-b" / "ana")
    project.reload()
    project.runs.scope = "all"
    project.settle()
    assert project.runs.useBlocked(str(there)) is False


THREE = [
    *RECORDED[:2],
    {
        "name": "channel_length",
        "value": None,
        "unit": "m",
        "by_sample": {"S1": 1e-05, "S2": 5e-05, "S3": 0.0001},
    },
    *RECORDED[3:],
]


@pytest.mark.parametrize("code", ["en", "it"])
def test_the_card_shows_every_sample_s_value_in_full_at_the_smallest_window(
    runs_screen: Make, code: str
) -> None:
    def made(project: Path) -> None:
        read_two(project, THREE)

    screen = runs_screen(made)
    assert screen.shown.bridges.language.setLanguage(code)
    window = screen.shown.window
    window.resize(960, 600)
    screen.shown.wait_until(lambda: window.width() == 960, "the minimum width")
    screen = card(screen)
    value = next(
        v for v in parts(screen, "valueLine") if "S3" in str(v.property("text"))
    )
    text = str(value.property("text"))
    assert text.count("\u00b5m") == 3
    assert value.property("truncated") is not True
    assert value.property("contentWidth") <= value.property("width") + 1
    assert value.property("contentHeight") <= value.property("height") + 1
    frame = screen.handle("view.parametersCard").item()
    box = QRectF(
        value.item().mapRectToScene(
            QRectF(0, 0, value.property("width"), value.property("height"))
        )
    )
    outer = frame.mapRectToScene(QRectF(0, 0, frame.width(), frame.height()))
    assert outer.contains(box)


NEWEST_FIRST = [
    *RECORDED[:2],
    {
        "name": "channel_length",
        "value": None,
        "unit": "m",
        "by_sample": {"S10": 3e-05, "S2": 2e-05, "S1": 1e-05},
    },
    *RECORDED[3:],
]


def test_each_sample_s_value_comes_in_sample_order_on_the_card_and_the_row(
    rig: Any,
) -> None:
    project: Rig = rig()
    analysis_run(project.project / "ana", parameters=NEWEST_FIRST)
    project.reload()
    assert project.open(project.project / "ana") == []
    want = "S1: 10 \u00b5m \u00b7 S2: 20 \u00b5m \u00b7 S10: 30 \u00b5m"
    shown = by_name(project.runs.opened["parameters"])
    assert shown["channel_length"]["text"] == want
    assert shown["channel_length"]["shown"] == want
    (row,) = project.runs.rows
    listed = {v["name"]: v for v in row["values"]}
    assert listed["channel_length"]["value"] == want
