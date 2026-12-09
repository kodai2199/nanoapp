"""``nanoapp --self-test``: an installed app proves it works, with no window and no instrument.

In a temporary folder (never the user's data or settings) it finds uv and the plugins the app ships,
builds the environments of the simulated source meter and the transfer curve, writes a bench, runs the
transfer curve to its end through the core, the way ``python -m nanoapp_core run`` does, and checks that
the run folder holds its points. One line per stage; a failure names the stage and says why.
"""

from __future__ import annotations

import contextlib
import io
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path

from nanoapp_core import cli, environments, plugins
from nanoapp_core.table import open_run

__all__ = ["run"]

_DRIVER = "sim-source-meter"
_EXPERIMENT = "transfer-curve"
_BENCH = f"""\
[instruments.smu1]
plugin = "{_DRIVER}"
address = "SIM::1"

[instruments.smu1.limits]
max_voltage = 25
max_step = 1.0
step_delay = 0.01

[roles]
gate = "smu1:a"
drain = "smu1:b"
"""


class _Failed(Exception):
    """A stage failed; the message says why, in one line."""


def _line(text: str) -> str:
    return " ".join(text.split())


def _plugin_folders(settings: Path) -> list[Path]:
    """The folders the app finds plugins in, the way its bridges ask for them."""
    from nanoapp_core.environments import keep_outside
    from nanoapp_core.settings import plugin_folders

    from nanoapp._shipped import (
        checkout_folder,
        envs_folder,
        repair_zip_envs,
        shipped_plugins,
    )

    # as at the app's start: an installed app's plugins are read-only, their environments go outside
    shipped = shipped_plugins()
    if shipped is not None:
        keep_outside(shipped, envs_folder())
        repair_zip_envs(shipped)
    return plugin_folders(settings, checkout_folder(), shipped=shipped)


def _check_uv() -> str:
    uv = environments.find_uv()
    try:
        done = subprocess.run(
            [uv, "--version"], capture_output=True, text=True, timeout=60, check=False
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise _Failed(f"uv not found or not working ({uv}): {_line(str(error))}")
    if done.returncode != 0:
        raise _Failed(f"uv stopped with {done.returncode}: {_line(done.stderr)}")
    return "uv found"


def _find_plugins(folders: list[Path]) -> tuple[str, list[plugins.Plugin]]:
    found = {plugin.name: plugin for plugin in plugins.find(folders)}
    needed = []
    for name in (_DRIVER, _EXPERIMENT):
        plugin = found.get(name)
        if plugin is None:
            raise _Failed(f"plugin {name} not found")
        if plugin.problem:
            raise _Failed(f"plugin {name} cannot be used: {_line(plugin.problem)}")
        needed.append(plugin)
    return f"plugins found ({len(found)})", needed


def _prepare(needed: list[plugins.Plugin]) -> str:
    for plugin in needed:
        try:
            environments.ensure(plugin.name, plugin.folder)
        except environments.EnvironmentProblem as error:
            raise _Failed(
                f"environment of {plugin.name}: {_line(str(error))}"
            ) from None
    return "environments ready"


def _execute(folders: list[Path], work: Path) -> str:
    """Run the transfer curve through the core's own command; the run folder holds the result."""
    bench = work / "bench.toml"
    bench.write_text(_BENCH, encoding="utf-8")
    data = work / "data"
    argv = [
        "run",
        _EXPERIMENT,
        "--bench",
        str(bench),
        "--data",
        str(data),
        "--user",
        "self-test",
        "--project",
        "self-test",
        "--settings",
        str(work / "settings"),
    ]
    for folder in folders:
        argv += ["--plugins", str(folder)]
    said = io.StringIO()
    with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
        code = cli.main(argv)
    if code != 0:
        lines = [line for line in said.getvalue().splitlines() if line.strip()]
        raise _Failed(
            f"the run did not finish (exit {code}): {_line(lines[-1]) if lines else 'no word'}"
        )
    return _points(data)


def _points(data: Path) -> str:
    """Check the run folder of the one run made in ``data`` holds its points."""
    runs = [path.parent for path in data.rglob("run.json")]
    if len(runs) != 1:
        raise _Failed(f"expected one run folder, found {len(runs)}")
    try:
        rows = open_run(runs[0], active=()).table().num_rows
    except Exception as error:  # a damaged record: say which
        raise _Failed(f"the run folder cannot be read: {_line(str(error))}") from None
    if not (runs[0] / "points.parquet").is_file() or rows < 1:
        raise _Failed("the run folder has no points")
    return f"run finished: {rows} points"


def run(*, out: Callable[[str], object] = print) -> int:
    """Run the self-test, one line to ``out`` per stage; 0 when every stage passed, else 1."""
    stage = "start"
    try:
        with tempfile.TemporaryDirectory(
            prefix="nanoapp-self-test-", ignore_cleanup_errors=True
        ) as folder:
            work = Path(folder)
            stage = "uv"
            out(_check_uv())
            stage = "plugins"
            folders = _plugin_folders(work / "settings")
            text, needed = _find_plugins(folders)
            out(text)
            stage = "environments"
            out(_prepare(needed))
            stage = "run"
            out(_execute(folders, work))
    except _Failed as error:
        out(f"self-test failed at {stage}: {error}")
        return 1
    except Exception as error:  # nothing else may escape as a traceback
        out(f"self-test failed at {stage}: {type(error).__name__}: {_line(str(error))}")
        return 1
    return 0
