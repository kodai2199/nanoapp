"""Queue bridge, M6.4 step 6c: confirmation lines, role rows, confirm refusals, busy, series
over a role's setting, and the edit round trip."""

from __future__ import annotations

import dataclasses
import threading
from typing import Any

import pytest
from tools.fakes import run as run_fake
from nanoapp_core.formcheck import Pick
from nanoapp_core.runcontrol import Request
from nanoapp_core.errors import RunRefused
from nanoapp_sdk.problem import Problem
from nanoapp_sdk.tooling.manifest import ExperimentSpec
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


def test_a_confirmation_line_keeps_a_number_and_its_unit_together(
    queue_set: QueueSet,
) -> None:
    ready(queue_set)
    lines = (
        "Drain 0.2 V, gate swept from -1 V to 2 V",
        {"en": "81 points, about 1 min", "it": "81 punti, circa 1 min"},
    )
    queue_set.fake.show(entries=(make_entry(1, confirmation=lines),))
    _shown(queue_set, 1)
    first = queue_set.queue.entries[0]["confirmation"]
    assert first == [
        "Drain 0.2\u00a0V, gate swept from -1\u00a0V to 2\u00a0V",
        "81 points, about 1\u00a0min",
    ]


def test_a_hold_has_no_confirmation(queue_set: QueueSet) -> None:
    from tools.fakes.run import make_hold

    ready(queue_set)
    queue_set.fake.show(entries=(make_hold(9), make_entry(1)))
    _shown(queue_set, 2)
    assert queue_set.queue.entries[0]["confirmation"] == []


# Differs rows.


def test_every_differs_row_has_a_kind_and_roles_say_their_channels(
    queue_set: QueueSet,
) -> None:
    ready(queue_set)
    differs = (
        ("vds", 0.1, "V"),
        ("gate", ("k1:a", "k1:b"), None),  # a role of the experiment: its channels
        ("drain", None, None),  # a role left to the bench's channels
        ("gate[0].level", 1.5, "V"),
        ("drain.range", 3, None),
        ("gate[1].at_end", "zero", None),
    )
    queue_set.fake.show(entries=(make_entry(1, differs=differs),))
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


def test_a_single_roles_channel_reads_as_a_list_of_one(queue_set: QueueSet) -> None:
    ready(queue_set)
    queue_set.fake.show(entries=(make_entry(1, differs=(("drain", "k1:a", None),)),))
    _shown(queue_set)
    row = queue_set.queue.entries[0]["differs"][0]
    assert (row["kind"], row["value"], row["text"]) == ("role", ["k1:a"], "k1:a")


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


def test_role_and_setting_rows_take_their_labels_from_the_entrys_declaration(
    queue_set: QueueSet,
) -> None:
    _declare(queue_set, make_offer())
    ready(queue_set)
    queue_set.fake.show(entries=(make_entry(1, differs=GATE_DIFFERS),))
    _shown(queue_set)
    assert _gate_labels(queue_set) == ("Gate source", "Level", "Gate source")


def test_an_entry_of_another_experiment_than_the_open_form_has_its_own_labels(
    queue_set: QueueSet,
) -> None:
    _declare(queue_set, make_offer(), run_fake.lockin_offer())
    ready(queue_set, run_fake.LOCKIN)
    assert queue_set.rs.run.experiment["ref"] == run_fake.LOCKIN
    queue_set.fake.show(entries=(make_entry(1, differs=GATE_DIFFERS),))
    _shown(queue_set)
    assert _gate_labels(queue_set) == ("Gate source", "Level", "Gate source")


def test_an_entry_has_its_labels_with_no_form_open_and_in_the_apps_language(
    queue_set: QueueSet,
) -> None:
    _declare(queue_set, make_offer())
    ready(queue_set, None)
    assert queue_set.rs.run.experiment.get("ref") is None
    queue_set.fake.show(entries=(make_entry(1, differs=GATE_DIFFERS),))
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


def test_a_choice_in_a_row_reads_as_its_label(queue_set: QueueSet) -> None:
    mode = {
        "name": "mode",
        "type": "str",
        "choices": ["a", "b"],
        "choice_labels": {"b": {"en": "Bee", "it": "Ape"}},
        "default": "a",
    }
    kind = {
        "name": "kind",
        "type": "str",
        "choices": ["dc", "ac"],
        "choice_labels": {"ac": {"en": "Alternating", "it": "Alternata"}},
        "default": "dc",
    }
    spec = dataclasses.replace(
        GATE_SPEC,
        roles=(dataclasses.replace(GATE_SPEC.roles[0], settings=(kind,)),),
    )

    def setup(control: Any) -> None:
        control.offer_list = [make_offer(parameters=(mode,))]
        control.specs[FORM_REF] = spec

    queue_set.rs.controls.setup = setup
    ready(queue_set)
    differs = (("mode", "b", None), ("mode", "a", None), ("gate[0].kind", "ac", None))
    queue_set.fake.show(entries=(make_entry(1, differs=differs),))
    _shown(queue_set)
    rows = queue_set.queue.entries[0]["differs"]
    assert [r["text"] for r in rows] == ["Bee", "a", "Alternating"]
    assert [r["value"] for r in rows] == ["b", "a", "ac"]  # the value stays the value
    queue_set.rs.base.context.language = "it"
    queue_set.queue.relabel()
    until(
        lambda: queue_set.queue.entries[0]["differs"][0]["text"] == "Ape",
        what="the Italian label",
    )
    assert queue_set.queue.entries[0]["differs"][2]["text"] == "Alternata"
    queue_set.rs.base.context.language = "en"


# Refusals by the confirmation.


@pytest.mark.parametrize("action", ["add", "addSeries"])
@pytest.mark.parametrize(
    ("problems", "code", "facts"),
    [
        (
            {"": Problem("confirm-failed", {"detail": "boom"})},
            "confirm-failed",
            {"detail": "boom"},
        ),
        (
            {"": Problem("confirm-error", {"kind": "ValueError", "text": "bad"})},
            "confirm-error",
            {"kind": "ValueError", "text": "bad"},
        ),
        (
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


def test_a_confirm_problem_on_the_series_target_keeps_its_confirm_code(
    queue_set: QueueSet,
) -> None:
    ready(queue_set)
    queue_set.fake.refuse["add_series"] = RunRefused(
        "x", problems={"vds": Problem("confirm-problem", {"lines": ["no"]})}
    )
    seen = refusals(queue_set.queue)
    queue_set.queue.addSeries("vds", "1:2:1", False)
    until(lambda: seen, what="the refusal")
    assert seen == [("addSeries", "confirm-problem", {"lines": ["no"]})]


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
    q.addSeries("vds", "1:3:1", False)  # waits its turn
    assert q.busy is True
    gate.set()
    until(lambda: len(seen) == 2, what="both done")
    until(lambda: not q.busy, what="not busy")
    assert busy == [True, False]
    assert [a for a, _ in seen] == ["add", "addSeries"]
    assert queue_set.fake.threads["add_series"] != threading.main_thread().name


def test_busy_goes_down_after_a_refusal(queue_set: QueueSet) -> None:
    ready(queue_set)
    queue_set.fake.refuse["add"] = RunRefused(
        "x", problems={"": ("confirm-failed", ("a",))}
    )
    seen = refusals(queue_set.queue)
    queue_set.queue.add()
    until(lambda: seen, what="the refusal")
    until(lambda: not queue_set.queue.busy, what="not busy")


# Series targets.


def _form_with_roles() -> tuple[dict, dict, set]:
    experiment: dict[str, Any] = {
        "ref": FORM_REF,
        "parameters": [
            {"name": "vds", "label": "Drain", "kind": "number", "unit": "V"},
            {"name": "n", "label": "Count", "kind": "integer", "unit": ""},
            {"name": "mode", "label": "Mode", "kind": "choice", "unit": ""},
            {"name": "fast", "label": "Fast", "kind": "switch", "unit": ""},
            {"name": "wait", "label": "Wait", "kind": "number", "unit": "s"},
        ],
        "roles": [
            {
                "name": "sources",
                "label": "Sources",
                "shape": "list",
                "settings": [
                    {"name": "value", "label": "Value", "kind": "number", "unit": "V"},
                    {"name": "use", "label": "Use", "kind": "choice", "unit": ""},
                    {
                        "name": "points",
                        "label": "Points",
                        "kind": "integer",
                        "unit": "",
                    },
                ],
            },
            {
                "name": "meter",
                "label": "Meter",
                "shape": "optional",
                "settings": [
                    {"name": "range", "label": "Range", "kind": "number", "unit": "A"}
                ],
            },
            {"name": "bath", "label": "Bath", "shape": "one", "settings": []},
        ],
    }
    picks = {
        "sources": [
            {"channel": "k:a", "settings": {"value": 1.0}, "atEnd": None},
            {"channel": "k:b", "settings": {"value": 2.0}, "atEnd": None},
        ],
        "meter": [],
        "bath": [{"channel": "t:1", "settings": {}, "atEnd": None}],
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
        "label": "Drain",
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


def test_a_picked_optional_role_offers_its_settings_without_an_index(
    queue_set: QueueSet,
) -> None:
    ready(queue_set)
    experiment, picks, hidden = _form_with_roles()
    picks["meter"] = [{"channel": "m:1", "settings": {}, "atEnd": None}]
    queue_set.queue._form = lambda: (experiment, picks, hidden)
    targets = [t["target"] for t in queue_set.queue.seriesTargets]
    assert "meter.range" in targets
    assert (
        next(t for t in queue_set.queue.seriesTargets if t["target"] == "meter.range")[
            "index"
        ]
        is None
    )


def test_series_targets_are_empty_without_a_form(queue_set: QueueSet) -> None:
    ready(queue_set, None)
    assert queue_set.queue.seriesTargets == []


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
    queue_set.fake.series = ((1.0, 1.5, 2.0), None)
    preview = queue_set.queue.seriesPreview("sources[0].value", "1:2:0.5")
    assert preview == {"count": 3, "values": ["1", "1.5", "2"], "problem": {}}
    assert queue_set.fake.called("series_values") == [
        (request, "sources[0].value", "1:2:0.5")
    ]
    seen = dones(queue_set.queue)
    queue_set.queue.addSeries("sources[0].value", "1:2:0.5", True)
    until(lambda: seen, what="the series")
    assert seen == [("addSeries", 3)]
    assert queue_set.fake.called("add_series") == [
        (request, "sources[0].value", "1:2:0.5", True)
    ]


def test_a_series_problem_on_a_setting_target_reaches_qml(
    queue_set: QueueSet,
) -> None:
    ready(queue_set)
    hidden = Problem("series-hidden", {"parameter": "sources[0].value"})
    queue_set.fake.series = ((), hidden)
    preview = queue_set.queue.seriesPreview("sources[0].value", "1:2:1")
    assert preview["problem"] == said(hidden)
    queue_set.fake.refuse["add_series"] = RunRefused(
        "x", problems={"sources[0].value": hidden}
    )
    seen = refusals(queue_set.queue)
    queue_set.queue.addSeries("sources[0].value", "1:2:1", False)
    until(lambda: seen, what="the refusal")
    assert seen == [("addSeries", "series-hidden", {"parameter": "sources[0].value"})]


# Edit.


def test_edit_gives_the_form_the_whole_request_picks_included(
    queue_set: QueueSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(queue_set)
    request = Request(
        FORM_REF,
        {"vds": "0.7"},
        "later",
        "S",
        "",
        roles={"gate": Pick("k:a", {"level": 2.0}, "keep")},
        confirmation=("Heats.",),
    )
    filled: list[Request] = []
    monkeypatch.setattr(
        queue_set.rs.run, "fill_form", lambda r: filled.append(r) or None
    )
    queue_set.rs.run.present_request = lambda: request
    seen = dones(queue_set.queue)
    queue_set.queue.add()
    until(lambda: queue_set.queue.waiting == 1, what="the entry")
    entry_id = queue_set.queue.entries[0]["id"]
    queue_set.queue.edit(entry_id)
    assert filled == [request]
    assert filled[0].roles == {"gate": Pick("k:a", {"level": 2.0}, "keep")}
    assert ("edit", FORM_REF) in seen
    until(lambda: queue_set.queue.waiting == 0, what="the entry taken")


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
