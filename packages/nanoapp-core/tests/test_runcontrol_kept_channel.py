"""Review fixes of M6.4 step 6, batch C, in the core: the kept channel comes from what the
run bound (C1), the layout is not shared mutably (C5)."""

from types import SimpleNamespace

from nanoapp_core.runcontrol import Pick, Request, RunControl
from nanoapp_core.runstate import RunResult, RunState

from core_support.lend import until
from core_support.live import WAIT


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
