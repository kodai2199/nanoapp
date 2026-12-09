"""`RunControl` forwards the layout the runner announces (M6.4 step 6e): to `on_layout`
and on the view. Real workers on file meters."""

import importlib.util
from pathlib import Path

from nanoapp_core.runcontrol import Pick, Request
from nanoapp_core.runstate import RunState

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location(
    "runcontrol_for_layout", HERE / "test_runcontrol.py"
)
base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(base)
make_rig, token, control = base.make_rig, base.token, base.control
WAIT = base.WAIT


def keeps(name):
    return Request(f"keeps:keeps:{name}", {})


def test_the_layout_of_the_run_reaches_on_layout_and_the_view(control):
    b = control()
    run = b.rc.start(keeps("laid_out"))
    result = b.rc.wait(WAIT)
    assert result.state is RunState.DONE
    base.until(lambda: b.layouts, "the layout")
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
    base.until(lambda: not b.rig.view().lent, "the loan to end")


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
    base.until(lambda: not b.rig.view().lent, "the loan to end")
