"""The run page's log on a real run: the same lines as the run's saved log (M6.2)."""

from pathlib import Path
from typing import Any

from nanoapp_core.record import read_log

from tests.bridges_support import gone, until
from tests.run_support import RunSet
from tests.bridges.test_bridges_run_real import REF, fill, rig

pytest_plugins = ("tests.bridges_support", "tests.run_support")


def shown(run: Any) -> list[tuple[str, str, str]]:
    """What the Log card holds: (level, source, text) of each row."""
    log = run.log
    return [
        tuple(str(log.data(log.index(row, 0), role)) for role in roles)
        for row in range(log.rowCount())
        for roles in [(log.LEVEL, log.SOURCE, log.TEXT)]
    ]


def test_a_real_run_shows_in_the_log_card_what_the_saved_log_holds(
    run_set: RunSet, worker_token: str
) -> None:
    bench = rig(run_set)
    pids = list(run_set.base.context.live_factory.live.pids())
    run_set.experiments.open(REF)
    until(lambda: run_set.run.experiment.get("ref") == REF, what="the form")
    fill(run_set, start="0", stop="1", step="0.5")
    ended: list[str] = []
    run_set.run.ended.connect(ended.append)
    run_set.run.start()
    until(lambda: ended, timeout=60, what="the ending")
    run = run_set.run
    folder = Path(run.view["folder"])
    until(lambda: not run.view["busy"], what="the run over")
    saved = [
        (line["level"], line["source"], line["message"])
        for line in read_log(folder / "log.jsonl")
    ]
    assert ("info", "core", "State: starting") in saved  # the file has the lines
    until(
        lambda: len(shown(run)) >= len(saved),
        what=f"the log card {shown(run)} of {saved}",
    )
    texts = [text for _level, _source, text in shown(run)]
    assert "State: starting" in texts and "State: done" in texts
    assert "Outputs brought to zero: gate 0.000 V, drain 0.000 V" in texts
    assert shown(run) == saved
    log = run.log
    keys = [str(log.data(log.index(row, 0), log.KEY)) for row in range(log.rowCount())]
    assert keys == [line.get("key") or "" for line in read_log(folder / "log.jsonl")]
    assert "outputs-zeroed" in keys  # the live card words it as the saved run does
    run_set.base.shell.leaveProject()
    until(lambda: not bench.active, what="left")
    assert gone(pids)
