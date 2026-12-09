"""The Parameters card of an opened analysis result reads like an experiment's: the labels the
analysis declares (in the app's language), the values it ran with, and a dash alone for a value
the record has none of (the sample fields of runs of several samples). Settings and the device
fields sit in the groups the analysis form shows.

The record is the one the core writes for `fet-analyses:threshold_voltage` (two samples with
different channel lengths: that field has no single value); the analysis is read from the
checkout's own plugin."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from tests.runs_screen_support import Make, RunsScreen
from tests.runs_support import Rig, make_record_run, stamp

pytest_plugins = (
    "tests.bridges_support",
    "tests.bench_screen_support",
    "tests.runs_screen_support",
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


def analysis_run(folder: Path) -> Path:
    """A finished analysis result: a sealed run whose record names the analysis."""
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
    record["parameters"] = RECORDED
    path.write_text(json.dumps(record), encoding="utf-8")
    return folder


def written(project: Path) -> None:
    analysis_run(project / "ana")


def by_name(parameters: Any) -> dict[str, dict[str, Any]]:
    return {str(item["name"]): dict(item) for item in parameters}


def texts(screen: RunsScreen, name: str) -> list[str]:
    return [str(item.property("text")) for item in screen.items(name)]


def card(screen: RunsScreen) -> RunsScreen:
    screen.open_run("ana")
    screen.wait(lambda: screen.items("runView"), "the run view")
    screen.wait(lambda: screen.items("runParametersCard"), "the parameters card")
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
    assert shown["channel_width"]["text"] == "0.001 m"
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


# --- the screen ----------------------------------------------------------------------------------


def test_the_card_reads_the_labels_values_and_groups_in_english(
    runs_screen: Make,
) -> None:
    screen = card(runs_screen(written))
    assert texts(screen, "parameterLabel") == LABELS["en"]
    assert texts(screen, "parameterValue") == ["5", "auto", "–", "0.001", "1e-8"]
    assert texts(screen, "parameterUnit") == ["m", "F/m2"]
    assert texts(screen, "groupHeading") == ["Device"]
    assert "undefined" not in " ".join(texts(screen, "parameterValue"))


def test_the_card_reads_the_labels_in_italian(runs_screen: Make) -> None:
    screen = runs_screen(written)
    assert screen.shown.bridges.language.setLanguage("it")
    screen = card(screen)
    assert texts(screen, "parameterLabel") == LABELS["it"]
    assert texts(screen, "parameterValue")[2] == "–"
    assert "undefined" not in " ".join(texts(screen, "parameterValue"))
