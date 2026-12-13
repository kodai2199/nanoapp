"""A recorded choice reads as its declared label in the app's language, wherever a run's
parameters are shown: the opened card, the Runs row and the filter; a value with no label shows as
recorded, and a change of language words it again."""

from __future__ import annotations

from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

from nanoapp_sdk.spec import ParamSpec
import pytest

from tests.runs_support import runs_module
from nanoapp.bridges.experiments import _last_map
from tests.bridges_support import until
from tests.runs_support import Rig
from tests.screens.test_runs_analysis_parameters import RECORDED, analysis_run, by_name

pytest_plugins = (
    "tests.bridges_support",
    "tests.runs_support",
)

REGIME = {
    "auto": {"en": "Auto", "it": "Automatico"},
    "linear": {"en": "Linear", "it": "Lineare"},
}
SPEC = ParamSpec("regime", "str", choices=("auto", "linear"), choice_labels=REGIME)


def with_regime(value: str) -> list[dict[str, Any]]:
    return [dict(p, value=value) if p["name"] == "regime" else p for p in RECORDED]


def speak(rig: Rig, code: str) -> None:
    rig.runs._context.language = code
    rig.runs.relabel()


def values_of(rig: Rig) -> dict[str, str]:
    (row,) = rig.runs.rows
    return {v["name"]: v["value"] for v in row["values"]}


def test_the_card_words_a_choice_and_follows_the_language(
    rig: Callable[..., Rig],
) -> None:
    project = rig()
    analysis_run(project.project / "ana")
    project.reload()
    assert project.open(project.project / "ana") == []
    regime = by_name(project.runs.opened["parameters"])["regime"]
    assert (regime["shown"], regime["text"], regime["value"]) == (
        "Auto",
        "Auto",
        "auto",
    )
    speak(project, "it")
    regime = by_name(project.runs.opened["parameters"])["regime"]
    assert (regime["shown"], regime["text"], regime["value"]) == (
        "Automatico",
        "Automatico",
        "auto",
    )


def test_the_row_words_a_choice_and_follows_the_language(
    rig: Callable[..., Rig],
) -> None:
    project = rig()
    analysis_run(project.project / "ana")
    project.reload()
    assert values_of(project)["regime"] == "Auto"
    assert "Regime = Auto" in project.runs.rows[0]["parameters"]
    speak(project, "it")
    assert values_of(project)["regime"] == "Automatico"
    assert "Regime = Automatico" in project.runs.rows[0]["parameters"]


def test_a_value_with_no_label_shows_as_recorded(rig: Callable[..., Rig]) -> None:
    project = rig()
    analysis_run(project.project / "ana", parameters=with_regime("cubic"))
    project.reload()
    assert values_of(project)["regime"] == "cubic"
    assert project.open(project.project / "ana") == []
    assert by_name(project.runs.opened["parameters"])["regime"]["shown"] == "cubic"


def test_the_filter_finds_a_choice_by_its_label_in_either_language(
    rig: Callable[..., Rig],
) -> None:
    project = rig()
    analysis_run(project.project / "ana", parameters=with_regime("linear"))
    project.reload()
    for word in ("Lineare", "linear", "Linear"):
        project.runs.filter = word
        until(lambda: len(project.runs.rows) == 1, what=f"the filter {word}")


def test_an_experiment_run_words_its_choice_too(
    rig: Callable[..., Rig], monkeypatch: pytest.MonkeyPatch
) -> None:
    project = rig()
    project.real("run", parameters=(("regime", "linear", ""),))
    monkeypatch.setattr(runs_module, "declared_parameters", lambda *_: [SPEC])
    monkeypatch.setattr(
        runs_module,
        "_entry_specs",
        lambda _folders: [("experiment", "Transfer curve", [SPEC])],
    )
    project.reload()
    assert values_of(project)["regime"] == "Linear"
    assert project.open(project.project / "run") == []
    assert by_name(project.runs.opened["parameters"])["regime"]["shown"] == "Linear"
    speak(project, "it")
    assert values_of(project)["regime"] == "Lineare"
    assert by_name(project.runs.opened["parameters"])["regime"]["shown"] == "Lineare"


def test_the_last_values_of_an_experiment_word_a_choice() -> None:
    offer: Any = SimpleNamespace(parameters=[SPEC])
    last = {"parameters": {"regime": "linear"}, "sample": "S1"}
    assert _last_map(offer, last, "it")["values"][0]["value"] == "Lineare"
    assert _last_map(offer, last, "en")["values"][0]["value"] == "Linear"
    last = {"parameters": {"regime": "cubic"}, "sample": "S1"}
    assert _last_map(offer, last, "it")["values"][0]["value"] == "cubic"
