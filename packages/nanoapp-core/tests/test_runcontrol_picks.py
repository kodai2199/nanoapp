"""`RunControl` with a request that carries picks (M6.4 F3, F8, F9): the check, the lend of
only the picked channels, the ending a pick names, the take-over of a kept channel, and the
worker's form and confirm. Real workers on file meters."""

import importlib.util
from pathlib import Path

import pytest
from nanoapp_core.errors import RunRefused
from nanoapp_core.runcontrol import Pick, Request
from nanoapp_core.runstate import RunState

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location(
    "runcontrol_for_picks", HERE / "test_runcontrol.py"
)
base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(base)
make_rig, token, control = base.make_rig, base.token, base.control
short_waits = base.short_waits
WAIT = base.WAIT


def keeps(name, roles=None, **values):
    return Request(f"keeps:keeps:{name}", values, roles=roles)


def test_a_pick_that_does_not_fit_is_a_problem_in_check_and_refuses_start(control):
    b = control()
    request = keeps("keeps_gate", {"gate": Pick("m:zz"), "drain": Pick("n:a")})
    _, problems, blockers = b.rc.check(request)
    assert list(problems) == ["gate"] and problems["gate"][0] == "bad-pick"
    assert blockers == ()
    with pytest.raises(RunRefused) as caught:
        b.rc.start(request)
    assert "gate" in caught.value.problems
    assert b.spy.loans == []  # nothing was lent


def test_a_run_with_picks_ends_as_the_pick_says_and_the_next_one_takes_over(control):
    b = control()
    both = {"gate": Pick("m:a", at_end="keep"), "drain": Pick("n:a")}
    request = keeps("keeps_gate", both, level=0.5)
    assert b.rc.check(request)[1:] == ({}, ())
    b.rc.start(request)
    result = b.rc.wait(WAIT)
    assert result.state is RunState.DONE and result.safe
    assert result.kept == {"gate": {"value": 0.5, "unit": "V"}}
    base.until(lambda: not b.rig.view().lent, "the loan to end")
    # the gate is kept: a run that uses it takes it over, and lends only what it picks
    again = keeps("uses_gate", {"gate": Pick("m:a")}, level=0.2)
    assert [x.code for x in b.rc.check(again)[2]] == []
    b.rc.start(again)
    result = b.rc.wait(WAIT)
    assert result.state is RunState.DONE and result.started_kept == ("gate",)
    assert b.spy.loans[-1].bench.roles.keys() == {"gate"}


def test_a_run_of_one_role_lends_only_that_role(control):
    b = control()
    request = keeps("uses_drain", {"drain": Pick("n:a")})
    assert b.rc.check(request)[1:] == ({}, ())
    b.rc.start(request)
    assert b.rc.wait(WAIT).state is RunState.DONE
    assert b.spy.loans[-1].bench.roles.keys() == {"drain"}


def test_the_form_and_confirm_go_through_the_experiments_worker_and_close_ends_it(
    control,
):
    b = control()
    ok = keeps("keeps_gate", {"gate": Pick("m:a"), "drain": Pick("n:a")})
    assert b.rc.form(ok).ok
    (pid,) = b.rc._forms.pids()
    refused = b.rc.form(keeps("refused", {"gate": Pick("m:a"), "drain": Pick("n:a")}))
    assert [p["field"] for p in refused.problems] == ["level"] and not refused.ok
    assert b.rc.confirm(ok).problems == ()
    pids = b.rc._forms.pids()
    assert pid in pids and len(pids) == 2  # one worker for each experiment, reused
    b.rc.close(5)
    assert b.rc._forms.pids() == []
    for each in pids:
        base.until(
            lambda each=each: not base.support.alive(each), "a form worker to end"
        )
