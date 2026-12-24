"""Exports: CSV, Feather and PNG of a run, the list of runs, and names that are never overwritten."""

from __future__ import annotations

import csv
import json
import logging
import math
import os
import struct
import subprocess
import sys
import textwrap
from pathlib import Path

import pyarrow.feather as feather
import pytest
from nanoapp_core import export as export_module
from nanoapp_core.export import (
    export,
    export_run_list,
    free_path,
)
from nanoapp_core.record import RecordWriter
from nanoapp_core.table import StoredRun, open_run, seal

STARTED = "2026-11-28T13:02:13.512+00:00"
COLUMNS = [
    {"name": "vg", "unit": "V"},
    {"name": "ids", "unit": "µA"},
    {"name": "flag", "unit": ""},
    {"name": "note", "unit": ""},
    {"name": "elapsed", "unit": "s"},
]
POINTS = [
    {"vg": 0.1, "ids": 1e-9, "flag": True, "note": "a", "elapsed": 0.0},
    {"vg": 0.2, "ids": math.nan, "flag": False, "note": "b,c", "elapsed": 0.5},
    {
        "vg": 0.30000000000000004,
        "ids": math.inf,
        "flag": True,
        "note": None,
        "elapsed": 1,
    },
    {"vg": None, "ids": -math.inf, "flag": None, "note": "Ω", "elapsed": 1.5},
]
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def make(folder: Path, *, points=POINTS, plots=(("vg", "ids"),), end=True) -> StoredRun:
    """A run in ``folder``: sealed when ``end``, else left running and opened as interrupted."""
    record = {
        "run": "r1",
        "name": "S12",
        "made_by": {"kind": "experiment", "name": "Transfer curve"},
        "source": {"bench": {}},
        "columns": COLUMNS,
        "plots": [list(p) for p in plots],
        "started": STARTED,
        "safe": True,
    }
    folder.mkdir(parents=True, exist_ok=True)
    writer = RecordWriter(folder, record)
    writer.points(list(points))
    if end:
        writer.close(state="done", ended=STARTED, safe=True)
        seal(folder, writer.record)
    else:
        for out in writer._outs:  # the process "died": run.json still says running
            out.close()
        writer._release()
    return open_run(folder)


def png_chunks(path: Path) -> dict[bytes, bytes]:
    """The chunks of a PNG file by type (the first of each), read with struct only."""
    data = path.read_bytes()
    assert data[:8] == PNG_SIGNATURE
    chunks: dict[bytes, bytes] = {}
    at = 8
    while at < len(data):
        (length,) = struct.unpack(">I", data[at : at + 4])
        kind = data[at + 4 : at + 8]
        chunks.setdefault(kind, data[at + 8 : at + 8 + length])
        at += 12 + length
    return chunks


def test_csv(tmp_path: Path) -> None:
    run = make(tmp_path / "run")
    (path,) = export(run, ["csv"])
    assert path == run.folder / "exports" / "points.csv"
    assert path.read_bytes().startswith(b"\xef\xbb\xbf")
    assert b"\r" not in path.read_bytes()
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    assert rows[0] == ["vg [V]", "ids [µA]", "flag", "note", "elapsed [s]"]
    assert rows[1:] == [
        ["0.1", "1e-09", "true", "a", "0.0"],
        ["0.2", "NaN", "false", "b,c", "0.5"],
        ["0.30000000000000004", "inf", "true", "", "1.0"],
        ["", "-inf", "", "Ω", "1.5"],
    ]


def test_files_keep_the_column_ids_whatever_the_labels_say(tmp_path: Path) -> None:
    """A label's subscript is for the screen and pictures: the files keep ids (spec Q2)."""
    names = {"vg": "V_g", "vds": "V_ds", "ids": "i_ds", "ig": "i_g"}
    units = {"vg": "V", "vds": "V", "ids": "A", "ig": "A"}
    columns = [{"name": n, "unit": units[n], "label": names[n]} for n in names]
    record = {
        "run": "r1",
        "name": "S12",
        "made_by": {"kind": "experiment", "name": "Gate-drain map"},
        "source": {"bench": {}},
        "columns": columns,
        "plots": [],
        "started": STARTED,
        "safe": True,
    }
    folder = tmp_path / "run"
    folder.mkdir()
    writer = RecordWriter(folder, record)
    writer.points([dict.fromkeys(names, 1.0)])
    writer.close(state="done", ended=STARTED, safe=True)
    seal(folder, writer.record)
    csv_path, feather_path = export(open_run(folder), ["csv", "feather"])
    assert csv_path.read_text("utf-8-sig").splitlines()[0] == (
        "vg [V],vds [V],ids [A],ig [A]"
    )
    assert feather.read_table(feather_path).schema.names == list(names)


def test_feather(tmp_path: Path) -> None:
    run = make(tmp_path / "run")
    (path,) = export(run, ["feather"])
    assert path == run.folder / "exports" / "points.feather"
    table = feather.read_table(path)
    expected = run.table()
    assert table.num_rows == 4
    assert table.schema.names == expected.schema.names
    assert table.column("vg").to_pylist() == expected.column("vg").to_pylist()
    assert table.column("flag").to_pylist() == [True, False, True, None]
    assert math.isnan(table.column("ids").to_pylist()[1])
    assert table.schema.field("ids").metadata[b"unit"] == "µA".encode()
    assert table.schema.field("flag").metadata[b"unit"] == b""
    assert json.loads(table.schema.metadata[b"nanoapp.run"])["run"] == "r1"


def test_a_file_takes_its_name_only_when_complete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nobody listing `exports/` meets a file empty or cut short, and a failed write leaves none."""
    run = make(tmp_path / "run")
    out = run.folder / "exports"
    seen: list[list[str]] = []
    real = feather.write_feather

    def watching(table, path, *args, **kwargs):
        real(table, path, *args, **kwargs)
        seen.append(sorted(p.name for p in out.iterdir() if not p.name.startswith(".")))
        raise OSError("disk full")

    monkeypatch.setattr(feather, "write_feather", watching)
    with pytest.raises(OSError):
        export(run, ["feather"])
    assert seen == [[]]  # written in full, still not under its name
    assert list(out.iterdir()) == []

    monkeypatch.setattr(feather, "write_feather", real)
    seen_csv: list[list[str]] = []
    real_cell = export_module._cell

    def cell(value: object) -> str:
        seen_csv.append(sorted(p.name for p in out.iterdir() if p.suffix == ".csv"))
        return real_cell(value)

    monkeypatch.setattr(export_module, "_cell", cell)
    export(run, ["csv"])
    assert seen_csv and all(names == [] for names in seen_csv)
    assert [p.name for p in out.iterdir()] == ["points.csv"]


def test_png_size_and_resolution(tmp_path: Path) -> None:
    run = make(tmp_path / "run")
    (path,) = export(run, ["png"])
    assert path == run.folder / "exports" / "vg-ids.png"
    chunks = png_chunks(path)
    width, height = struct.unpack(">II", chunks[b"IHDR"][:8])
    assert (width, height) == (1920, 1440)
    per_x, per_y, unit = struct.unpack(">IIB", chunks[b"pHYs"])
    assert (per_x, per_y, unit) == (11811, 11811, 1)


def test_png_of_text_column_and_empty_run(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    run = make(tmp_path / "text", plots=[("vg", "note")])
    with caplog.at_level(logging.WARNING, logger="nanoapp.core.export"):
        (path,) = export(run, ["png"])
    assert path.read_bytes().startswith(PNG_SIGNATURE)
    assert any("note" in r.getMessage() for r in caplog.records)
    empty = make(tmp_path / "empty", points=[])
    (path,) = export(empty, ["png"])
    assert png_chunks(path)[b"IHDR"][:8] == struct.pack(">II", 1920, 1440)


def test_empty_run_csv_and_feather(tmp_path: Path) -> None:
    run = make(tmp_path / "run", points=[])
    csv_path, feather_path = export(run, ["csv", "feather"])
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        assert list(csv.reader(f)) == [
            ["vg [V]", "ids [µA]", "flag", "note", "elapsed [s]"]
        ]
    assert feather.read_table(feather_path).num_rows == 0


def test_run_without_plots_gives_no_png(tmp_path: Path) -> None:
    run = make(tmp_path / "run", plots=[])
    assert export(run, ["png"]) == []


def test_free_path(tmp_path: Path) -> None:
    assert free_path(tmp_path, "points.csv") == tmp_path / "points.csv"
    (tmp_path / "Points.CSV").write_text("x", encoding="utf-8")
    assert free_path(tmp_path, "points.csv") == tmp_path / "points (2).csv"
    (tmp_path / "points (2).csv").write_text("x", encoding="utf-8")
    assert free_path(tmp_path, "points.csv") == tmp_path / "points (3).csv"
    assert free_path(tmp_path / "missing", "a.png") == tmp_path / "missing" / "a.png"


def test_out_folder_and_kinds_in_order(tmp_path: Path) -> None:
    run = make(tmp_path / "run")
    out = tmp_path / "chosen" / "deeper"
    paths = export(run, ["feather", "csv", "png"], out)
    assert [p.name for p in paths] == ["points.feather", "points.csv", "vg-ids.png"]
    assert {p.parent for p in paths} == {out}
    assert not (run.folder / "exports").exists()


def test_unknown_kind(tmp_path: Path) -> None:
    run = make(tmp_path / "run")
    with pytest.raises(ValueError, match=r"origin.*csv.*feather.*png"):
        export(run, ["csv", "origin"])
    assert not (run.folder / "exports").exists()


def test_interrupted_run_exports(tmp_path: Path) -> None:
    run = make(tmp_path / "run", end=False)
    assert run.record["state"] == "interrupted"
    paths = export(run, ["csv", "feather", "png"])
    assert len(paths) == 3
    with open(paths[0], encoding="utf-8-sig", newline="") as f:
        assert len(list(csv.reader(f))) == 5


ROWS = [
    {"run": "a", "ids": 1.5, "ok": True},
    {"run": "b", "sample": "S12", "ids": None},
    {"run": "c", "ok": False, "n": 3, "ids": math.nan},
]


def test_run_list_csv(tmp_path: Path) -> None:
    path = export_run_list(ROWS, tmp_path / "runs.csv", "csv")
    assert path == tmp_path / "runs.csv"
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    assert rows == [
        ["run", "ids", "ok", "sample", "n"],
        ["a", "1.5", "true", "", ""],
        ["b", "", "", "S12", ""],
        ["c", "NaN", "false", "", "3"],
    ]


def test_run_list_feather_and_free_name(tmp_path: Path) -> None:
    (tmp_path / "runs.feather").write_text("taken", encoding="utf-8")
    path = export_run_list(ROWS, tmp_path / "runs.feather", "feather")
    assert path == tmp_path / "runs (2).feather"
    assert (tmp_path / "runs.feather").read_text(encoding="utf-8") == "taken"
    table = feather.read_table(path)
    assert table.schema.names == ["run", "ids", "ok", "sample", "n"]
    assert table.column("run").to_pylist() == ["a", "b", "c"]
    assert table.column("sample").to_pylist() == [None, "S12", None]
    assert table.column("ok").to_pylist() == [True, None, False]
    assert table.column("n").to_pylist() == [None, None, 3]


def test_run_list_rejects_other_kinds(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="png"):
        export_run_list(ROWS, tmp_path / "runs.png", "png")


def test_run_list_of_nothing(tmp_path: Path) -> None:
    path = export_run_list([], tmp_path / "runs.csv", "csv")
    assert path.exists()


def test_the_system_fonts_are_never_listed() -> None:
    # On macOS that runs `system_profiler`, minutes on a fresh machine: the first export waited on it.
    script = textwrap.dedent(
        """
        import nanoapp_core.export
        import matplotlib.font_manager as fonts

        assert fonts.findSystemFonts() == []
        """
    )
    env = {k: v for k, v in os.environ.items() if k != "MPL_IGNORE_SYSTEM_FONTS"}
    done = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, env=env
    )
    assert done.returncode == 0, done.stderr


def test_pyplot_is_never_imported(tmp_path: Path) -> None:
    run = make(tmp_path / "run")
    script = textwrap.dedent(
        """
        import sys
        from nanoapp_core.export import export
        from nanoapp_core.table import open_run

        assert "matplotlib" not in sys.modules
        export(open_run(sys.argv[1]), ["csv", "feather"], None)
        assert "matplotlib" not in sys.modules
        export(open_run(sys.argv[1]), ["png"], None)
        assert "matplotlib" in sys.modules
        assert "matplotlib.pyplot" not in sys.modules
        """
    )
    done = subprocess.run(
        [sys.executable, "-c", script, str(run.folder)],
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr
