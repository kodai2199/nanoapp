"""Review fixes of M6.4 step 6, batch C, in the core: the held channel comes from what the
run bound (C1), the layout is not shared mutably (C5)."""

import importlib.util
from pathlib import Path
from types import SimpleNamespace

from nanoapp_core.runcontrol import Pick, Request, RunControl
from nanoapp_core.runner import RunResult
from nanoapp_core.runstate import RunState

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location(
    "runcontrol_for_fix6c", HERE / "test_runcontrol.py"
)
base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(base)
make_rig, token, control = base.make_rig, base.token, base.control
WAIT = base.WAIT


def holds(name, roles=None, **values):
    return Request(f"holds:holds:{name}", values, roles=roles)


def test_the_held_channel_is_the_one_the_run_bound_not_the_benchs_list_order():
    bench = SimpleNamespace(roles={}, lists={"sources": (("a", "1"), ("b", "2"))})
    go = SimpleNamespace(loan=SimpleNamespace(bench=bench))
    result = RunResult(
        "r",
        RunState.DONE,
        None,
        None,
        True,
        (),
        held={"sources[0]": {"value": 0.5, "unit": "V"}},
        bound={"sources[0]": "b:2"},
    )
    assert RunControl._held_rows(go, result) == (("sources[0]", "b:2", 0.5, "V"),)


def test_a_held_binding_the_run_did_not_bind_has_no_channel():
    go = SimpleNamespace(loan=None)
    result = RunResult(
        "r",
        RunState.DONE,
        None,
        None,
        True,
        (),
        held={"gate": {"value": None, "unit": ""}},
    )
    assert RunControl._held_rows(go, result) == (("gate", "", None, ""),)


def test_the_result_carries_what_the_run_bound(control):
    b = control()
    both = {"gate": Pick("m:a", at_end="hold"), "drain": Pick("n:a")}
    b.rc.start(holds("holds_gate", both, level=0.5))
    result = b.rc.wait(WAIT)
    assert result.state is RunState.DONE
    assert result.bound == {"gate": "m:a", "drain": "n:a"}
    assert b.rc.view().held == (("gate", "m:a", 0.5, "V"),)


def test_a_listener_or_a_view_cannot_change_the_layout_others_see(control):
    b = control()
    b.rc.start(holds("laid_out"))
    assert b.rc.wait(WAIT).state is RunState.DONE
    base.until(lambda: b.layouts, "the layout")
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
