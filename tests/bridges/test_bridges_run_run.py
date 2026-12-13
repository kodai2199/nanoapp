"""The Run bridge's run: what the view, the points and the log show (M6 step 8a)."""

import threading
import time
from pathlib import Path

import pytest
from nanoapp.bridges import run as run_module
from nanoapp.bridges.run import lines as log_module
from nanoapp.bridges.run import view as view_module
from nanoapp.plot import PlotFeed
from nanoapp_core.problems import sentence
from nanoapp_core.runcontrol import Request

from tests.bridges_support import settle, until
from tests.run_support import (
    collect_refusals,
    RunSet,
    collect_pairs,
    project_folder,
    open_project,
)
from tools.fakes.run import FakeControl, make_offer, make_view
from nanoapp_sdk.problem import Problem

pytest_plugins = ("tests.bridges_support", "tests.run_support")

REF = "plug:mod:exp"
REQUEST = Request(REF, {"vds": "0.1"}, "my run", "S", "")


def native(path: str) -> str:
    """A path as the app shows it and gives it to the file manager: with the system's separators."""
    return str(Path(path))


def ready(rs: RunSet) -> FakeControl:
    control = open_project(rs)
    rs.experiments.open(REF)
    until(lambda: rs.run.folderName, what="the first check")
    return control


def going(control: FakeControl, rs: RunSet, **changes: object) -> None:
    base: dict[str, object] = {
        "state": "running",
        "busy": True,
        "run": "r1",
        "experiment": REF,
        "title": "Transfer curve",
        "request": REQUEST,
        "started": 100.0,
        "folder": Path("/data/u/g/r1"),
    }
    base.update(changes)
    control.show(**base)
    until(lambda: rs.run.view["started"] == base["started"], what="the view")


def test_every_property_follows_the_view(run_set: RunSet) -> None:
    control = ready(run_set)
    run = run_set.run
    assert (
        run.view["state"],
        run.view["busy"],
        run.view["points"],
        run.progress,
        run.view["elapsed"],
        run.view["remaining"],
    ) == ("idle", False, 0, -1.0, -1.0, -1.0)
    going(
        control,
        run_set,
        points=40,
        done=40,
        total=100,
        elapsed=12.5,
        remaining=20.0,
        awake="No keep-awake.",
        no_limits=("gate",),
        simulated=True,
    )
    assert (run.view["state"], run.view["busy"], run.locked) == ("running", True, True)
    assert (run.view["title"], run.view["name"], run.view["points"]) == ("Transfer curve", "my run", 40)
    assert (run.view["done"], run.view["total"], run.progress) == (40, 100, 0.4)
    assert (run.view["elapsed"], run.view["remaining"], run.view["started"], run.view["folder"]) == (
        12.5,
        20.0,
        100.0,
        native("/data/u/g/r1"),
    )
    assert (
        run.view["awake"] == "No keep-awake."
        and run.noLimits == ["gate"]
        and run.simulated
    )
    assert run.usedRoles == ["gate", "drain"] and run.result == {}
    control.show(
        state="paused",
        busy=True,
        run="r1",
        experiment=REF,
        request=REQUEST,
        started=100.0,
        done=None,
        total=None,
    )
    until(lambda: run.view["state"] == "paused", what="paused")
    assert run.progress == -1.0 and run.view["remaining"] == -1.0 and run.view["done"] == 0


def test_a_shared_notify_signal_is_told_once_all_its_values_are_set(
    run_set: RunSet,
) -> None:
    control = ready(run_set)
    run = run_set.run
    triples: list[tuple[int, int, float]] = []
    states: list[tuple[str, bool, bool]] = []
    run.progressChanged.connect(
        lambda: triples.append((run.view["done"], run.view["total"], run.progress))
    )
    run.stateChanged.connect(lambda: states.append((run.view["state"], run.view["busy"], run.locked)))
    going(control, run_set, done=40, total=100)
    assert triples and set(triples) == {(40, 100, 0.4)}
    assert states and set(states) == {("running", True, True)}


def test_the_ending_gives_the_result_and_asks_runs_and_experiments_to_read_again(
    run_set: RunSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    control = ready(run_set)
    asked = []
    monkeypatch.setattr(run_set.runs, "reload", lambda: asked.append("runs"))
    ended = []
    run_set.run.ended.connect(ended.append)
    before = len(control.called("offers"))
    going(control, run_set)
    control.show(
        state="done",
        busy=False,
        run="r1",
        experiment=REF,
        request=REQUEST,
        started=100.0,
        points=7,
        elapsed=9.0,
        safe=True,
        not_safe=(),
        exported=(Path("/d/exports/r1.csv"),),
        export_problems=("png: no plot",),
        folder=Path("/d/r1"),
    )
    until(lambda: ended, what="the ending")
    run = run_set.run
    assert ended == ["done"] and asked == ["runs"] and not run.locked and not run.view["busy"]
    assert run.result == {
        "state": "done",
        "points": 7,
        "duration": 9.0,
        "safe": True,
        "notSafe": [],
        "error": "",
        "errorDetail": "",
        "errorFacts": [],
        "exported": [
            {"kind": "csv", "name": "r1.csv", "path": native("/d/exports/r1.csv")}
        ],
        "exportProblems": ["png: no plot"],
        "kept": [],
        "keepZeroed": [],
        "exporting": False,
    }
    until(lambda: len(control.called("offers")) > before, what="offers again")
    control.show(
        state="failed",
        busy=False,
        run="r1",
        experiment=REF,
        request=REQUEST,
        started=100.0,
        error="It broke.",
        error_detail={"where": "driver"},
        not_safe=("gate",),
        safe=False,
    )
    until(lambda: run.view["state"] == "failed", what="failed")
    assert (
        run.view["error"] == "It broke."
        and run.view["notSafe"] == ["gate"]
        and run.view["safe"] is False
    )
    assert run.view["errorDetail"] == "driver"
    assert run.view["errorFacts"] == [{"code": "where", "value": "driver"}]
    assert ended == ["done"]  # the same run: told once


def test_a_run_that_failed_with_a_code_gives_it_beside_the_sentence(
    run_set: RunSet,
) -> None:

    control = ready(run_set)
    going(control, run_set)
    cause = Problem("died-waiting", {"method": "call", "exit_code": 3, "tail": ""})
    lost = Problem(
        "stopped-answering",
        {
            "name": "smu",
            "reason": sentence(cause),
            "reasonCode": cause.code,
            "reasonFacts": dict(cause.facts),
        },
    )
    control.show(
        state="failed",
        busy=False,
        run="r1",
        experiment=REF,
        request=REQUEST,
        started=100.0,
        error=lost,
        safe=True,
    )
    run = run_set.run
    until(lambda: run.view["state"] == "failed", what="failed")
    reason = run.view["reason"]
    assert reason["code"] == "stopped-answering"
    assert reason["facts"]["reasonFacts"]["exit_code"] == 3
    assert run.view["error"] == f"smu stopped answering: {sentence(cause)}"
    assert reason["words"]["en"] == run.view["error"]
    control.show(
        state="failed",
        busy=False,
        run="r2",
        experiment=REF,
        request=REQUEST,
        started=100.0,
        error="It broke.",
        safe=True,
    )
    until(lambda: run.view["error"] == "It broke.", what="a plain error")
    assert "reason" not in run.result  # nothing to word: the sentence stands


def test_elapsed_ticks_from_the_bridges_own_clock_and_stops_at_the_ending(
    run_set: RunSet,
) -> None:
    control = ready(run_set)
    now = [1000.0]
    run_set.run.clock = lambda: now[0]
    going(control, run_set, elapsed=10.0, remaining=30.0)
    assert (
        run_set.run._watch.tick_timer.isActive()
        and run_set.run._watch.tick_timer.interval() == 1000
    )
    now[0] = 1003.0
    run_set.run._watch.tick()
    assert (run_set.run.view["elapsed"], run_set.run.view["remaining"]) == (13.0, 27.0)
    now[0] = 1100.0
    run_set.run._watch.tick()
    assert run_set.run.view["remaining"] == 0.0
    control.show(
        state="done",
        busy=False,
        run="r1",
        experiment=REF,
        request=REQUEST,
        started=100.0,
        elapsed=15.0,
    )
    until(lambda: run_set.run.view["state"] == "done", what="the ending")
    assert not run_set.run._watch.tick_timer.isActive() and run_set.run.view["elapsed"] == 15.0


def test_a_run_without_an_estimate_keeps_remaining_unknown(run_set: RunSet) -> None:
    control = ready(run_set)
    now = [5.0]
    run_set.run.clock = lambda: now[0]
    going(control, run_set, elapsed=1.0, remaining=None)
    now[0] = 9.0
    run_set.run._watch.tick()
    assert run_set.run.view["elapsed"] == 5.0 and run_set.run.view["remaining"] == -1.0


def test_plots_are_one_feed_per_declared_plot_fed_in_order_and_kept_after_the_ending(
    run_set: RunSet,
) -> None:
    run_set.controls.setup = lambda control: setattr(
        control,
        "offer_list",
        [make_offer(plots=(["vg", "ids"], {"x": "vg", "y": "ids", "log_y": True}))],
    )
    control = ready(run_set)
    assert run_set.run.plots == []
    going(control, run_set)
    plots = run_set.run.plots
    assert [p["title"] for p in plots] == ["ids / vg", "ids / vg"] and [
        p["logY"] for p in plots
    ] == [False, True]
    assert all(isinstance(p["feed"], PlotFeed) for p in plots)
    assert plots[0]["feed"].xUnit == "V" and plots[0]["feed"].yUnit == "A"
    sent = control.kwargs["on_points"]
    worker = threading.Thread(
        target=lambda: [
            sent("r1", [{"vg": i, "ids": i * 2.0, "x": "?"}]) for i in range(5)
        ]
    )
    worker.start()
    worker.join()
    until(
        lambda: plots[0]["feed"].count == 5 and plots[1]["feed"].count == 5,
        what="the points",
    )
    sent("r1", [{"vg": "bad", "ids": None}])
    until(lambda: plots[0]["feed"].count == 6, what="a point with no numbers")
    control.show(
        state="done",
        busy=False,
        run="r1",
        experiment=REF,
        request=REQUEST,
        started=100.0,
    )
    until(lambda: run_set.run.view["state"] == "done", what="the ending")
    assert (
        run_set.run.plots[0]["feed"] is plots[0]["feed"] and plots[0]["feed"].count == 6
    )
    sent("r0", [{"vg": 1, "ids": 1}])  # a late batch of another run
    settle(5)
    assert plots[0]["feed"].count == 6
    going(control, run_set, started=200.0, run="r2")
    assert (
        run_set.run.plots[0]["feed"] is not plots[0]["feed"]
        and run_set.run.plots[0]["feed"].count == 0
    )
    run_set.run.setPlot(1)
    assert run_set.run.plot == 1
    run_set.run.setPlot(9)
    assert run_set.run.plot == 1
    going(control, run_set, started=300.0, run="r3")
    assert run_set.run.plot == 0


def test_a_hundred_thousand_points_in_batches_hold_the_loop_less_than_150_ms_each(
    run_set: RunSet,
) -> None:
    control = ready(run_set)
    results = []
    for attempt in range(3):  # best of three: a shared runner hiccups
        going(
            control,
            run_set,
            run=f"r{attempt + 1}",
            started=100.0 + attempt,
        )
        feed = run_set.run.plots[0]["feed"]
        slowest = 0.0
        for start in range(0, 100_000, 1000):
            batch = [
                {"vg": float(i), "ids": i * 1e-9} for i in range(start, start + 1000)
            ]
            # CPU time, not wall time: the bound is the work's cost, and a busy machine that
            # deschedules the process must not count as the work being slow.
            began = time.process_time()
            run_set.run._watch.on_points(f"r{attempt + 1}", batch)
            slowest = max(slowest, time.process_time() - began)
        assert feed.count == 100_000
        results.append(slowest)
        if slowest < 0.15:
            break
    assert min(results) < 0.15, results


def test_log_lines_arrive_in_batches_per_turn_and_clear_at_the_next_start(
    run_set: RunSet,
) -> None:
    control = ready(run_set)
    going(control, run_set)
    log = run_set.run.log
    inserted = []
    log.rowsInserted.connect(lambda parent, first, last: inserted.append((first, last)))
    for i in range(300):
        control.kwargs["on_log"](
            "r1",
            {"time": f"00:{i}", "level": "info", "source": "exp", "text": f"line {i}"},
        )
    until(lambda: log.rowCount() == 300, what="the lines")
    assert len(inserted) <= 3
    first = log.index(0, 0)
    assert [
        log.data(first, role) for role in (log.TIME, log.LEVEL, log.SOURCE, log.TEXT)
    ] == ["00:0", "info", "exp", "line 0"]
    assert {bytes(v).decode() for v in log.roleNames().values()} == {
        "time",
        "level",
        "source",
        "text",
        "key",
        "args",
        "said",
    }
    assert log.data(first, log.KEY) == "" and log.data(first, log.ARGS) == {}
    assert log.data(first, log.SAID) == {}
    assert log.data(log.index(299, 0), log.TEXT) == "line 299"
    going(control, run_set, started=200.0, run="r2")
    assert log.rowCount() == 0


def test_the_log_keeps_the_newest_lines_and_the_first_says_so(
    run_set: RunSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(log_module, "LOG_CAP", 5)
    log = log_module.LogModel()
    log.append(
        [
            {"time": "", "level": "info", "source": "s", "text": f"t{i}"}
            for i in range(4)
        ]
    )
    assert log.rowCount() == 4
    log.append(
        [
            {"time": "", "level": "info", "source": "s", "text": f"t{i}"}
            for i in range(4, 8)
        ]
    )
    texts = [log.data(log.index(row, 0), log.TEXT) for row in range(log.rowCount())]
    assert texts == [log_module.OLDER_LINES, "t4", "t5", "t6", "t7"] or (
        len(texts) == 6
        and texts[0] == log_module.OLDER_LINES
        and texts[-4:] == ["t4", "t5", "t6", "t7"]
    )
    log.append([{"time": "", "level": "info", "source": "s", "text": "t8"}])
    assert (
        log.rowCount() <= 6
        and log.data(log.index(log.rowCount() - 1, 0), log.TEXT) == "t8"
    )
    assert log.data(log.index(0, 0), log.TEXT) == log_module.OLDER_LINES
    log.append(
        [
            {"time": "", "level": "info", "source": "s", "text": f"b{i}"}
            for i in range(50)
        ]
    )
    assert (
        log.rowCount() <= 6
        and log.data(log.index(log.rowCount() - 1, 0), log.TEXT) == "b49"
    )
    log.clear()
    assert log.rowCount() == 0


def test_show_folder_goes_through_the_file_manager_wrapper(
    run_set: RunSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nanoapp.bridges import settings

    folder_opened: list[Path] = []
    monkeypatch.setattr(
        settings,
        "open_folder",
        lambda folder: folder_opened.append(Path(folder)) or True,
    )
    control = ready(run_set)
    seen = collect_refusals(run_set.run.refusedProblem)
    done = collect_pairs(run_set.run.done)
    run_set.run.showFolder()
    assert seen == [("showFolder", "no-run", {})]
    inside = project_folder(run_set) / "r1"
    inside.mkdir()
    going(control, run_set, folder=inside)
    run_set.run.showFolder()
    assert folder_opened == [inside] and done == [("showFolder", str(inside))]
    going(control, run_set, folder=Path("/elsewhere/r1"), started=200.0)
    run_set.run.showFolder()
    assert seen[-1] == ("showFolder", "not-found", {"name": native("/elsewhere/r1")})


def test_export_and_copy_details(
    run_set: RunSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    control = ready(run_set)
    seen = collect_refusals(run_set.run.refusedProblem)
    done = collect_pairs(run_set.run.done)
    run_set.run.export("csv")
    run_set.run.export("zip")
    run_set.run.copyDetails()
    assert seen == [
        ("export", "no-run", {}),
        ("export", "unknown-format", {"format": "zip"}),
        ("copyDetails", "no-run", {}),
    ]
    written = []
    monkeypatch.setattr(
        run_module,
        "_write_export",
        lambda folder, kind: (
            written.append((folder, kind)) or [native(f"/d/r1/exports/r1.{kind}")]
        ),
    )
    going(control, run_set)
    run_set.run.export("csv")
    assert seen[-1] == ("export", "in-run", {"name": native("/data/u/g/r1")})
    control.show(
        state="failed",
        busy=False,
        run="r1",
        experiment=REF,
        request=REQUEST,
        started=100.0,
        folder=Path("/data/u/g/r1"),
        error="It broke.",
        error_detail={"a": "line"},
    )
    until(lambda: run_set.run.view["state"] == "failed", what="the ending")
    run_set.run.export("csv")
    until(lambda: written, what="the export")
    until(lambda: done, what="done")
    assert written == [(Path("/data/u/g/r1"), "csv")] and done == [
        ("export", native("/d/r1/exports/r1.csv"))
    ]
    assert run_set.run.view["exported"][-1] == {
        "kind": "csv",
        "name": "r1.csv",
        "path": native("/d/r1/exports/r1.csv"),
    }
    copied = []
    monkeypatch.setattr(run_module, "copy_text", copied.append)
    run_set.run.copyDetails()
    assert copied == ["It broke.\nline"]


def test_the_notifier_is_never_touched_from_a_core_thread(run_set: RunSet) -> None:
    control = ready(run_set)
    main = threading.get_ident()
    seen: list[int] = []
    run_set.run.stateChanged.connect(lambda: seen.append(threading.get_ident()))
    run_set.run.plots  # noqa: B018
    worker = threading.Thread(
        target=lambda: (
            control.show(
                state="running",
                busy=True,
                run="r1",
                experiment=REF,
                request=REQUEST,
                started=1.0,
            ),
            control.kwargs["on_points"]("r1", [{"vg": 1}]),
            control.kwargs["on_log"]("r1", {"text": "x"}),
        )
    )
    worker.start()
    worker.join()
    assert seen == []  # nothing ran on the worker thread
    until(lambda: run_set.run.view["state"] == "running", what="the view")
    assert seen and set(seen) == {main}


def test_a_project_change_clears_the_run(run_set: RunSet) -> None:
    control = ready(run_set)
    going(control, run_set, points=3)
    control.kwargs["on_log"]("r1", {"text": "x"})
    until(lambda: run_set.run.log.rowCount() == 1, what="the line")
    run_set.base.shell.leaveProject()
    assert run_set.run.leaving == "asking"  # a run goes: asked first
    run_set.run.leaveConfirm()
    control.show(state="stopped", busy=False, started=100.0)  # the run ends
    until(lambda: run_set.run.view["state"] == "idle", what="the reset")
    run = run_set.run
    assert (run.view["busy"], run.locked, run.view["points"], run.view["folder"], run.result, run.plots) == (
        False,
        False,
        0,
        "",
        {},
        [],
    )
    assert (
        run.log.rowCount() == 0
        and run.view["elapsed"] == -1.0
        and not run._watch.tick_timer.isActive()
    )
    _ = make_view


def test_a_failure_detail_is_given_as_ordered_facts() -> None:
    facts = view_module._detail_facts(
        {
            "traceback": "Traceback ...",
            "line": 12,
            "file": "/p/sweep.py",
            "message": "no signal",
            "type": "RuntimeError",
            "exit_code": None,
        }
    )
    assert facts == [
        {"code": "type", "value": "RuntimeError"},
        {"code": "message", "value": "no signal"},
        {"code": "file", "value": "/p/sweep.py"},
        {"code": "line", "value": "12"},
    ]
    assert view_module._detail_facts(None) == []
    assert view_module._detail_facts("plain text") == []


def test_a_log_line_shows_its_local_clock_time_not_the_raw_stamp(
    run_set: RunSet,
) -> None:
    from datetime import datetime

    stamp = "2026-12-09T19:36:41.825+00:00"
    control = ready(run_set)
    going(control, run_set, points=3)
    control.kwargs["on_log"]("r1", {"time": stamp, "text": "x"})
    log = run_set.run.log
    until(lambda: log.rowCount() == 1, what="the line")
    shown = log.data(log.index(0, 0), log.TIME)
    assert shown == datetime.fromisoformat(stamp).astimezone().strftime("%H:%M:%S")
