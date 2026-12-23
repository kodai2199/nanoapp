"""A run holds its channels in a scope of its own, "<ref>#run": they stay in view, with
the run's kind, until what it left on them is recorded, whatever the page does."""

from core_support import filemeter
from core_support import live as support
from core_support.lend import until
from core_support.lend_run import two_rig
from core_support.runcontrol_rig import long_run
from core_support.runner import exp

SWEEP = exp("sweep")
CHANNELS = {"gate": "m:a", "drain": "n:a"}


def page(rig, scope=SWEEP):
    """The channels bound by the experiment's page alone."""
    rig.live.channels.bind_scope(scope, CHANNELS)
    rig.live.channels.unbind_scope("")


def after_lend(bundle, action):
    """`action` runs the moment the loan is granted, before the experiment starts."""
    lend = bundle.spy.lend

    def then(roles, **kwargs):
        loan = lend(roles, **kwargs)
        action()
        return loan

    bundle.spy.lend = then


def channels_shown(rig):
    return {r.name for r in rig.view().roles}


def test_page_closed_during_a_run_not_safe_is_recorded(control):
    bundle = control()
    rig = bundle.rig
    page(rig)

    def close_page():
        rig.live.channels.unbind_scope(SWEEP)
        rig.view()  # the window looks: what is at rest and unbound is let go

    after_lend(bundle, close_page)
    bundle.rc.start(long_run())
    bundle.voltage("n")  # the drain is at 0.1 V: from now on it cannot be set
    filemeter.set_flags(bundle.tmp_path / "n", fail=["set_voltage"])
    result = bundle.rc.wait(support.WAIT)
    assert not result.safe
    until(lambda: not rig.view().lent, "the loan to end")
    assert "n:a" in channels_shown(rig), rig.view()
    assert rig.live.channels.is_lost("n:a")
