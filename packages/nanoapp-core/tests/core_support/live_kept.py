"""What the live instruments' kept-channel tests share: a set of instruments of three lock-in channels, a finished
run's result, and the end of a loan."""

from core_support.rolespec import Role, RoleChannel, Roles
from nanoapp_core.runstate import RunResult, RunState

from core_support.lend import until
from core_support.roles import LIMITS, REF_LIMITS, lockin, lockin_plugins


def result(kept, *, safe=True, left=None):
    """A run's result; by default both source meters not kept were walked to 0."""
    if left is None:
        left = {name: 0.0 for name in ("gate", "drain") if name not in kept}
    return RunResult(
        run="r1",
        state=RunState.DONE,
        error=None,
        error_detail=None,
        safe=safe,
        not_safe=(),
        kept=kept,
        left=left,
    )


def finish(rig_, loan, outcome):
    loan.give_back(outcome)
    until(lambda: not rig_.view().lent, "the loan to end")


def lock_rig(make_rig):
    roles = Roles(
        {
            "lockin": Role("lockin1:ref", REF_LIMITS),
            "sources": Role(
                channels=tuple(
                    RoleChannel(f"lockin1:aux{n}", LIMITS) for n in (1, 2, 3)
                )
            ),
        }
    )
    instruments_ = make_rig(
        instruments=[lockin()],
        roles=roles,
        simulated=True,
        plugins_=lockin_plugins(),
    ).open()
    instruments_.connected("lockin1")
    # The state turns "connected" a moment before the connect operation is counted out,
    # and a lend meanwhile is refused "busy": wait for it to end (slow on Windows).
    agent = instruments_.live.walks.agents["lockin1"]

    def settled():
        with instruments_.live._lock:
            return not agent.ops

    until(settled, "the connect to end")
    return instruments_


def keep_third(rig, value=0.7):
    """A finished run says it left aux3 kept at `value` (the instrument is not moved)."""
    loan = rig.live.loans.lend(["sources[2]"])
    finish(rig, loan, result({"sources[0]": {"value": value, "unit": "V"}}))
    assert rig.role("sources[2]").kept == (value, "V")
