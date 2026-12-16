"""What the lend tests share: a live instruments on file meters, and the fixtures that watch the instruments' traffic and give every loan back."""

import time

import pytest

from core_support import live as support
from core_support.live import FULL, WAIT, instrument, project
from nanoapp_core.errors import Refused

BOTH = ["gate", "drain"]


def until(predicate, what="the condition", timeout=WAIT):
    """Poll `predicate` until it holds (a deadline, never a fixed wait)."""
    deadline = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < deadline, f"timed out waiting for {what}"
        time.sleep(0.01)


def connected(rig, *names):
    """Wait for `names` to show connected and for their connect operations to end: a loan
    refuses "busy" an instrument whose operation is still under way, as it is just after."""
    rig.connected(*names)
    until(
        lambda: all(rig.live.walks.agents[n].ops == 0 for n in names),
        "the connect operations to end",
    )


def refusal(call, *args, **kwargs):
    """The code `call` is refused with."""
    with pytest.raises(Refused) as caught:
        call(*args, **kwargs)
    return caught.value.problem.code


def refused(call, *args):
    """The problem `call` is refused with."""
    with pytest.raises(Refused) as caught:
        call(*args)
    return caught.value.problem


def instruments_rig(
    make_rig, tmp_path, *, names=("m",), roles=None, used=None, **kwargs
):
    """A live instruments on file meters, connected, its readings really ticking."""
    kwargs.setdefault("waits", support.Waits("real"))
    if roles is None:
        roles = project(gate=("m:a", FULL), drain=("m:b", FULL))
    rig = make_rig(
        instruments=[instrument(tmp_path, name) for name in names],
        roles=roles,
        **kwargs,
    ).open()
    connected(rig, *(used or names))  # an instrument no role uses stays off
    rig.wait_until(
        lambda v: rig.role("gate").readings[0].value is not None, what="a first reading"
    )
    return rig
