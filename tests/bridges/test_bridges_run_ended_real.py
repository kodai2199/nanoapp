"""After a real run ends the form is checked again: no "run-active" blocker stays and Start is live."""

from tests.bridges_support import gone, until
from tests.run_support import RunSet
from tests.bridges.test_bridges_run_real import REF, fill, rig

pytest_plugins = ("tests.bridges_support", "tests.run_support")


def test_the_run_blocker_clears_when_a_real_run_ends(
    run_set: RunSet, worker_token: str
) -> None:
    bench = rig(run_set)
    pids = list(run_set.base.context.live_factory.live.pids())
    run_set.experiments.open(REF)
    until(lambda: run_set.run.experiment.get("ref") == REF, what="the form")
    fill(run_set, start="0", stop="1", step="0.5")
    run = run_set.run
    ended: list[str] = []
    run.ended.connect(ended.append)
    run.start()
    until(lambda: ended, timeout=60, what="the ending")
    until(lambda: not run.view["busy"], what="the run over")
    until(
        lambda: run.canStart and not run.blocker,
        what=f"Start live again (blocker {dict(run.blocker)})",
    )
    run_set.base.shell.leaveProject()
    until(lambda: not bench.active, what="left")
    assert gone(pids)
