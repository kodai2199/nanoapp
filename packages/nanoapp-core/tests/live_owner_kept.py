"""A helper for the owner-dies test with a kept channel: opens a LiveInstruments, runs `keeps_gate`
on a loan (the gate ends kept on at 0.5 V), gives the loan back and blocks.

Arguments: instruments file, roles file (JSON: role -> channel), plugins folder. Prints `READY <pid>...` (the
driver workers) once the instruments show the gate kept, then waits for the test to kill it.
"""

import json
import sys
import threading
import time
from pathlib import Path

from nanoapp_core import plugins
from nanoapp_core.live import LiveInstruments
from core_support.rolenames import bind_roles
from nanoapp_core.runner import Runner, RunSettings

instruments_path, roles_path, plugin_folder = (Path(a) for a in sys.argv[1:4])
changed = threading.Event()
env = {"offline": True, "python": sys.executable}
live = LiveInstruments(
    instruments_path=instruments_path,
    plugins=plugins.find([plugin_folder]),
    simulated=False,
    on_change=lambda parts: changed.set(),
    env=env,
)


def until(predicate):
    deadline = time.monotonic() + 60
    while not predicate(live.view()):
        assert time.monotonic() < deadline, "timed out"
        changed.wait(0.1)
        changed.clear()


live.open()
bind_roles(live, json.loads(roles_path.read_text(encoding="utf-8")))
until(lambda v: v.instruments and v.instruments[0].state == "connected")
until(
    lambda v: all(
        r.can_set
        for r in v.roles
        if r.name in (live.role_names["gate"], live.role_names["drain"])
    )
)


def settled(view):
    # "connected" shows a moment before the connect is counted out; a lend then is refused
    # "busy" (slow on Windows)
    with live._lock:
        return not live.walks.agents["m1"].ops


until(settled)
loan = live.loans.lend(["gate", "drain"])
runner = Runner(
    [plugin_folder],
    loan.instrument_set,
    on_event=lambda e: e.run and loan.expect(e.run),
    instruments=loan.instruments,
    settings=RunSettings(env=env),
)
runner.start("keeps:keeps:keeps_gate", {"level": 0.5}, kept=loan.kept)
result = runner.wait(60)
runner.close()
loan.give_back(result)
until(
    lambda v: any(
        r.name == live.role_names["gate"] and r.kept == (0.5, "V") for r in v.roles
    )
)
print("READY", *live.pids(), flush=True)
time.sleep(3600)
