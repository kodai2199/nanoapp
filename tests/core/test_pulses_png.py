"""The pulses plugin's four plots, exported by the core (M9.2 D2, C4): one PNG each, drawn."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest
from nanoapp_sdk.transport.run_dispatch import _layout_payload

from nanoapp_core.export import export
from nanoapp_core.record import InstrumentsSnapshot, RecordWriter
from nanoapp_core.table import open_run, seal

PLOTS = (
    Path(__file__).resolve().parents[2] / "plugins" / "pulses" / "pulses" / "plots.py"
)
STARTED = "2026-12-18T10:00:00.000+00:00"


def layout_of(pulsed: str) -> dict:
    """What the pulses worker reports for the Pulsed channel answer: its columns and plots."""
    spec = importlib.util.spec_from_file_location("pulses_plots", PLOTS)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    layout = module.layout(SimpleNamespace(pulsed=pulsed)).check()
    return _layout_payload(layout)


@pytest.mark.parametrize(
    ("pulsed", "titles"),
    [
        ("gate", ["V_g and i_ds", "i_g", "V_g and i_ds, time", "i_g, time"]),
        ("drain", ["V_ds and i_ds", "i_g", "V_ds and i_ds, time", "i_g, time"]),
    ],
)
def test_the_four_plots_make_four_pngs(
    tmp_path: Path, pulsed: str, titles: list[str]
) -> None:
    declared = layout_of(pulsed)
    assert [
        p["title"]["en"] if isinstance(p["title"], dict) else p["title"]
        for p in declared["plots"]
    ] == titles
    columns = [*declared["columns"], {"name": "elapsed", "unit": "s"}]
    folder = tmp_path / "run"
    folder.mkdir()
    record = {
        "run": "r1",
        "name": "S1",
        "made_by": {"kind": "experiment", "name": "Pulses"},
        "columns": columns,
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
