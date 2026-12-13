"""A real finished run, made by the core's own command on a test plugin, listed and opened (M6 step 7a)."""

import json
import os
import subprocess
import sys
from pathlib import Path

from nanoapp_core.store import read_json

from tests.bridges_support import until
from tests.runs_support import PROJECT, paths, signals

pytest_plugins = ("tests.bridges_support", "tests.runs_support")

PLUGINS = (
    Path(__file__).resolve().parent.parent.parent
    / "packages"
    / "nanoapp-core"
    / "tests"
    / "plugins"
)
LIMITS = {"max_voltage": 10, "max_step": 0.5}


def write_bench(tmp_path: Path) -> Path:
    path = tmp_path / "bench.toml"
    text = [
        "[instruments.m]",
        'plugin = "file-source-meter"',
        f"address = {json.dumps(str(tmp_path / 'm'))}",
        "check_every = 0",
        "connect_timeout = 5",
        "[instruments.m.limits]",
        *(f"{key} = {value}" for key, value in LIMITS.items()),
        "[roles]",
        'gate = "m:a"',
        'drain = "m:b"',
    ]
    path.write_text("\n".join(text) + "\n", encoding="utf-8")
    return path


def test_a_run_the_core_made_is_listed_and_opened_with_its_table_plots_and_log(
    rig, tmp_path: Path, worker_token: str
) -> None:
    project = rig()
    data = project.bridges.context.data_folder.path
    done = subprocess.run(
        [
            sys.executable,
            "-m",
            "nanoapp_core",
            "run",
            "scenarios:scenarios:tagged",
            "--bench",
            str(write_bench(tmp_path)),
            "--plugins",
            str(PLUGINS),
            "--data",
            str(data),
            "--user",
            "u",
            "--project",
            PROJECT,
            "--name",
            "S12",
            "--sample",
            "chip 4",
            "--notes",
            "first\nsecond",
            "--set",
            "stop=1",
            "--set",
            "step=0.5",
        ],
        env={**os.environ, "UV_OFFLINE": "1", worker_token: "1"},
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        timeout=120,
    )
    assert done.returncode == 0, done.stderr
    project.reload()
    (row,) = project.runs.rows
    assert (
        row["outcome"] == "done"
        and row["points"] == 3
        and row["experiment"] == "Tagged"
    )
    assert (
        row["name"] == "S12" and row["sample"] == "chip 4" and row["notes"] == "first"
    )
    assert (
        row["tags"] == []
        and row["duration"]
        and row["parameters"].startswith("drain_v")
    )
    assert project.runs.total == 1 and paths(project.runs.rows) == [
        Path(row["folder"]).name
    ]
    project.runs.filter = "chip first"
    assert len(project.runs.rows) == 1
    project.runs.filter = ""
    folder = Path(row["folder"])
    assert project.open(folder) == []
    opened = project.runs.opened
    assert (
        opened["outcome"] == "done" and opened["points"] == 3 and opened["safe"] is True
    )
    assert opened["title"] == "Tagged" and opened["notes"] == "first\nsecond"
    assert [p["name"] for p in opened["parameters"]] == [
        "start",
        "stop",
        "step",
        "drain_v",
    ]
    assert [r["role"] for r in opened["roles"]] == ["gate", "drain"]
    assert opened["roles"][0]["limits"] and opened["roles"][0]["instrument"] == "m"
    assert opened["interrupted"] is False and opened["error"] == ""
    (plot,) = project.runs.plots
    assert (
        plot["feed"].count == 3
        and plot["feed"].xName == "Vg"  # the label the run recorded
        and plot["feed"].yName == "I"
    )
    assert project.runs.log and {
        "time",
        "level",
        "source",
        "text",
        "key",
        "args",
        "said",
    } == set(project.runs.log[0])
    # the notes written back are read by the core's own reader
    _, notes_done = signals(project.runs)
    project.runs.setNotes("changed")
    until(lambda: notes_done, what="the notes")
    assert read_json(folder / "run.json")["notes"] == "changed"
    # what the run exported by itself shows in "exports"; a new export joins it, never over it
    before = [item["name"] for item in opened["exports"]]
    refused, finished = signals(project.runs)
    project.runs.export("csv")
    until(lambda: refused or finished, what="the export")
    assert refused == []
    assert len(project.runs.opened["exports"]) == len(before) + 1
