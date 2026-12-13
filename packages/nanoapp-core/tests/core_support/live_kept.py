"""What the live bench's kept-channel tests share: a bench of three lock-in channels, a finished
run's result, and the end of a loan."""

from nanoapp_core import bench
from nanoapp_core.runstate import RunResult, RunState

from core_support.lend import until
from core_support.roles import LIMITS, lockin, lockin_plugins


def result(kept, *, safe=True):
    return RunResult(
        run="r1",
        state=RunState.DONE,
        error=None,
        error_detail=None,
        safe=safe,
        not_safe=(),
        kept=kept,
    )


def finish(rig_, loan, outcome):
    loan.give_back(outcome)
    until(lambda: not rig_.view().lent, "the loan to end")


def lock_rig(make_rig):
    roles = bench.ProjectBench(
        {
            "lockin": bench.ProjectRole("lockin1:ref", {"max_frequency": 1000.0}),
            "sources": bench.ProjectRole(
                channels=tuple(
                    bench.ProjectChannel(f"lockin1:aux{n}", LIMITS) for n in (1, 2, 3)
                )
            ),
        }
    )
    bench_ = make_rig(
        instruments=[lockin()],
        roles=roles,
        simulated=True,
        plugins_=lockin_plugins(),
    ).open()
    bench_.connected("lockin1")
    # The state turns "connected" a moment before the connect operation is counted out,
    # and a lend meanwhile is refused "busy": wait for it to end (slow on Windows).
    agent = bench_.live.walks.agents["lockin1"]

    def settled():
        with bench_.live._lock:
            return not agent.ops

    until(settled, "the connect to end")
    return bench_


def keep_third(rig, value=0.7):
    """A finished run says it left aux3 kept at `value` (the instrument is not moved)."""
    loan = rig.live.loans.lend(["sources[2]"])
    finish(rig, loan, result({"sources[0]": {"value": value, "unit": "V"}}))
    assert rig.role("sources[2]").kept == (value, "V")
