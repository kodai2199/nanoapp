"""How long one instrument call takes across worker processes.

Not a test (pytest does not collect it): run it from the repository root with
``uv run python packages/nanoapp-core/tests/call_time.py``. It prints one line and
exits 0 when the run ended done, 1 otherwise.

The `sweep` experiment of the scenarios plugin runs against the simulated source
meter. Counting: one call sets the drain voltage; then every point makes two calls
that cross to the instrument's worker, `gate.set_voltage` and `drain.measure_current`.
So the calls are 1 + 2 * points. What the driver's worker does inside one call (the
SDK reads the voltage before the first move of a channel) is not counted.
"""

import sys
import time
from pathlib import Path

from nanoapp_core import instrument_files
from nanoapp_core.runstate import RunState
from nanoapp_core.runner import Runner

REPO = Path(__file__).resolve().parents[3]
PLUGINS = [REPO / "plugins", Path(__file__).resolve().parent / "plugins"]
POINTS = 200
STEP = 0.01
# Generous limits: no move is larger than max_step, so no ramp steps are added.
INSTRUMENTS = {
    "instruments": {
        "smu": {
            "plugin": "sim-source-meter",
            "address": "SIM::1",
            "limits": {"max_voltage": 30, "max_step": 30, "step_delay": 0},
        }
    },
    "roles": {"gate": "smu:a", "drain": "smu:b"},
}


def main() -> int:
    points = []
    runner = Runner(
        PLUGINS,
        instrument_files.parse(INSTRUMENTS),
        on_event=lambda event: (
            points.extend(event.data["points"]) if event.kind == "points" else None
        ),
    )
    try:
        runner.connect("smu")  # the instrument's worker is not part of the time
        params = {"start": 0.0, "stop": (POINTS - 1) * STEP, "step": STEP}
        started = time.perf_counter()
        runner.start("scenarios:scenarios:sweep", params)
        result = runner.wait(300)
        seconds = time.perf_counter() - started
    finally:
        runner.close()  # also delivers the events still queued
    if result is None or result.state is not RunState.DONE:
        reason = "no end in time" if result is None else result.error or result.state
        print(f"the run did not end done: {reason}", file=sys.stderr)
        return 1
    if len(points) != POINTS:
        print(f"expected {POINTS} points, got {len(points)}", file=sys.stderr)
        return 1
    calls = 1 + 2 * POINTS
    print(
        f"{calls} instrument calls through worker processes in {seconds:.2f} s: "
        f"{1000 * seconds / calls:.2f} ms per call"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
