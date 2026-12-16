"""What the tests of a loan's endings share: the readings a set of instruments is told, and a spy on the holds a loan makes."""

from nanoapp_core.runstate import RunResult, RunState

NOT_SAFE = RunResult("r", RunState.FAILED, "x", None, False, ("m: boom",))


def tell(rig, params, method="run.readings", name="m"):
    rig.live.instruments._noticed(name, method, params)


def notice(run="r1", channel="a", **fields):
    return {
        "run": run,
        "readings": [{"kind": "SourceMeter", "channel": channel, **fields}],
    }
