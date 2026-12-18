"""The pulses plugin's four plots, exported by the core (M9.2 D2, C4): one PNG each, drawn."""

from __future__ import annotations

import tomllib
from pathlib import Path

from nanoapp_core.export import export
from nanoapp_core.record import InstrumentsSnapshot, RecordWriter
from nanoapp_core.table import open_run, seal

PLUGIN = Path(__file__).resolve().parents[2] / "plugins" / "pulses" / "pyproject.toml"
STARTED = "2026-12-18T10:00:00.000+00:00"


def test_the_four_plots_make_four_pngs(tmp_path: Path) -> None:
    declared = tomllib.loads(PLUGIN.read_text(encoding="utf-8"))["tool"]["nanoapp"][
        "declared"
    ][0]
    folder = tmp_path / "run"
    folder.mkdir()
    record = {
        "run": "r1",
        "name": "S1",
        "made_by": {"kind": "experiment", "name": "Pulses"},
        "columns": declared["columns"],
        "plots": declared["plots"],
        "started": STARTED,
        "source": {"bench": InstrumentsSnapshot(safe=True).to_json()},
    }
    writer = RecordWriter(folder, record)
    writer.points(
        [
            {
                "point": n + 1,
                "repeat": n // 3 + 1,
                "row": n % 3 + 1,
                "vg": float(n % 3),
                "vds": 0.1,
                "vg_read": float(n % 3),
                "vds_read": 0.1,
                "ids": 1e-6 * n,
                "ig": 1e-9 * n,
                "t_set": 0.5 * n,
                "elapsed": 0.5 * n + 0.1,
            }
            for n in range(6)
        ]
    )
    writer.close(state="done", ended=STARTED, safe=True)
    seal(folder, writer.record)
    names = [p.name for p in export(open_run(folder), ["png"])]
    assert len(names) == 4 and all(n.endswith(".png") for n in names)
    assert len(set(names)) == 4
