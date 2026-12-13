"""The Queue bridge: properties, adding, moving, removing, editing and clearing (M6 step 8b)."""

import threading
from typing import Any

import pytest
from nanoapp_core.errors import RunRefused
from nanoapp_core.runcontrol import Request

from tests.bridges_support import settle, until
from tests.queue_support import QueueSet, ready
from tests.run_support import collect_refusals
from tools.fakes.run import FORM_REF, make_entry
from tools.fakes.run import make_offer
from nanoapp.bridges.base import said
from nanoapp_sdk.problem import Problem

FIELD_LABEL = {"en": "vds", "it": "vds"}  # what the fake offer calls its parameter

pytest_plugins = ("tests.bridges_support", "tests.run_support", "tests.queue_support")


def refusals(queue: Any) -> list[tuple[str, str, dict[str, Any]]]:
    return collect_refusals(queue.refusedProblem)


def dones(queue: Any) -> list[tuple[str, object]]:
    seen: list[tuple[str, object]] = []
    queue.done.connect(lambda action, detail: seen.append((action, detail)))
    return seen


# Properties.


def test_nothing_shows_without_a_project(queue_set: QueueSet) -> None:
    q = queue_set.queue
    assert (q.entries, q.waiting, q.on, q.position, q.total, q.held, q.holdAfter) == (
        [],
        0,
        False,
        0,
        0,
        {},
        False,
    )


def test_every_property_follows_the_queue_view(queue_set: QueueSet) -> None:
    ready(queue_set)
    q = queue_set.queue
    queue_set.fake.show(
        entries=(make_entry(4, 0.1), make_entry(5, 0.25)),
        on=True,
        position=2,
        total=5,
        hold_after=True,
    )
    until(lambda: q.waiting == 2, what="the view")
    assert (q.on, q.position, q.total, q.holdAfter, q.held) == (True, 2, 5, True, {})
    assert q.entries == [
        {
            "id": 4,
            "kind": "run",
            "title": "Transfer curve",
            "experiment": FORM_REF,
            "values": {"vds": 0.1},
            "differs": [
                {
                    "name": "vds",
                    "label": "vds",
                    "value": 0.1,
                    "unit": "V",
                    "text": "0.1",
                    "kind": "parameter",
                }
            ],
            "confirmation": [],
            "next": True,
        },
        {
            "id": 5,
            "kind": "run",
            "title": "Transfer curve",
            "experiment": FORM_REF,
            "values": {"vds": 0.25},
            "differs": [
                {
                    "name": "vds",
                    "label": "vds",
                    "value": 0.25,
                    "unit": "V",
                    "text": "0.25",
                    "kind": "parameter",
                }
            ],
            "confirmation": [],
            "next": False,
        },
    ]
    queue_set.fake.show(
        entries=(), on=False, position=None, total=None, hold_after=False
    )
    until(lambda: not q.on, what="the view off")
    assert (q.waiting, q.position, q.total, q.holdAfter, q.entries) == (
        0,
        0,
        0,
        False,
        [],
    )


def test_every_signal_is_told_once_every_property_is_set(queue_set: QueueSet) -> None:
    ready(queue_set)
    q = queue_set.queue
    seen: list[tuple[int, int, bool, int, int]] = []
    for signal in (q.entriesChanged, q.waitingChanged, q.positionChanged):
        signal.connect(
            lambda: seen.append((len(q.entries), q.waiting, q.on, q.position, q.total))
        )
    queue_set.fake.show(
        entries=(make_entry(4, 0.1), make_entry(5, 0.25)), on=True, position=2, total=5
    )
    until(lambda: q.waiting == 2, what="the view")
    assert seen and set(seen) == {(2, 2, True, 2, 5)}


def test_a_whole_value_reads_without_a_point_and_the_label_falls_back_to_the_name(
    queue_set: QueueSet,
) -> None:
    ready(queue_set)
    queue_set.fake.show(entries=(make_entry(1, 5, differs=(("n", 5.0, None),)),))
    until(lambda: queue_set.queue.waiting == 1, what="the view")
    item = queue_set.queue.entries[0]["differs"][0]
    assert (item["name"], item["unit"], item["text"]) == ("n", "", "5")
    assert item["label"] == "n"  # the offers of this fixture name no label


def test_each_hold_reads_as_a_said_map(queue_set: QueueSet) -> None:
    ready(queue_set)
    q = queue_set.queue
    blocker = Problem("no-limits", {"role": "drain"})
    below = Problem("below-min", {"value": -2.0, "min": -1.0, "unit": "V"})
    broke = Problem("error", {"detail": "RuntimeError: boom"})
    cases = [
        (Problem("held-stopped"), "held-stopped", {}),
        (Problem("held-point"), "held-point", {}),
        (Problem("held-failed", {"error": "It broke."}), "held-failed", {}),
        (
            Problem(
                "held-refused",
                {"blockers": [blocker.to_json()], "problems": {"vds": below.to_json()}},
            ),
            "held-refused",
            {
                "blockers": [said(blocker)],
                "problems": {"vds": said(below)},
            },
        ),
        (
            Problem(
                "held-refused",
                {"blockers": [], "problems": {"": broke.to_json()}},
            ),
            "held-refused",
            {"blockers": [], "problems": {}, "refusal": said(broke)},
        ),
        (
            Problem("held-not-safe", {"names": ["drain", "gate"]}),
            "held-not-safe",
            {},
        ),
    ]
    for held, code, more in cases:
        queue_set.fake.show(held=held)
        until(
            lambda code=code, more=more: (
                q.held.get("code") == code
                and all(q.held.get(name) == value for name, value in more.items())
            ),
            what=f"the hold {code}",
        )
        assert q.held["words"] == said(held)["words"]
    queue_set.fake.show(held=None)
    until(lambda: q.held == {}, what="no hold")


def test_a_view_that_changed_on_a_core_thread_reaches_the_window_thread(
    queue_set: QueueSet,
) -> None:
    ready(queue_set)
    heard: list[int] = []
    queue_set.queue.waitingChanged.connect(lambda: heard.append(threading.get_ident()))
    worker = threading.Thread(
        target=lambda: queue_set.fake.show(entries=(make_entry(1),))
    )
    worker.start()
    worker.join()
    until(lambda: heard, what="the signal")
    assert heard == [threading.get_ident()]


def test_the_properties_empty_when_the_project_is_left(queue_set: QueueSet) -> None:
    ready(queue_set)
    queue_set.fake.show(entries=(make_entry(1),), on=True, position=1, total=1)
    until(lambda: queue_set.queue.on, what="the view")
    queue_set.rs.base.shell.leaveProject()
    assert queue_set.rs.run.leaving == "asking"  # entries wait: asked first
    queue_set.rs.run.leaveConfirm()
    # The queue is cleared at once (`on` goes off); the hub drops it when the bench closes, a
    # step later (zero phase, then close phase).
    until(
        lambda: not queue_set.queue.on and queue_set.queue._hub.queue is None,
        what="the project left",
    )
    assert (queue_set.queue.waiting, queue_set.queue.total) == (0, 0)


# Adding.


def test_add_gives_the_queue_the_form_as_a_request_off_the_window_thread(
    queue_set: QueueSet,
) -> None:
    ready(queue_set)
    run = queue_set.rs.run
    run.setName("mine")
    run.setSample("S1")
    run.setValue("vds", "0.3")
    seen = dones(queue_set.queue)
    queue_set.queue.add()
    until(lambda: seen, what="the entry added")
    (request,) = queue_set.fake.called("add")[0]
    assert (request.experiment, request.name, request.sample) == (
        FORM_REF,
        "mine",
        "S1",
    )
    assert request.values["vds"] == "0.3"
    assert queue_set.fake.threads["add"] != threading.current_thread().name
    assert seen == [("add", 1)]
    until(lambda: queue_set.queue.waiting == 1, what="the entry shown")
    assert queue_set.queue.entries[0]["experiment"] == FORM_REF


def test_adds_go_one_at_a_time_and_in_the_order_asked(queue_set: QueueSet) -> None:
    ready(queue_set)
    gate = threading.Event()
    queue_set.fake.gate = gate
    seen = dones(queue_set.queue)
    for name in ("one", "two", "three"):
        queue_set.rs.run.setName(name)
        queue_set.queue.add()
    until(lambda: queue_set.fake.called("add"), what="the first add")
    settle()
    assert len(queue_set.fake.called("add")) == 1
    gate.set()
    until(lambda: len(seen) == 3, what="all three")
    assert [call[0].name for call in queue_set.fake.called("add")] == [
        "one",
        "two",
        "three",
    ]


def test_add_with_no_experiment_open_is_refused(queue_set: QueueSet) -> None:
    ready(queue_set, experiment=None)
    seen = refusals(queue_set.queue)
    queue_set.queue.add()
    queue_set.queue.addSeries("vds", "1:2:1")
    assert seen == [("add", "no-experiment", {}), ("addSeries", "no-experiment", {})]
    assert queue_set.fake.called("add") == []


def test_add_with_no_project_is_refused(queue_set: QueueSet) -> None:
    seen = refusals(queue_set.queue)
    queue_set.queue.add()
    assert seen == [("add", "closed", {})]


def test_nothing_is_added_while_leaving(queue_set: QueueSet) -> None:
    ready(queue_set)
    queue_set.queue.leaving = lambda: True
    seen = refusals(queue_set.queue)
    queue_set.queue.add()
    queue_set.queue.addSeries("vds", "1:2:1")
    queue_set.queue.edit(1)
    queue_set.queue.run()
    queue_set.queue.proceed()
    assert [r[:2] for r in seen] == [
        ("add", "leaving"),
        ("addSeries", "leaving"),
        ("edit", "leaving"),
        ("run", "leaving"),
        ("proceed", "leaving"),
    ]
    assert queue_set.fake.calls == []


@pytest.mark.parametrize(
    ("error", "code", "facts"),
    [
        (
            RunRefused("no", (Problem("no-limits", {"role": "drain"}),)),
            "no-limits",
            {"role": "drain"},
        ),
        (
            RunRefused(
                "no", (Problem("unknown-experiment", {"experiment": FORM_REF}),)
            ),
            "unknown-experiment",
            {"experiment": FORM_REF},
        ),
        (
            RunRefused(
                "no",
                problems={
                    "vds": Problem(
                        "below-min", {"value": -2.0, "min": -1.0, "unit": "V"}
                    )
                },
            ),
            "field",
            {"field": "vds", "problem": "below-min", "label": FIELD_LABEL},
        ),
        (RunRefused("The sentence."), "error", {"detail": "The sentence."}),
        (RuntimeError("boom"), "internal", {"detail": "boom"}),
    ],
)
def test_each_refusal_of_the_core_has_its_code_and_named_facts(
    queue_set: QueueSet, error: Exception, code: str, facts: object
) -> None:
    ready(queue_set)
    queue_set.fake.refuse["add"] = error
    seen = refusals(queue_set.queue)
    queue_set.queue.add()
    until(lambda: seen, what="the refusal")
    assert seen == [("add", code, facts)]
    assert queue_set.queue.waiting == 0


def test_a_job_that_ends_after_the_project_went_says_nothing(
    queue_set: QueueSet,
) -> None:
    ready(queue_set)
    gate = threading.Event()
    queue_set.fake.gate = gate
    seen = dones(queue_set.queue)
    queue_set.queue.add()
    until(lambda: queue_set.fake.called("add"), what="the add")
    queue_set.rs.base.shell.leaveProject()
    until(lambda: queue_set.queue._hub.queue is None, what="the project left")
    gate.set()
    settle(8)
    assert seen == []


# Moving, removing, clearing.


def test_move_remove_and_clear_go_to_the_queue(queue_set: QueueSet) -> None:
    ready(queue_set)
    queue_set.fake.show(entries=(make_entry(1), make_entry(2), make_entry(3)))
    until(lambda: queue_set.queue.waiting == 3, what="the view")
    seen = dones(queue_set.queue)
    queue_set.queue.move(3, -2)
    assert queue_set.fake.called("move") == [(3, -2)]
    until(lambda: [e["id"] for e in queue_set.queue.entries] == [3, 1, 2], what="moved")
    assert queue_set.queue.entries[0]["next"] is True
    queue_set.queue.remove(1)
    until(lambda: [e["id"] for e in queue_set.queue.entries] == [3, 2], what="removed")
    queue_set.queue.clear()
    until(lambda: queue_set.queue.waiting == 0, what="cleared")
    assert seen == [("move", 3), ("remove", 1), ("clear", "")]


def test_a_stale_id_is_refused_not_found_with_the_id(queue_set: QueueSet) -> None:
    ready(queue_set)
    seen = refusals(queue_set.queue)
    queue_set.queue.move(9, 1)
    queue_set.queue.remove(9)
    queue_set.queue.edit(9)
    assert seen == [
        ("move", "unknown-entry", {"entry": 9}),
        ("remove", "unknown-entry", {"entry": 9}),
        ("edit", "unknown-entry", {"entry": 9}),
    ]


def test_a_slot_that_fails_unexpectedly_is_refused_internal(
    queue_set: QueueSet,
) -> None:
    ready(queue_set)
    queue_set.fake.refuse["remove"] = RuntimeError("boom")
    seen = refusals(queue_set.queue)
    queue_set.queue.remove(1)
    assert seen == [("remove", "internal", {"detail": "boom"})]


def test_move_remove_clear_with_no_project_are_refused(queue_set: QueueSet) -> None:
    seen = refusals(queue_set.queue)
    queue_set.queue.move(1, 1)
    queue_set.queue.remove(1)
    queue_set.queue.clear()
    assert [r[:2] for r in seen] == [
        ("move", "closed"),
        ("remove", "closed"),
        ("clear", "closed"),
    ]


# Editing.


def test_edit_takes_the_entry_out_and_fills_the_form_with_it(
    queue_set: QueueSet,
) -> None:
    ready(queue_set)
    request = Request(FORM_REF, {"vds": "0.7", "n": "9"}, "edited", "S9", "some notes")
    queue_set.fake.show(entries=(make_entry(1), make_entry(2, request=request)))
    until(lambda: queue_set.queue.waiting == 2, what="the view")
    seen = dones(queue_set.queue)
    queue_set.queue.edit(2)
    assert queue_set.fake.called("take") == [(2,)]
    run = queue_set.rs.run
    assert (run.name, run.sample, run.notes) == ("edited", "S9", "some notes")
    assert (run.values["vds"], run.values["n"]) == ("0.7", "9")
    assert run.experiment["ref"] == FORM_REF
    assert seen == [("edit", FORM_REF)]
    until(lambda: queue_set.queue.waiting == 1, what="the entry gone")
    assert queue_set.rs.base.shell.section == "experiments"


def test_edit_opens_the_entrys_experiment_when_another_is_open(
    queue_set: QueueSet,
) -> None:
    control = ready(queue_set, experiment=None)
    other = "plug:mod:other"
    control.offer_list = [make_offer(), make_offer(name="Other", entry="mod:other")]
    queue_set.rs.experiments.reload()
    until(lambda: len(queue_set.rs.experiments.offers) == 2, what="two offers")
    queue_set.fake.show(entries=(make_entry(1, ref=other),))
    until(lambda: queue_set.queue.waiting == 1, what="the view")
    queue_set.queue.edit(1)
    assert queue_set.rs.run.experiment["ref"] == other


def test_edit_of_an_experiment_that_is_gone_keeps_the_entry(
    queue_set: QueueSet,
) -> None:
    ready(queue_set)
    queue_set.fake.show(entries=(make_entry(1, ref="plug:mod:gone"),))
    until(lambda: queue_set.queue.waiting == 1, what="the view")
    seen = refusals(queue_set.queue)
    queue_set.queue.edit(1)
    assert seen == [("edit", "unknown-experiment", {"experiment": "plug:mod:gone"})]
    assert queue_set.fake.called("take") == []
    assert queue_set.queue.waiting == 1


# A form that cannot run is not lined up; a run going, or the bench moving, passes.


def test_a_form_that_cannot_run_is_not_added_but_a_run_going_does_not_refuse(
    queue_set: QueueSet,
) -> None:
    control = ready(queue_set)
    run = queue_set.rs.run
    seen = refusals(queue_set.queue)
    control.blockers = (
        Problem("run-active", {"experiment": "Sweep"}),
        Problem("bench-busy"),
        Problem("missing-role", {"role": "probe", "kind": "SourceMeter"}),
    )
    run.setName("a")
    until(lambda: run.ownBlocker.get("code"), what="the form's own blocker")
    assert run.blocker["code"] == "run-active"
    assert run.ownBlocker["code"] == "missing-role"
    queue_set.queue.add()
    queue_set.queue.addSeries("vds", "1:2:1")
    assert seen == [
        ("add", "missing-role", {"role": "probe", "kind": "SourceMeter"}),
        ("addSeries", "missing-role", {"role": "probe", "kind": "SourceMeter"}),
    ]
    assert queue_set.fake.called("add") == []
    control.blockers = (
        Problem("run-active", {"experiment": "Sweep"}),
        Problem("bench-busy"),
    )
    run.setName("b")
    until(lambda: run.ownBlocker == {}, what="nothing of the form's own in the way")
    assert run.blocker["code"] == "run-active"
    done = dones(queue_set.queue)
    queue_set.queue.add()
    until(lambda: done, what="the entry added")


def test_outputs_a_run_moves_do_not_keep_a_form_out_of_the_queue(
    queue_set: QueueSet,
) -> None:
    control = ready(queue_set)
    run = queue_set.rs.run
    control.blockers = (
        Problem("run-active", {"experiment": "Sweep"}),
        Problem("output-not-zero", {"role": "gate", "value": 5.5}),
    )
    run.setName("c")
    until(lambda: run.blocker.get("code") == "run-active", what="the check")
    assert run.ownBlocker == {}
    done = dones(queue_set.queue)
    queue_set.queue.add()
    until(lambda: done, what="the entry added")
    # with no run going the same output is the form's own reason
    control.blockers = (Problem("output-not-zero", {"role": "gate", "value": 5.5}),)
    run.setName("d")
    until(lambda: run.ownBlocker.get("code") == "output-not-zero", what="its own")
