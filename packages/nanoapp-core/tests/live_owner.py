"""A helper for the owner-dies test: opens a LiveBench, sets a channel to 2 V and blocks.

Arguments: instruments file, roles file (JSON: role -> channel), plugins folder. Prints `READY <pid> ...` (the
driver workers) once the channel is at 2 V, then waits for the test to kill it.
"""

import json
import sys
import threading
import time
from pathlib import Path

from nanoapp_core import plugins
from nanoapp_core.live import LiveBench
from nanoapp_core.live.records import _Held

instruments_path, roles_path, plugin_folder = (Path(a) for a in sys.argv[1:4])
changed = threading.Event()
live = LiveBench(
    instruments_path=instruments_path,
    plugins=plugins.find([plugin_folder]),
    simulated=False,
    on_change=lambda parts: changed.set(),
    env={"offline": True, "python": sys.executable},
)


def until(predicate):
    deadline = time.monotonic() + 60
    while not predicate(live.view()):
        assert time.monotonic() < deadline, "timed out"
        changed.wait(0.1)
        changed.clear()


live.channels.project = {
    role: _Held(channel)
    for role, channel in json.loads(roles_path.read_text(encoding="utf-8")).items()
}
live.open()
until(lambda v: v.instruments and v.instruments[0].state == "connected")


def gate(v):
    return next(r for r in v.roles if r.name == "gate")


until(lambda v: gate(v).can_set)
live.walks.set("gate", "2")
until(lambda v: gate(v).walk is None and gate(v).readings[0].value == 2.0)
print("READY", *live.pids(), flush=True)
time.sleep(3600)
