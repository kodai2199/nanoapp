"""The fake of the run controller, the queue and the experiments list (M6 step 8b part 3): every state
builds, is a view the core could produce, feeds the real bridges without a refusal and says in their
properties what its name promises."""

from typing import Any

import pytest
from nanoapp_core.live.views import KeptChannel
from nanoapp_core.runcontrol import Request
from nanoapp_sdk.problem import Problem

from tools.fakes import bench as bench_fake
from tools.fakes import run as run_fake
from tests.bridges_support import FakeFactory, enter_project, until
from tests.queue_support import QueueSet

pytest_plugins = ("tests.bridges_support", "tests.run_support", "tests.queue_support")

PROMISED = (
    "none list preparing form lockin-form confirm-form form-wrong form-blocked form-away starting running "
    "running-noprogress paused stopping making-safe done stopped failed notsafe lost awake nosave "
    "queue queue-holds queue-idle queue-held-stopped queue-held-failed queue-held-refused "
    "queue-held-notsafe queue-held-point leaving-run leaving-queue leaving-stopping leaving-stuck "
    "done-kept queue-confirm leaving-kept family curves map map-symmetric"
).split()
GOING = ("starting", "running", "paused", "stopping", "making safe")
FINAL = ("done", "stopped", "failed")

# name: (the run's state, points drawn in each plot)
RUNS: dict[str, tuple[str, int]] = {
    **{name: ("idle", 0) for name in "none list preparing form form-wrong".split()},
    **{
        name: ("idle", 0)
        for name in "form-blocked form-away queue-idle lockin-form confirm-form".split()
    },
    "starting": ("starting", 0),
    "running": ("running", 47),
    "running-noprogress": ("running", 47),
    "paused": ("paused", 47),
    "stopping": ("stopping", 47),
    "making-safe": ("making safe", 47),
    "done": ("done", 81),
    "stopped": ("stopped", 47),
    "failed": ("failed", 47),
    "notsafe": ("failed", 46),
    "lost": ("failed", 46),
    "awake": ("running", 47),
    "nosave": ("failed", 47),
    "queue": ("running", 47),
    "queue-holds": ("running", 47),
    "queue-held-stopped": ("stopped", 47),
    "queue-held-failed": ("failed", 47),
    "queue-held-refused": ("done", 81),
    "queue-held-notsafe": ("failed", 46),
    "queue-held-point": ("done", 81),
    "leaving-run": ("running", 47),
    "leaving-queue": ("idle", 0),
    "leaving-stopping": ("stopping", 47),
    "leaving-stuck": ("stopping", 47),
    "done-kept": ("done", 81),
    "queue-confirm": ("idle", 0),
    "leaving-kept": ("idle", 0),
    "family": ("running", 130),
    "curves": ("done", 81),
    "map": ("running", 231),
    "map-symmetric": ("running", 231),
}
HELD = {
    "queue-held-stopped": "held-stopped",
    "queue-held-failed": "held-failed",
    "queue-held-refused": "held-refused",
    "queue-held-notsafe": "held-not-safe",
    "queue-held-point": "held-point",
}


def test_every_state_the_spec_names_is_there() -> None:
    assert sorted(run_fake.STATES) == sorted(PROMISED)
    assert sorted(RUNS) == sorted(PROMISED)


@pytest.mark.parametrize("name", PROMISED)
def test_a_state_is_a_view_the_core_could_produce(name: str) -> None:
    scene = run_fake.STATES[name]()
    view, queue = scene.view, scene.queue
    assert scene.bench in bench_fake.STATES
    assert view.busy == (view.state in GOING)
    assert (view.state == "idle") == (view.started is None)
    assert (view.state in FINAL) == (view.safe is not None)
    assert len(scene.points) == view.points
    assert all(o.ref != "" and (o.problem or o.version) for o in scene.offers)
    if view.state != "idle":
        assert view.experiment in [o.ref for o in scene.offers]
    if view.state in ("done", "stopped") or name == "nosave":
        assert view.error is None or name == "nosave"
    if view.safe is False:
        assert view.not_safe
    if queue.on:
        assert queue.position is not None and queue.total is not None
        assert queue.total == queue.position + queue.waiting
    else:
        assert queue.position is None and queue.total is None and queue.held is None
    if queue.held is not None:
        assert queue.held.code == HELD[name]
    # While a run goes the core offers its experiment as run-active, and nothing else.
    going = [o for o in scene.offers if o.ref == view.experiment and o.blockers]
    assert bool(going) == (view.busy or bool(going))


def test_the_curve_is_the_mockups_sweep() -> None:
    rows = run_fake.curve(run_fake.TOTAL)
    assert len(rows) == 81
    assert (rows[0]["vg"], rows[-1]["vg"], rows[46]["vg"]) == (-20.0, 20.0, 3.0)
    assert rows[0]["ids"] > rows[46]["ids"] > rows[-1]["ids"] > 0
    assert 5e-6 < rows[46]["ids"] < 7e-6


def test_the_seams_name_the_bench_that_goes_with_the_state() -> None:
    made = {name: run_fake.seams(name).bench for name in PROMISED}
    assert made["form-away"] == "away" and made["notsafe"] == "notsafe"
    assert made["queue-held-notsafe"] == "notsafe" and made["running"] == "ready"
    assert set(made.values()) <= set(bench_fake.STATES)


def test_the_still_control_checks_what_the_form_holds() -> None:
    control = run_fake.seams("form-wrong").control_factory(None, None)
    values = {"vds": "2", "settle": "0.02", "step": "x"}
    _converted, problems, blockers = control.check(Request(run_fake.REF, values))
    assert problems == {
        "vds": Problem("above-max", {"max": 1.0, "unit": "V"}),
        "step": Problem("not-a-number"),
    }
    assert blockers == ()
    name = control.folder_name(Request(run_fake.REF, {"vds": "0.1"}, "S12"))
    assert "transfer-curve" in name and "S12" in name and "vds=0.1V" in name
    assert control.folder_name(Request("nothing:here", {})) == ""
    assert control.start(Request(run_fake.REF, {})) == run_fake.RUN
    assert control.calls == [("start", Request(run_fake.REF, {}))]


def test_the_still_queue_gives_back_the_entry_it_is_asked_for() -> None:
    seams = run_fake.seams("queue")
    queue = seams.queue_factory(None, None)
    assert queue.view().entries == ()  # nothing shows before `replay`
    queue.replay()
    assert [e.id for e in queue.view().entries] == [1, 2, 3]
    assert queue.take(2).values["vds"] == 0.5
    with pytest.raises(KeyError):
        queue.take(9)


# The bridges on each state.


def open_project(qs: QueueSet, seams: run_fake.Seams) -> None:
    """Enter a project on the fake bench, wait for the fake control, the offers and the queue, and open
    the state's experiment (what `tests.queue_support.ready` does for the test fakes)."""
    enter_project(qs.rs.base, "g")
    experiments = qs.rs.experiments
    until(
        lambda: qs.rs.base.bench.active and seams.controls, what="the bench and control"
    )
    until(
        lambda: (
            not experiments.loading
            and len(experiments.offers) == len(seams.scene.offers)
        ),
        what="the offers",
    )
    until(lambda: qs.queue._hub.queue is not None, what="the queue")
    if seams.opened:
        experiments.open(seams.opened)
        until(lambda: qs.rs.run.folderName, what="the first check")


def collect(signal: Any, into: list[tuple[Any, ...]]) -> None:
    signal.connect(lambda *args: into.append(args))


@pytest.mark.parametrize("name", PROMISED)
def test_the_bridges_say_what_the_state_promises(
    name: str, real_queue_set: QueueSet
) -> None:
    qs = real_queue_set
    seams = run_fake.seams(name)
    scene = seams.scene
    qs.rs.base.context.control_factory = seams.control_factory
    qs.rs.base.context.queue_factory = seams.queue_factory
    refusals: list[tuple[Any, ...]] = []
    for bridge in (qs.rs.experiments, qs.rs.run, qs.queue):
        collect(bridge.refusedProblem, refusals)
    open_project(qs, seams)
    seams.replay()
    run, queue, experiments = qs.rs.run, qs.queue, qs.rs.experiments
    state, drawn = RUNS[name]
    view, held = scene.view, scene.queue

    until(lambda: run.view["state"] == state, what=f"the run to say {state}")
    until(lambda: run.log.rowCount() == len(scene.log), what="the log lines")
    counts = (
        [41, drawn] if name == "family" else [drawn, drawn]
    )  # a family: its first curve
    if drawn:
        until(
            lambda: (
                [
                    p["feed"].count if p["kind"] == "lines" else p["feed"].filled
                    for p in run.plots
                ]
                == counts
            ),
            what="the points",
        )
    until(
        lambda: queue.waiting == held.waiting and queue.on == held.on,
        what="the queue",
    )
    assert refusals == []
    assert [o["ref"] for o in experiments.offers] == [o.ref for o in scene.offers]
    assert run.view["busy"] == view.busy and run.view["points"] == view.points
    assert len(run.plots) == (len(counts) if drawn or state == "starting" else 0)
    assert run.log.rowCount() == len(scene.log)
    assert queue.total == (held.total or 0) and queue.position == (held.position or 0)
    assert queue.holdAfter == held.hold_after
    assert queue.held.get("code", "") == HELD.get(name, "")
    first = next((e.id for e in held.entries if e.kind == "run"), None)
    assert [e["next"] for e in queue.entries] == [e.id == first for e in held.entries]
    assert qs.queue._hub.control is not None and seams.controls


# What each name promises, one assertion set each.


def blockers_of(experiments: Any, ref: str) -> list[str]:
    offer = next(o for o in experiments.offers if o["ref"] == ref)
    return [b["code"] for b in offer["blockers"]]


def start(name: str, qs: QueueSet) -> run_fake.Seams:
    seams = run_fake.seams(name)
    qs.rs.base.context.control_factory = seams.control_factory
    qs.rs.base.context.queue_factory = seams.queue_factory
    open_project(qs, seams)
    seams.replay()
    until(lambda: qs.rs.run.view["state"] == RUNS[name][0], what="the run's state")
    until(lambda: qs.rs.run.view["points"] == seams.scene.view.points, what="the points")
    return seams


def test_none_finds_no_experiment(real_queue_set: QueueSet) -> None:
    start("none", real_queue_set)
    assert real_queue_set.rs.experiments.offers == []
    assert real_queue_set.rs.run.experiment == {}


def test_list_has_one_ready_one_blocked_and_one_unreadable_plugin(
    real_queue_set: QueueSet,
) -> None:
    start("list", real_queue_set)
    offers = real_queue_set.rs.experiments.offers
    assert [o["canStart"] for o in offers] == [True, False, False]
    assert offers[1]["blocker"]["code"] == "missing-role"
    assert offers[2]["problem"] and offers[2]["version"] == ""


def test_preparing_is_an_experiment_waiting_for_its_environment(
    real_queue_set: QueueSet,
) -> None:
    start("preparing", real_queue_set)
    offer = real_queue_set.rs.experiments.offers[0]
    assert (offer["canStart"], offer["blocker"]["code"]) == (False, "preparing")


def test_form_can_start_and_the_others_say_why_not(real_queue_set: QueueSet) -> None:
    start("form", real_queue_set)
    run = real_queue_set.rs.run
    assert (run.canStart, run.blocker, run.problems) == (True, {}, {})
    assert [p["label"] for p in run.experiment["parameters"]][:3] == [
        "Drain voltage Vds",
        "Gate from",
        "Gate to",
    ]
    assert run.values["vds"] == "0.1" and run.folderName


def test_form_wrong_has_a_field_wrong(real_queue_set: QueueSet) -> None:
    start("form-wrong", real_queue_set)
    run = real_queue_set.rs.run
    until(lambda: run.problems, what="the problem")
    assert run.problems["vds"]["code"] == "above-max"
    assert (run.canStart, run.blocker["code"]) == (False, "field")
    assert run.blocker["facts"]["field"] == "vds"


def test_form_blocked_cannot_start_for_want_of_limits(
    real_queue_set: QueueSet,
) -> None:
    start("form-blocked", real_queue_set)
    run = real_queue_set.rs.run
    assert not run.canStart
    assert (run.blocker["code"], run.blocker["facts"]) == (
        "no-limits",
        {"role": "gate"},
    )


def test_form_away_has_an_output_away_from_zero(real_queue_set: QueueSet) -> None:
    start("form-away", real_queue_set)
    run = real_queue_set.rs.run
    assert run.canStart is False
    assert (run.blocker["code"], run.blocker["facts"]) == (
        "output-not-zero",
        {"role": "gate", "value": 2.0},
    )


def test_running_says_47_of_81_and_has_a_log(real_queue_set: QueueSet) -> None:
    start("running", real_queue_set)
    run = real_queue_set.rs.run
    until(lambda: run.log.rowCount() == 4, what="the log")
    assert (run.view["done"], run.view["total"]) == (47, 81)
    assert run.progress == pytest.approx(47 / 81)
    assert (run.view["elapsed"], run.view["remaining"]) == (38.0, 26.0)
    assert run.view["name"] == "S12" and run.result == {} and run.locked
    last = run.log.data(run.log.index(3), run.log.TEXT)
    assert last == "Point 47 of 81 · Vg 3.0 V · Ids 6.7 µA"
    assert [p["title"] for p in run.plots] == ["ids / vg", "ig / vg"]


def test_running_without_progress_has_no_fraction(real_queue_set: QueueSet) -> None:
    start("running-noprogress", real_queue_set)
    run = real_queue_set.rs.run
    assert (run.view["done"], run.view["total"], run.progress) == (0, 0, -1.0)
    assert run.view["remaining"] == -1.0 and run.view["points"] == 47


def test_done_names_its_exports(real_queue_set: QueueSet) -> None:
    start("done", real_queue_set)
    result = real_queue_set.rs.run.view
    assert result["state"] == "done" and result["points"] == 81 and result["safe"]
    assert [(e["kind"], e["name"]) for e in result["exported"]] == [
        ("csv", "transfer-curve.csv"),
        ("png", "ids-against-vg.png"),
    ]
    assert result["elapsed"] == 64.0 and result["error"] is None


def test_stopped_ends_the_run_with_the_points_it_kept(
    real_queue_set: QueueSet,
) -> None:
    start("stopped", real_queue_set)
    result = real_queue_set.rs.run.view
    assert (result["state"], result["points"], result["safe"]) == ("stopped", 47, True)


def test_failed_has_details(real_queue_set: QueueSet) -> None:
    start("failed", real_queue_set)
    result = real_queue_set.rs.run.view
    assert result["state"] == "failed" and result["error"] == run_fake.RAISED
    assert "ZeroDivisionError" in result["errorDetail"] and result["safe"]
    assert "transfer_curve.py" in result["errorDetail"]


def test_notsafe_is_a_run_that_left_an_output_not_known_to_be_at_zero(
    real_queue_set: QueueSet,
) -> None:
    start("notsafe", real_queue_set)
    run = real_queue_set.rs.run
    assert run.view["safe"] is False and run.view["notSafe"] == [run_fake.UNSAFE]
    until(lambda: run.blocker, what="the blocker")
    assert (run.canStart, run.blocker["code"]) == (False, "not-safe")


def test_lost_is_a_run_whose_instrument_stopped_answering(
    real_queue_set: QueueSet,
) -> None:
    start("lost", real_queue_set)
    result = real_queue_set.rs.run.view
    assert result["state"] == "failed" and "smu2 stopped answering" in result["error"]
    assert result["safe"] is True and result["notSafe"] == []


def test_awake_could_not_keep_the_pc_awake(real_queue_set: QueueSet) -> None:
    start("awake", real_queue_set)
    run = real_queue_set.rs.run
    until(lambda: run.view["awake"], what="the awake problem")
    assert run.view["state"] == "running" and "awake" in run.view["awake"]


def test_nosave_could_not_save_the_run(real_queue_set: QueueSet) -> None:
    start("nosave", real_queue_set)
    result = real_queue_set.rs.run.view
    assert result["state"] == "failed" and result["error"] == run_fake.UNSAVED
    assert result["exported"] == [] and result["points"] == 47


def test_queue_has_a_run_going_and_three_waiting(real_queue_set: QueueSet) -> None:
    start("queue", real_queue_set)
    queue = real_queue_set.queue
    until(lambda: queue.waiting == 3, what="the queue")
    assert (queue.on, queue.position, queue.total, queue.held) == (True, 2, 5, {})
    assert [e["differs"][0]["text"] for e in queue.entries][:3] == ["0.2", "0.5", "1"]
    assert [e["next"] for e in queue.entries] == [True, False, False]
    assert real_queue_set.rs.run.view["state"] == "running"


def test_queue_idle_has_entries_waiting_and_nothing_going(
    real_queue_set: QueueSet,
) -> None:
    start("queue-idle", real_queue_set)
    queue = real_queue_set.queue
    until(lambda: queue.waiting == 3, what="the queue")
    assert (queue.on, queue.position, queue.total) == (False, 0, 0)
    assert real_queue_set.rs.run.view["state"] == "idle" and not real_queue_set.rs.run.view["busy"]


@pytest.mark.parametrize("name", sorted(HELD))
def test_a_held_queue_gives_its_reason(name: str, real_queue_set: QueueSet) -> None:
    start(name, real_queue_set)
    queue = real_queue_set.queue
    until(lambda: queue.held, what="the hold")
    held = queue.held
    assert held["code"] == HELD[name] and queue.waiting == 3 and queue.on
    if name == "queue-held-failed":
        assert held["facts"]["error"] == run_fake.RAISED
    if name == "queue-held-refused":
        assert [b["code"] for b in held["blockers"]] == ["output-not-zero"]
        assert held["blockers"][0]["facts"] == {"role": "gate", "value": 2.0}
    if name == "queue-held-notsafe":
        assert held["facts"]["names"] == [run_fake.UNSAFE]
    assert queue.holdAfter == (name == "queue-held-point")


# The leaving states: a screen built on one shows the leaving sheet once `Seams.drive` ran.

LEAVING = {
    "leaving-run": "asking",
    "leaving-queue": "asking",
    "leaving-stopping": "stopping",
    "leaving-stuck": "stuck",
    "leaving-kept": "asking",
}


@pytest.mark.parametrize("name", sorted(LEAVING))
def test_a_leaving_state_makes_the_run_bridge_say_what_the_sheet_needs(
    name: str, real_queue_set: QueueSet, fake_live: FakeFactory
) -> None:
    seams = start(name, real_queue_set)
    run, queue = real_queue_set.rs.run, real_queue_set.queue
    if name == "leaving-kept":  # the bench remembers what its first source was left at
        fake_live.live.kept_channels = [
            KeptChannel("lockin1", "aux1", 0.5, "V", "r1", "sources[0]")
        ]
        fake_live.live.fire("roles")
        until(lambda: real_queue_set.rs.base.bench.kept, what="the kept channel")
    until(lambda: queue.waiting == seams.scene.queue.waiting, what="the queue")
    assert run.leaving == ""  # nothing asked until the way out is
    seams.drive(run)
    until(lambda: seams.driven(run), what=f"leaving {LEAVING[name]}")
    assert run.leaving == LEAVING[name]
    facts = run.leaveFacts
    if name == "leaving-run":
        assert facts == {
            "running": True,
            "title": "Transfer curve",
            "waiting": 0,
            "queueOn": False,
        }
    if name == "leaving-queue":
        assert facts == {"running": False, "title": "", "waiting": 3, "queueOn": False}
    if name == "leaving-kept":
        assert facts["running"] is False and facts["waiting"] == 0
        assert [(h["role"], h["value"], h["unit"]) for h in facts["kept"]] == [
            ("sources[0]", "0.500", "V")
        ]
    else:
        assert "kept" not in facts
    if name == "leaving-stopping":
        assert run.leaveCanForce and run.leaveReason == {}
    if name == "leaving-stuck":
        assert run.leaveReason["code"] == "abandon-failed" and run.leaveCanForce
    if LEAVING[name] == "asking":
        assert not run.leaveCanForce
        assert facts["waiting"] == (3 if name == "leaving-queue" else 0)
    assert real_queue_set.rs.base.shell.project == "g"  # nothing left yet


def test_a_state_that_asks_nothing_is_not_driven(real_queue_set: QueueSet) -> None:
    seams = start("running", real_queue_set)
    seams.drive(real_queue_set.rs.run)
    assert real_queue_set.rs.run.leaving == "" and seams.driven(real_queue_set.rs.run)


def test_the_still_control_that_will_not_end_abandons_only_by_force() -> None:
    control = run_fake.seams("leaving-stuck").control_factory(None, None)
    assert control.abandon("why") is False
    assert control.abandon("why", force=True) is True
    assert control.left_behind().not_safe
    ends = run_fake.seams("leaving-stopping").control_factory(None, None)
    assert ends.abandon("why") is True


# The queue reads a series from the text, as the core does.


def test_the_still_queue_reads_a_series_from_its_text_like_the_core() -> None:
    queue = run_fake.seams("form").queue_factory(None, None)
    request = Request(run_fake.REF, {})

    def read(text: str, parameter: str = "vds") -> Any:
        return queue.series_values(request, parameter, text)

    assert read("0.2:0.6:0.2") == ((0.2, 0.4, 0.6), None)
    assert read("0.1; 0,2") == ((0.1, 0.2), None)  # ";" splits, "," is a decimal comma
    assert read("0.1,0.2,0.3") == ((0.1, 0.2, 0.3), None)
    assert read("") == ((), Problem("series-empty"))
    assert read("1:2") == ((), Problem("bad-range", {"text": "1:2"}))
    assert read("0.1:0.5:0") == ((), Problem("step-zero"))
    assert read("0.1,x") == ((), Problem("series-not-a-number", {"value": "x"}))
    values, problem = read("0.5, 2")
    assert values == (0.5, 2.0) and problem == Problem(
        "series-above-max", {"value": 2.0, "max": 1.0, "unit": "V"}
    )
    assert read("1", "nothing") == (
        (),
        Problem("series-unknown-parameter", {"parameter": "nothing"}),
    )
    assert queue.series_values(Request("no:such:thing", {}), "vds", "1") == (
        (),
        Problem("unknown-experiment", {"experiment": "no:such:thing"}),
    )
    assert [c[0] for c in queue.calls] == ["series_values"] * 10


def test_the_fake_transfer_curve_carries_the_real_plugins_labels() -> None:
    offer = run_fake.transfer_offer()
    labels = {p.name: p.label for p in offer.parameters}
    assert labels["vg_start"] == {"en": "Gate from", "it": "Gate da"}
    assert labels["settle"]["it"] == "Tempo di assestamento"
    assert offer.name["it"] == "Curva di trasferimento"
    assert offer.column_labels["ids"] == {"en": "Ids", "it": "Ids"}


def test_the_lockin_form_goes_with_a_bench_that_offers_its_roles() -> None:
    scene = run_fake.STATES["lockin-form"]()
    assert (
        scene.bench == "lockin-form"
    )  # the `lists` bench and the voltmeter of the optional meter
    bench = bench_fake.STATES[scene.bench]()
    offered = {role.role or role.name for role in bench.roles}
    wanted = {name for name, _ in scene.offers[0].roles if name != "meter"}  # optional
    assert wanted <= offered and [lst.role for lst in bench.lists] == ["sources"]


def test_the_confirm_form_shows_the_dialog_and_a_changed_file(
    real_queue_set: QueueSet,
) -> None:
    seams = start("confirm-form", real_queue_set)
    run = real_queue_set.rs.run
    assert run.confirming is False and run.files == {}
    seams.drive(run)
    until(lambda: seams.driven(run), what="the dialog")
    assert run.confirming is True and len(run.confirmation) == 3
    assert run.confirmation[0] == "Applies 412 gate values from gate-pulses.csv"
    entry = run.files["table"]
    assert entry["name"] == "gate-pulses.csv" and entry["changed"] is True
    assert run.values["table"] == entry
    assert seams.controls[-1].calls[-1][0] == "confirm"
    assert real_queue_set.rs.base.shell.project == "g"
