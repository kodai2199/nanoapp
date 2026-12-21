"""F25, the author's way (M6 step 10, part A): copy the first-party `plugins/fet-sweeps`
into a temporary plugin folder given through the app's context, change its `@experiment`
declaration (a default and a maximum, a new parameter, a fourth Plot), run
`python -m nanoapp_sdk sync` in the copy's own environment, `Experiments.reload()`: the page
shows the field and the limit, the plot chooser has four entries and a run records the new
parameter. No file but the plugin's one source file is edited (the manifest is written by sync).

Real workers; the environments are built offline from the workspace's SDK."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt

from core_support import live as core_live
from nanoapp.bridges import AppContext
from nanoapp_core import environments
from nanoapp_core.names import plain_text
from nanoapp_core.runcontrol import RunControl
from nanoapp_core.runner import RunSettings
from tests.bridges_support import gone, until, worker_token  # noqa: F401
from tests.conftest import ShownApp
from tests.screens.test_instruments_screen_flow import SLOW, Start, fresh_context
from tests.screens.test_whole_flow import Whole

pytest_plugins = ("tests.bridges_support",)

REPO = Path(__file__).resolve().parent.parent.parent


def author_context(root: Path) -> tuple[AppContext, Path]:
    """The app's context with a plugin folder of its own: the simulated source meter (linked)
    and a copy of the transfer curve beside the SDK it points to (`../../packages`)."""
    plugins = root / "app" / "plugins"
    plugins.mkdir(parents=True)
    (plugins / "sim-source-meter").symlink_to(REPO / "plugins" / "sim-source-meter")
    # the analyses the transfer curve suggests are another plugin's: it must be there
    (plugins / "fet-analyses").symlink_to(REPO / "plugins" / "fet-analyses")
    (root / "app" / "packages").mkdir()
    (root / "app" / "packages" / "nanoapp-sdk").symlink_to(
        REPO / "packages" / "nanoapp-sdk"
    )
    copy = plugins / "fet-sweeps"
    shutil.copytree(
        REPO / "plugins" / "fet-sweeps",
        copy,
        ignore=shutil.ignore_patterns(".venv", ".pytest_cache", "__pycache__"),
    )
    context = fresh_context(root)
    context.app_root = root / "app"

    def control(live: Any, folders: Any, **kwargs: Any) -> RunControl:
        return RunControl(
            live, folders, settings=RunSettings(env=core_live.ENV), **kwargs
        )

    context.control_factory = control
    return context, copy


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, old
    path.write_text(text.replace(old, new), encoding="utf-8")


def author_changes(copy: Path) -> None:
    """(a) a default, a maximum and a new parameter; (b) a fourth Plot. One file."""
    source = copy / "fet_sweeps.py"
    edit(
        source,
        '        Plot("vg", "ig", directions=True, title=against("ig", "vg")),\n    ],',
        '        Plot("vg", "ig", directions=True, title=against("ig", "vg")),\n'
        '        Plot("vg", "ig", log_y=True),\n    ],',
    )
    edit(
        source,
        '0.1, unit="V", min=-40, max=40,',
        '0.2, unit="V", min=-40, max=0.5,',
    )
    edit(
        source,
        '    step: float = Param(0.1, unit="V", min=0.001, label="Gate step")\n',
        '    step: float = Param(0.1, unit="V", min=0.001, label="Gate step")\n'
        '    offset: float = Param(0.0, unit="V", min=-1, max=1, label="Gate offset")\n',
    )
    edit(
        source,
        'drain_heading = Heading("Drain", [vds])\n    timing = Heading("Timing", [settle])\n',
        'drain_heading = Heading("Drain", [vds])\n    timing = Heading("Timing", [settle, offset])\n',
    )


def sync_in_own_environment(copy: Path) -> None:
    """`python -m nanoapp_sdk sync` with the copy's own interpreter (built offline here)."""
    python = environments.ensure(
        "fet-sweeps", copy, python=core_live.ENV["python"], offline=True
    )
    done = subprocess.run(
        [str(python), "-m", "nanoapp_sdk", "sync"],
        cwd=copy,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert "updated" in done.stdout, done.stdout
    # sync rewrote pyproject.toml, which the environment's stamp hashes: the author's
    # next `uv run` (here, the same offline build) makes the environment current again.
    environments.ensure(
        "fet-sweeps", copy, python=core_live.ENV["python"], offline=True
    )


def offer(shown: ShownApp, name: str = "Transfer curve") -> Any:
    """The core's offer the bridge holds (the list the screen reads has no parameters)."""
    found = [
        o
        for o in shown.bridges.experiments._found.values()
        if plain_text(o.name) == name
    ]
    return found[0] if found else None


def names(found: Any) -> list[str]:
    return [p.name for p in found.parameters]


def test_an_author_changes_an_experiment_and_sees_it_after_a_reload(
    start_app: Start,
    tmp_path: Path,
    worker_token: str,  # noqa: F811
) -> None:
    context, copy = author_context(tmp_path)
    before = {p.name: p.read_bytes() for p in copy.iterdir() if p.is_file()}
    seen: set[int] = set()
    shown = start_app(context=context)
    flow = Whole(shown, seen)

    flow.new_user_and_project(keys=True)
    flow.open_project(keys=True)
    flow.turn_on_simulated(keys=True)
    flow.add_instrument(keys=True)
    flow.wire()
    flow.wait(lambda: flow.instruments.ready, "the instruments ready", SLOW)
    flow.wait(lambda: offer(shown) is not None, "the offer of the copy")
    first = offer(shown)
    assert first is not None
    assert names(first)[-1] == "step" and len(first.plots) == 3

    # The author's changes, then sync in the plugin's own environment, then reload.
    author_changes(copy)
    sync_in_own_environment(copy)
    changed = {p.name for p in copy.iterdir() if p.is_file()}
    assert {
        n for n in changed if n in before and (copy / n).read_bytes() != before[n]
    } == {
        "fet_sweeps.py",
        "pyproject.toml",  # written by sync, not by the author
    }
    shown.bridges.experiments.reload()
    flow.wait(
        lambda: (now := offer(shown)) is not None and names(now)[-1] == "offset",
        "the new parameter offered",
    )
    now = offer(shown)
    assert now is not None and len(now.plots) == 4
    by_name = {p.name: p for p in now.parameters}
    assert by_name["offset"].label == "Gate offset" and by_name["offset"].unit == "V"
    assert by_name["vds"].default == 0.2 and by_name["vds"].max == 0.5

    # The page: the new field with its label, the new default, the limit, four plots.
    flow.open_transfer_curve()
    flow.wait(lambda: flow.prop("startButton", "enabled"), "Start allowed")
    labels = [str(i.property("text")) for i in flow.named("parameterLabel")]
    assert labels == [
        "Drain voltage V<sub>ds</sub>",  # drawn rich: V_ds
        "Settling time",
        "Gate offset",
        "Gate from",
        "Gate to",
        "Gate step",
    ]
    fields = flow.named("parameterInput")
    # the unit is the text inside the box, to its right
    units = [
        [
            str(c.property("text"))
            for c in f.childItems()
            if c.property("visible") and c.property("text")
        ]
        for f in fields
    ]
    # Sweep back is a switch (M9.1 P6): its only text is its own label, it has no unit
    assert units == [["V"], ["s"], ["V"], ["Sweep back"], ["V"], ["V"], ["V"]], units
    assert len(fields) == 7 and str(fields[0].property("text")) == "0.2"
    chooser = flow.named("plotChooser")
    assert chooser and chooser[0].property("visible")
    assert len(chooser[0].property("model").toVariant()) == 4

    flow.tab_name("parameterInput")
    flow.type_over("0.9")  # over the new maximum
    flow.key(Qt.Key.Key_Tab)
    flow.wait(lambda: "vds" in flow.run.problems, "the limit of VDS said")
    assert "0.5" in json.dumps(flow.run.problems["vds"])
    said = [
        str(i.property("text"))
        for i in flow.named("errorLine")
        if i.property("visible")
    ]
    assert said and "0.5" in said[0] and "V" in said[0], (
        said
    )  # the limit, in the window
    assert not flow.run.canStart
    flow.key(Qt.Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier)  # back to VDS
    assert flow.shown.focus_name() == "parameterInput"
    flow.type_over("0.2")
    flow.key(Qt.Key.Key_Tab)
    flow.tab_name("parameterInput")  # over the settling time
    flow.key(Qt.Key.Key_Tab)
    flow.type_fields("0.3")  # the new field
    flow.tab_name("parameterInput")  # over the Sweep back switch
    flow.key(Qt.Key.Key_Tab)
    flow.type_fields("0", "2", "0.5")
    flow.wait(lambda: flow.run.canStart, "the new values checked")
    assert flow.run.values["offset"] == "0.3"
    flow.ctrl(Qt.Key.Key_Return)
    flow.wait(lambda: flow.run.view["state"] == "done", "Done", SLOW)
    flow.wait(lambda: not flow.run.view["busy"], "the run over")
    flow.track()
    record = json.loads(
        (Path(flow.run.view["folder"]) / "run.json").read_text(encoding="utf-8")
    )
    recorded = {p["name"]: p for p in record["parameters"]}
    assert recorded["offset"]["value"] == 0.3 and recorded["offset"]["unit"] == "V", (
        recorded
    )
    assert recorded["vds"]["value"] == 0.2
    assert flow.run.view["points"] == 5

    flow.leave(keys=True)
    until(lambda: not flow.instruments.active, what="left")
    flow.track()
    assert seen and gone(sorted(seen)), f"workers left: {sorted(seen)}"
    assert shown.warnings == []
    shown.running.close()
