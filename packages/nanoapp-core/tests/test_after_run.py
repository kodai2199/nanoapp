"""After a run: the exports the settings asks for, and what the PNG draws."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from matplotlib.figure import Figure
from nanoapp_core.export import after_run, export
from nanoapp_core.record import Bench, RecordWriter
from nanoapp_core.table import open_run, seal

STARTED = "2026-11-28T13:02:13.512+00:00"
COLUMNS = [
    {"name": "vg", "unit": "V"},
    {"name": "ids", "unit": "A"},
    {"name": "elapsed", "unit": "s"},
]
POINTS = [
    {"vg": 0.0, "ids": 0.0, "elapsed": 0.0},
    {"vg": 1.0, "ids": -1e-6, "elapsed": 1.0},
    {"vg": 2.0, "ids": 1e-5, "elapsed": 2.0},
]


def make(folder: Path, *, plots, instruments=None) -> Path:
    record = {
        "run": "r1",
        "name": "S12",
        "made_by": {"kind": "experiment", "name": "Transfer curve"},
        "columns": COLUMNS,
        "plots": plots,
        "started": STARTED,
        "source": {"bench": Bench(safe=True).to_json()},
    }
    if instruments is not None:
        record["source"]["bench"]["instruments"] = instruments
    folder.mkdir(parents=True)
    writer = RecordWriter(folder, record)
    writer.points(POINTS)
    writer.close(state="done", ended=STARTED, safe=True)
    seal(folder, writer.record)
    return folder


@pytest.fixture
def figures(monkeypatch) -> list[Figure]:
    """The figures the PNG exporter saves, to look at what was drawn."""
    seen: list[Figure] = []
    original = Figure.savefig

    def savefig(self, *args, **kwargs):
        seen.append(self)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Figure, "savefig", savefig)
    return seen


def test_after_run_writes_each_kind_and_returns_the_files(tmp_path) -> None:
    folder = make(tmp_path / "run", plots=[["vg", "ids"]])
    written, problems = after_run(folder, ["csv", "png"])
    assert problems == []
    assert [p.name for p in written] == ["points.csv", "vg-ids.png"]
    assert all(p.parent == folder / "exports" and p.is_file() for p in written)


def test_a_kind_that_fails_is_a_sentence_and_a_log_line(tmp_path) -> None:
    folder = make(tmp_path / "run", plots=[["vg", "ids"]])
    before = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    written, problems = after_run(folder, ["nope", "csv"])
    assert [p.name for p in written] == ["points.csv"]  # the others still go
    (text,) = problems
    assert text.startswith("Export to nope failed: ") and "\n" not in text
    lines = (folder / "log.jsonl").read_text(encoding="utf-8").splitlines()
    assert any(json.loads(line)["message"] == text for line in lines)
    after = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    assert (after["state"], after["source"]) == (before["state"], before["source"])


def test_a_folder_that_is_not_a_run_never_raises(tmp_path) -> None:
    written, problems = after_run(tmp_path / "nothing", ["csv", "png"])
    assert written == []
    assert len(problems) == 2 and all("failed" in p for p in problems)


def test_no_kinds_is_nothing_to_do(tmp_path) -> None:
    folder = make(tmp_path / "run", plots=[])
    assert after_run(folder, []) == ([], [])
    assert not (folder / "exports").exists()


def test_a_plot_may_be_a_pair_or_a_mapping(tmp_path, figures) -> None:
    folder = make(
        tmp_path / "run",
        plots=[
            ["vg", "ids"],
            {"x": "vg", "y": "elapsed"},
            {"x": "elapsed", "y": "ids"},
        ],
    )
    paths = export(open_run(folder), ["png"])
    assert [p.name for p in paths] == [
        "vg-ids.png",
        "vg-elapsed.png",
        "elapsed-ids.png",
    ]
    for fig in figures:
        axes = fig.axes[0]
        assert (axes.get_xscale(), axes.get_yscale()) == ("linear", "linear")


def test_a_log_axis_draws_absolute_values_and_drops_zero(tmp_path, figures) -> None:
    folder = make(tmp_path / "run", plots=[{"x": "vg", "y": "ids", "log_y": True}])
    export(open_run(folder), ["png"])
    (axes,) = figures[0].axes
    assert axes.get_yscale() == "log" and axes.get_xscale() == "linear"
    (line,) = axes.get_lines()
    assert list(line.get_xdata()) == [1.0, 2.0]
    assert list(line.get_ydata()) == [1e-6, 1e-5]  # |-1e-6|; the zero is not shown
    assert any("1 point" in t.get_text() for t in axes.texts)
    assert axes.get_ylabel().startswith("|ids|")


def test_log_x_and_nothing_dropped_has_no_note(tmp_path, figures) -> None:
    folder = make(tmp_path / "run", plots=[{"x": "elapsed", "y": "vg", "log_x": True}])
    export(open_run(folder), ["png"])
    (axes,) = figures[0].axes
    assert axes.get_xscale() == "log"
    assert len(axes.texts) == 1  # elapsed 0.0 is dropped
    folder = make(tmp_path / "run2", plots=[{"x": "vg", "y": "ids", "log_y": False}])
    export(open_run(folder), ["png"])
    assert len(figures[1].axes[0].texts) == 0


def test_a_plot_that_is_neither_is_skipped(tmp_path, figures) -> None:
    folder = make(tmp_path / "run", plots=["vg", {"x": "vg"}, ["vg", "ids"]])
    paths = export(open_run(folder), ["png"])
    assert [p.name for p in paths] == ["vg-ids.png"]


def test_the_title_says_simulated_when_any_instrument_is(tmp_path, figures) -> None:
    plots = [["vg", "ids"]]
    both = [{"name": "smu1", "simulated": False}, {"name": "smu2", "simulated": True}]
    for name, instruments, expected in (
        ("a", both, True),
        ("b", [{"name": "smu1", "simulated": False}], False),
        ("c", [{"name": "smu1"}], False),  # an older record says nothing
        ("d", None, False),
    ):
        folder = make(tmp_path / name, plots=plots, instruments=instruments)
        export(open_run(folder), ["png"])
        title = figures[-1].axes[0].get_title()
        assert title.endswith("(simulated)") is expected, (name, title)
        assert "Transfer curve" in title


def test_the_cli_says_the_folder_then_the_files_then_the_warnings_in_order(
    tmp_path, monkeypatch, capsys
) -> None:
    from types import SimpleNamespace

    from nanoapp_core import cli

    seen = []

    def fake_after_run(folder, kinds):
        seen.append((folder, kinds))
        return [tmp_path / "a.csv", tmp_path / "b.png"], [
            "first went wrong",
            "second too",
        ]

    monkeypatch.setattr(cli.export_module, "after_run", fake_after_run)
    user = SimpleNamespace(settings=SimpleNamespace(export_after_run=("csv", "png")))
    cli._after_save(tmp_path, user)
    out, err = capsys.readouterr()
    assert seen == [(tmp_path, ("csv", "png"))]
    assert out.splitlines() == [
        f"run folder: {tmp_path}",
        f"exported: {tmp_path / 'a.csv'}",
        f"exported: {tmp_path / 'b.png'}",
    ]
    assert err.splitlines() == ["warning: first went wrong", "warning: second too"]
