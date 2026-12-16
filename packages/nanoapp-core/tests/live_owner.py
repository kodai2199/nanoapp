"""A helper for the owner-dies test: opens a LiveInstruments, sets a channel to 2 V and blocks.

Arguments: instruments file, roles file (JSON: role -> channel), plugins folder. Prints `READY <pid> ...` (the
driver workers) once the channel is at 2 V, then waits for the test to kill it.
"""

import json
import sys
import threading
import time
from pathlib import Path

from nanoapp_core import plugins
from nanoapp_core.live import LiveInstruments
from core_support.rolenames import bind_roles

instruments_path, roles_path, plugin_folder = (Path(a) for a in sys.argv[1:4])
changed = threading.Event()
live = LiveInstruments(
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


live.open()
bind_roles(live, json.loads(roles_path.read_text(encoding="utf-8")))
until(lambda v: v.instruments and v.instruments[0].state == "connected")


def gate(v):
    return next(r for r in v.roles if r.name == live.role_names["gate"])


until(lambda v: gate(v).can_set)
live.walks.set("gate", "2")
until(lambda v: gate(v).walk is None and gate(v).readings[0].value == 2.0)
print("READY", *live.pids(), flush=True)
time.sleep(3600)
