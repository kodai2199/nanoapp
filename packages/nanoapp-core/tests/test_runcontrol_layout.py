"""`RunControl` and the layout of a run: the runner announces it and the control forwards it
to `on_layout` and on the view, the kept channel is the one the run bound (not the bench's
list order), the view says what the run left kept, and the layout is not shared mutably.
Real workers on file meters."""

from __future__ import annotations

from nanoapp_core.runcontrol import Pick, Request, RunControl
from nanoapp_core.runstate import RunState, RunResult
from core_support.lend import until
from core_support.live import WAIT
from types import SimpleNamespace


def keeps(name):
    return Request(f"keeps:keeps:{name}", {})


def test_the_layout_of_the_run_reaches_on_layout_and_the_view(control):
    b = control()
    run = b.rc.start(keeps("laid_out"))
    result = b.rc.wait(WAIT)
    assert result.state is RunState.DONE
    until(lambda: b.layouts, "the layout")
    ((got_run, layout),) = b.layouts
    assert got_run == run
    assert [c["name"] for c in layout["columns"]] == ["vg"]
    assert len(layout["plots"]) == 1
    assert b.rc.view().layout == layout


def test_a_run_without_a_layout_gives_none(control):
    b = control()
    b.rc.start(keeps("keeps_gate"))
    assert b.rc.wait(WAIT).state is RunState.DONE
    assert b.layouts == [] and b.rc.view().layout is None
    assert b.rc.view().experiment == "keeps:keeps:keeps_gate"


def test_a_raising_on_layout_is_logged_and_changes_nothing(control, caplog):
    b = control()

    def boom(run, layout):
        raise RuntimeError("window gone")

    b.rc._on_layout = boom
    b.rc.start(keeps("laid_out"))
    assert b.rc.wait(WAIT).state is RunState.DONE
    assert b.rc.view().layout is not None


def test_the_view_says_what_the_run_left_kept(control):
    b = control()
    assert b.rc.view().kept == ()
    request = Request(
        "keeps:keeps:keeps_gate",
        {"level": 0.5},
        roles={"gate": Pick("m:a", at_end="keep"), "drain": Pick("n:a")},
    )
    b.rc.start(request)
    result = b.rc.wait(WAIT)
    assert result.state is RunState.DONE and result.kept
    assert b.rc.view().kept == (("gate", "m:a", 0.5, "V"),)
    until(lambda: not b.rig.view().lent, "the loan to end")


def test_a_run_that_leaves_nothing_kept_says_so(control):
    b = control()
    b.rc.start(keeps("uses_drain"))
    assert b.rc.wait(WAIT).state is RunState.DONE
    assert b.rc.view().kept == ()


def test_the_view_of_a_failed_run_claims_no_kept_channel(control):
    b = control()
    request = Request(
        "keeps:keeps:keeps_then_fails",
        {"level": 0.5},
        roles={"gate": Pick("m:a", at_end="keep"), "drain": Pick("n:a")},
    )
    b.rc.start(request)
    result = b.rc.wait(WAIT)
    assert result.state is RunState.FAILED and result.safe
    assert b.rc.view().kept == ()  # the failed run brought it to zero
    until(lambda: not b.rig.view().lent, "the loan to end")


def holds(name, roles=None, **values):
    return Request(f"keeps:keeps:{name}", values, roles=roles)


def test_the_kept_channel_is_the_one_the_run_bound_not_the_benchs_list_order():
    bench = SimpleNamespace(roles={}, lists={"sources": (("a", "1"), ("b", "2"))})
    go = SimpleNamespace(loan=SimpleNamespace(bench=bench))
    result = RunResult(
        "r",
        RunState.DONE,
        None,
        None,
        True,
        (),
        kept={"sources[0]": {"value": 0.5, "unit": "V"}},
        bound={"sources[0]": "b:2"},
    )
    assert RunControl._kept_rows(go, result) == (("sources[0]", "b:2", 0.5, "V"),)


def test_a_kept_binding_the_run_did_not_bind_has_no_channel():
    go = SimpleNamespace(loan=None)
    result = RunResult(
        "r",
        RunState.DONE,
        None,
        None,
        True,
        (),
        kept={"gate": {"value": None, "unit": ""}},
    )
    assert RunControl._kept_rows(go, result) == (("gate", "", None, ""),)


def test_the_result_carries_what_the_run_bound(control):
    b = control()
    both = {"gate": Pick("m:a", at_end="keep"), "drain": Pick("n:a")}
    b.rc.start(holds("keeps_gate", both, level=0.5))
    result = b.rc.wait(WAIT)
    assert result.state is RunState.DONE
    assert result.bound == {"gate": "m:a", "drain": "n:a"}
    assert b.rc.view().kept == (("gate", "m:a", 0.5, "V"),)


def test_a_listener_or_a_view_cannot_change_the_layout_others_see(control):
    b = control()
    b.rc.start(holds("laid_out"))
    assert b.rc.wait(WAIT).state is RunState.DONE
    until(lambda: b.layouts, "the layout")
    ((_, given),) = b.layouts
    kept = b.rc.view().layout
    assert kept == given and kept is not given
    given["columns"].append({"name": "junk"})
    given["plots"].clear()
    assert [c["name"] for c in b.rc.view().layout["columns"]] == ["vg"]
    assert len(b.rc.view().layout["plots"]) == 1
    seen = b.rc.view().layout
    seen["columns"].clear()
    assert len(b.rc.view().layout["columns"]) == 1
