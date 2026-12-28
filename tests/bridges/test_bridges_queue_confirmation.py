"""Queue bridge, M6.4 step 6c: confirmation lines, role rows, confirm refusals, busy, series
over a role's setting, and the edit round trip."""

from __future__ import annotations

import threading
from typing import Any

import pytest
from tools.fakes import run as run_fake
from nanoapp_core.formcheck import Pick
from nanoapp_core.runcontrol import Request
from nanoapp_core.errors import RunRefused
from nanoapp_sdk.problem import Problem
from nanoapp_sdk.spec import ExperimentSpec
from nanoapp.bridges.base import said

from tests.bridges_support import until
from tests.queue_support import QueueSet, ready
from tools.fakes.run import FORM_REF, make_entry
from tools.fakes.run import make_offer
from tests.bridges.test_bridges_queue import dones, refusals

pytest_plugins = ("tests.bridges_support", "tests.run_support", "tests.queue_support")


def _shown(qs: QueueSet, count: int = 1) -> None:
    until(lambda: len(qs.queue.entries) == count, what="the view")


# Confirmation lines.


def test_an_entry_carries_its_confirmation_lines_in_the_apps_language(
    queue_set: QueueSet,
) -> None:
    ready(queue_set)
    lines = (
        "Heats the sample.",
        {"en": "Check the cable.", "it": "Controlla il cavo."},
    )
    queue_set.fake.show(entries=(make_entry(1, confirmation=lines), make_entry(2)))
    _shown(queue_set, 2)
    first, second = queue_set.queue.entries
    assert first["confirmation"] == ["Heats the sample.", "Check the cable."]
    assert second["confirmation"] == []
    queue_set.rs.base.context.language = "it"
    queue_set.queue.relabel()
    until(
        lambda: queue_set.queue.entries[0]["confirmation"][1] == "Controlla il cavo.",
        what="the Italian line",
    )
    queue_set.rs.base.context.language = "en"


# Differs rows.


def test_every_differs_row_has_a_kind_and_roles_say_their_channels(
    queue_set: QueueSet,
) -> None:
    ready(queue_set)
    differs = (
        ("vds", 0.1, "V"),
        ("gate", ("k1:a", "k1:b"), None),  # a role of the experiment: its channels
        ("drain", None, None),  # a role left to the instruments' channels
        ("gate[0].level", 1.5, "V"),
        ("drain.range", 3, None),
        ("gate[1].at_end", "zero", None),
    )
    queue_set.fake.paint(entries=(make_entry(1, differs=differs),))
    _shown(queue_set)
    rows = {row["name"]: row for row in queue_set.queue.entries[0]["differs"]}
    assert [r["kind"] for r in rows.values()] == [
        "parameter",
        "role",
        "role",
        "setting",
        "setting",
        "atEnd",
    ]
    assert rows["gate"]["value"] == ["k1:a", "k1:b"]
    assert rows["gate"]["text"] == "k1:a, k1:b"
    assert rows["drain"]["value"] is None and rows["drain"]["text"] == ""
    assert (rows["gate[0].level"]["value"], rows["gate[0].level"]["unit"]) == (1.5, "V")
    assert rows["gate[0].level"]["text"] == "1.5"
    assert (
        rows["gate[0].level"]["role"],
        rows["gate[0].level"]["index"],
        rows["gate[0].level"]["setting"],
    ) == ("gate", 0, "level")
    assert (rows["drain.range"]["role"], rows["drain.range"]["index"]) == (
        "drain",
        None,
    )
    assert rows["gate[1].at_end"]["value"] == "zero"
    assert (rows["gate[1].at_end"]["role"], rows["gate[1].at_end"]["index"]) == (
        "gate",
        1,
    )


GATE_SPEC = ExperimentSpec.from_data(
    {
        "entry": "m:gate",
        "name": "Gate",
        "roles": [
            {
                "name": "gate",
                "kind": "SourceMeter",
                "methods": [],
                "label": {"en": "Gate source", "it": "Sorgente gate"},
                "settings": [
                    {
                        "name": "level",
                        "type": "float",
                        "unit": "V",
                        "label": {"en": "Level", "it": "Livello"},
                    }
                ],
            }
        ],
    }
)

GATE_DIFFERS = (("gate", ("k1:a",), None), ("gate[0].level", 2.0, "V"))


def _declare(qs: QueueSet, *offers: Any) -> None:
    """The control offers `offers`; `FORM_REF` declares a gate role with a setting."""

    def setup(control: Any) -> None:
        control.offer_list = list(offers)
        control.specs[FORM_REF] = GATE_SPEC

    qs.rs.controls.setup = setup


def _gate_labels(qs: QueueSet) -> tuple[str, str, str]:
    role, setting = qs.queue.entries[0]["differs"]
    return role["label"], setting["label"], setting["roleLabel"]


def test_an_entry_of_another_experiment_than_the_open_form_has_its_own_labels(
    queue_set: QueueSet,
) -> None:
    _declare(queue_set, make_offer(), run_fake.lockin_offer())
    ready(queue_set, run_fake.LOCKIN)
    assert queue_set.rs.run.experiment["ref"] == run_fake.LOCKIN
    queue_set.fake.paint(entries=(make_entry(1, differs=GATE_DIFFERS),))
    _shown(queue_set)
    assert _gate_labels(queue_set) == ("Gate source", "Level", "Gate source")


def test_an_entry_has_its_labels_with_no_form_open_and_in_the_apps_language(
    queue_set: QueueSet,
) -> None:
    _declare(queue_set, make_offer())
    ready(queue_set, None)
    assert queue_set.rs.run.experiment.get("ref") is None
    queue_set.fake.paint(entries=(make_entry(1, differs=GATE_DIFFERS),))
    _shown(queue_set)
    assert _gate_labels(queue_set) == ("Gate source", "Level", "Gate source")
    queue_set.rs.base.context.language = "it"
    queue_set.queue.relabel()
    until(
        lambda: (
            _gate_labels(queue_set) == ("Sorgente gate", "Livello", "Sorgente gate")
        ),
        what="the Italian labels",
    )
    queue_set.rs.base.context.language = "en"


# Refusals by the confirmation.


@pytest.mark.parametrize(
    ("action", "problems", "code", "facts"),
    [
        (
            "add",
            {"": Problem("confirm-failed", {"detail": "boom"})},
            "confirm-failed",
            {"detail": "boom"},
        ),
        (
            "addSeries",
            {"": Problem("confirm-error", {"kind": "ValueError", "text": "bad"})},
            "confirm-error",
            {"kind": "ValueError", "text": "bad"},
        ),
        (
            "addSeries",
            {
                "gate[0]": Problem(
                    "confirm-problem", {"lines": ["too hot", "too cold"]}
                ),
                "": Problem("confirm-problem", {"lines": ["no"]}),
            },
            "confirm-problem",
            {"lines": ["too hot", "too cold", "no"]},
        ),
    ],
)
def test_a_refusal_by_the_summary_reaches_qml_with_its_code_and_facts(
    queue_set: QueueSet,
    action: str,
    problems: dict[str, Problem],
    code: str,
    facts: object,
) -> None:
    ready(queue_set)
    queue_set.fake.refuse["add" if action == "add" else "add_series"] = RunRefused(
        "x", problems=problems
    )
    seen = refusals(queue_set.queue)
    if action == "add":
        queue_set.queue.add()
    else:
        queue_set.queue.addSeries("vds", "1:2:1", False)
    until(lambda: seen, what="the refusal")
    assert seen == [(action, code, facts)]
    assert queue_set.queue.waiting == 0


# Adding is slow: off the GUI thread, with busy.


def test_add_and_add_series_run_off_the_gui_thread_with_busy(
    queue_set: QueueSet,
) -> None:
    ready(queue_set)
    q = queue_set.queue
    gate = threading.Event()
    queue_set.fake.gate = gate
    busy: list[bool] = []
    q.busyChanged.connect(lambda: busy.append(q.busy))
    seen = dones(q)
    assert q.busy is False
    q.add()
    assert q.busy is True
    until(lambda: queue_set.fake.called("add"), what="the add")
    assert queue_set.fake.threads["add"] != threading.main_thread().name
    q.addSeries("vds", "0.1:0.3:0.1", False)  # waits its turn
    assert q.busy is True
    gate.set()
    until(lambda: len(seen) == 2, what="both done")
    until(lambda: not q.busy, what="not busy")
    assert busy == [True, False]
    assert [a for a, _ in seen] == ["add", "addSeries"]
    assert queue_set.fake.threads["add_series"] != threading.main_thread().name


# Series targets.


def _field(name: str, kind: str, unit: str = "") -> dict:
    return {"name": name, "label": name.capitalize(), "kind": kind, "unit": unit}


def _form_with_roles() -> tuple[dict, dict, set]:
    def role(name: str, shape: str, *settings: dict) -> dict:
        return {
            "name": name,
            "label": name.capitalize(),
            "shape": shape,
            "settings": list(settings),
        }

    experiment: dict[str, Any] = {
        "ref": FORM_REF,
        "parameters": [
            _field("vds", "number", "V"),
            _field("n", "integer"),
            _field("mode", "choice"),
            _field("fast", "switch"),
            _field("wait", "number", "s"),
        ],
        "roles": [
            role(
                "sources",
                "list",
                _field("value", "number", "V"),
                _field("use", "choice"),
                _field("points", "integer"),
            ),
            role("meter", "optional", _field("range", "number", "A")),
            role("bath", "one"),
        ],
    }
    pick = {"settings": {}, "atEnd": None}
    picks = {
        "sources": [
            {"channel": "k:a", **pick, "settings": {"value": 1.0}},
            {"channel": "k:b", **pick, "settings": {"value": 2.0}},
        ],
        "meter": [],
        "bath": [{"channel": "t:1", **pick}],
    }
    return experiment, picks, {"wait", "sources[1].points"}


def test_series_targets_are_the_numeric_fields_the_form_shows(
    queue_set: QueueSet,
) -> None:
    ready(queue_set)
    queue_set.queue._form = _form_with_roles
    targets = queue_set.queue.seriesTargets
    assert [t["target"] for t in targets] == [
        "vds",
        "n",
        "sources[0].value",
        "sources[0].points",
        "sources[1].value",
    ]
    assert targets[0] == {
        "target": "vds",
        "label": "Vds",
        "unit": "V",
        "role": "",
        "roleLabel": "",
        "index": None,
    }
    assert (targets[2]["label"], targets[2]["unit"]) == ("Value", "V")
    assert (targets[2]["role"], targets[2]["roleLabel"], targets[2]["index"]) == (
        "sources",
        "Sources",
        0,
    )
    assert targets[4]["index"] == 1


def test_a_series_over_a_roles_setting_is_previewed_and_added(
    queue_set: QueueSet,
) -> None:
    ready(queue_set)
    request = Request(
        FORM_REF,
        {"vds": "0.1"},
        "r",
        "",
        "",
        roles={"sources": (Pick("k:a", {"value": 1.0}), Pick("k:b", {"value": 2.0}))},
    )
    queue_set.rs.run.present_request = lambda: request
    queue_set.rs.run.run_request = lambda: request  # added as it was previewed
    queue_set.fake.say["series_values"] = ((1.0, 1.5, 2.0), None)
    preview = queue_set.queue.seriesPreview("sources[0].value", "1:2:0.5")
    assert preview == {"count": 3, "values": ["1", "1.5", "2"], "problem": {}}
    assert queue_set.fake.called("series_values") == [
        (request, "sources[0].value", "1:2:0.5", None)
    ]
    seen = dones(queue_set.queue)
    three = tuple(make_entry(i) for i in (1, 2, 3))
    queue_set.fake.say["add_series"] = three  # no such role in the offer
    queue_set.queue.addSeries("sources[0].value", "1:2:0.5", True)
    until(lambda: seen, what="the series")
    assert seen == [("addSeries", 3)]
    assert queue_set.fake.called("add_series") == [
        (request, "sources[0].value", "1:2:0.5", True, None)
    ]


# Edit.


def test_a_queued_file_parameter_shows_its_name_and_carries_no_bytes() -> None:
    from nanoapp.bridges.queue import _row

    file = {"name": "a.csv", "data": b"x" * 2_000_000, "sha256": "ab"}
    row = _row("table", file, None, {}, set(), {}, "en")
    assert row["text"] == "a.csv"
    assert row["value"] == {"name": "a.csv", "sha256": "ab"}
    assert row["kind"] == "parameter"
    other = _row("gain", {"data": 1}, "V", {}, set(), {}, "en")
    assert other["value"] == {"data": 1}


@pytest.mark.parametrize(
    ("problem", "changed"),
    [
        (
            Problem("confirm-changed", {"shown": ["old"], "now": ["new", "lines"]}),
            [["old"], ["new", "lines"]],
        ),
        (Problem("confirm-error", {"kind": "ValueError", "text": "bad"}), None),
        (Problem("confirm-failed", {"detail": "it broke"}), None),
        (Problem("confirm-problem", {"lines": ["too hot"]}), None),
    ],
)
def test_an_entry_refused_at_its_turn_for_its_summary_holds_with_the_problem(
    queue_set: QueueSet, problem: Problem, changed: list | None
) -> None:
    ready(queue_set)
    queue_set.fake.show(
        entries=(make_entry(1),),
        on=False,
        held=Problem(
            "held-refused",
            {"blockers": [], "problems": {"": problem.to_json()}},
        ),
    )
    until(lambda: queue_set.queue.held, what="the hold")
    held = queue_set.queue.held
    assert held["refusal"] == said(problem)
    assert held.get("changed") == changed
    assert held["problems"] == {} and held["blockers"] == []
