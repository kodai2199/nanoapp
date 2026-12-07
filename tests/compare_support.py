"""Runs to compare, written the way the core writes them (M8 step 7b): a transfer curve with `vg`, `i` and
`ig`, swept there and back when asked, so a comparison has something to draw in both directions."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from nanoapp_core import table
from nanoapp_core.record import RecordWriter

from tests.runs_support import record_of, stamp

COLUMNS = [
    {
        "name": "vg",
        "unit": "V",
        "label": {"en": "Gate voltage", "it": "Tensione di gate"},
    },
    {"name": "i", "unit": "A"},
    {"name": "ig", "unit": "A"},
]
BACK = [0.0, 1.0, 2.0, 1.0, 0.0, 1.0, 2.0, 1.0, 0.0]  # two cycles, there and back
PLOTS = (
    {"x": "vg", "y": "i", "directions": True},
    {"x": "vg", "y": "ig"},
)


def compare_run(
    folder: Path,
    name: str,
    vds: float = 0.1,
    vg: list[float] | None = None,
    plots: tuple = PLOTS,
    scale: float = 1.0,
    **fields: Any,
) -> Path:
    """A finished run named `name` in `folder`: gate `vg` (default `BACK`), current `scale` x 1 nA per
    point, gate leakage a thousandth of it."""
    gate = BACK if vg is None else vg
    fields.setdefault("parameters", (("vds", vds, "V"),))
    record = record_of(
        name=name, plots=plots, started=stamp(0), ended=stamp(1), **fields
    )
    record["columns"] = COLUMNS
    state, ended = record.pop("state"), record.pop("ended")
    folder.mkdir(parents=True, exist_ok=True)
    writer = RecordWriter(folder, record)
    writer.points(
        [
            {"vg": v, "i": scale * 1e-9 * (k + 1), "ig": scale * 1e-12 * (k + 1)}
            for k, v in enumerate(gate)
        ]
    )
    final = writer.close(state=state, ended=ended)
    table.seal(folder, final)
    return folder
