"""`RunControl` with a request that carries picks (M6.4 F3, F8, F9): the check, the lend of
only the picked channels, the at_end a pick names, the take-over of a kept channel, and the
worker's form and confirm. Real workers on file meters."""

import pytest
from nanoapp_core.runcontrol import Pick, Request
from nanoapp_core.errors import RunRefused
from nanoapp_core.runstate import RunState
from nanoapp_sdk.spec import RoleSpec

from core_support.lend import until
from core_support.live import WAIT
from core_support.runner import alive


pytestmark = pytest.mark.usefixtures("short_waits")


def keeps(name, roles=None, **values):
    return Request(f"keeps:keeps:{name}", values, roles=roles)


def test_a_pick_that_does_not_fit_is_a_problem_in_check_and_refuses_start(control):
    b = control()
    request = keeps("keeps_gate", {"gate": Pick("m:zz"), "drain": Pick("n:a")})
    _, problems, blockers = b.rc.check(request)
    assert list(problems) == ["gate"] and problems["gate"].code == "not-on-instruments"
    assert blockers == ()
    with pytest.raises(RunRefused) as caught:
        b.rc.start(request)
    assert "gate" in caught.value.problems
    assert b.spy.lent == []  # nothing was lent


def test_a_run_with_picks_ends_as_the_pick_says_and_the_next_one_takes_over(control):
    b = control()
    both = {"gate": Pick("m:a", at_end="keep"), "drain": Pick("n:a")}
    request = keeps("keeps_gate", both, level=0.5)
    assert b.rc.check(request)[1:] == ({}, ())
    b.rc.start(request)
    result = b.rc.wait(WAIT)
    assert result.state is RunState.DONE and result.safe
    assert result.kept == {"gate": {"value": 0.5, "unit": "V"}}
    until(lambda: not b.rig.view().lent, "the loan to end")
    # the gate is kept: a run that uses it takes it over, and lends only what it picks
    again = keeps("uses_gate", {"gate": Pick("m:a")}, level=0.2)
    assert [x.code for x in b.rc.check(again)[2]] == []
    b.rc.start(again)
    result = b.rc.wait(WAIT)
    assert result.state is RunState.DONE and result.started_kept == ("gate",)
    assert b.spy.lent[-1].instrument_set.roles.keys() == {"gate"}


def test_a_run_of_one_role_lends_only_that_role(control):
    b = control()
    request = keeps("uses_drain", {"drain": Pick("n:a")})
    assert b.rc.check(request)[1:] == ({}, ())
    b.rc.start(request)
    assert b.rc.wait(WAIT).state is RunState.DONE
    assert b.spy.lent[-1].instrument_set.roles.keys() == {"drain"}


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
        until(lambda each=each: not alive(each), "a form worker to end")


def test_the_form_check_reads_the_facts_of_the_pick(control):
    b = control()
    (problem,) = b.rc.form(keeps("facts", {"gate": Pick("m:a")})).problems
    assert problem["message"].startswith("File source meter|{'spare': False}|")


def test_a_request_with_picks_takes_no_channel_from_the_experiments_page(control):
    """A role the request names no channel for stays empty, whatever the page has bound since."""
    b = control()
    ref = "keeps:keeps:keeps_gate"
    decls = [RoleSpec(n, "SourceMeter", ("set_voltage",)) for n in ("gate", "drain")]
    b.rig.live.channels.bind_scope(ref, {"gate": "m:a", "drain": "n:a"}, decls)
    for roles in ({"drain": Pick("n:a")}, {"gate": None, "drain": Pick("n:a")}):
        with pytest.raises(RunRefused):
            b.rc.start(keeps("keeps_gate", roles))
    assert b.spy.lent == []
