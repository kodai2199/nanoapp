"""What the tests of a run on a lent instruments share: a set of instruments with two meters, a borrowed runner, and the ways a run ends."""

from nanoapp_core.runner import SaveTo
from core_support.live import WAIT
from core_support import filemeter
from core_support import live as support
from core_support.lend import BOTH, instruments_rig, until
from core_support.crashes import LONG
from core_support.live import project
from core_support.runner import SLOW, exp
from core_support.saving import USER


def save_to(tmp_path, name="e"):
    return SaveTo(
        tmp_path / "data" / "Project", user=USER, project_name="Project", name=name
    )


def two_rig(make_rig, tmp_path, limits=SLOW, **kwargs):
    """gate on meter m, drain on meter n: both connected, the instruments reading."""
    roles = project(gate=("m:a", limits), drain=("n:a", limits))
    rig = instruments_rig(make_rig, tmp_path, names=("m", "n"), roles=roles, **kwargs)
    rig.connected("m", "n")
    rig.wait_until(
        lambda v: rig.role("drain").readings[0].value is not None,
        what="the second reading",
    )
    return rig


def wait_for_voltage(tmp_path, name="m"):
    until(
        lambda: any(volts for _, volts in filemeter.voltages(tmp_path / name)),
        "the experiment to set a voltage",
    )


def back_to_normal(
    rig, loan, runner, result, *, same_pids, calls_=None, names=("m", "n")
):
    """What every ending owes the instruments: the instruments connected, the instruments reading."""
    runner.close()  # a borrowed runner leaves them open
    for name in names:
        until(
            lambda: rig.instrument_view(name).state == "connected", f"{name} connected"
        )
    loan.give_back(result)
    until(lambda: not rig.view().lent, "the loan to end")
    for role in BOTH:
        rig.wait_until(
            lambda v, role=role: rig.role(role).readings[0].value is not None,
            what=f"the instruments to read {role} again",
        )
    if same_pids is not None:
        assert rig.live.pids() == same_pids
    if calls_ is not None:
        assert calls_ == []


def end_driver_killed(rig, tmp_path, runner, token_):
    runner.start(exp("sweep"), LONG)
    wait_for_voltage(tmp_path)
    support.kill(rig.live.pids()[0])
    return runner.wait(WAIT)
