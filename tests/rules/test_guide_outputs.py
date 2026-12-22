"""What the guide shows of the SDK's command line comes from the code: each command runs and its
output is compared with the page's block, so a changed simulator or message cannot leave the page
behind. Both languages show the same outputs.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent.parent
GUIDE = REPO / "guide"
EXAMPLE = REPO / "packages/nanoapp-core/src/nanoapp_core/examples/iv-curve"
FULLER = REPO / "plugins" / "fet-sweeps"
LANGUAGES = ("en", "it")
FENCE = re.compile(r"^```(\w+)\n(.*?)^```$", re.S | re.M)
MANIFEST = re.compile(r"# >>> nanoapp.*# <<< nanoapp\n", re.S)
ENV = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1"}


def page(lang: str, name: str) -> str:
    return (GUIDE / lang / "write" / f"{name}.md").read_text(encoding="utf-8")


def shown(text: str, command: str) -> str:
    """The `text` block that follows the `sh` block holding exactly `command`."""
    blocks = FENCE.findall(text)
    for (kind, body), (after, output) in zip(blocks, blocks[1:], strict=False):
        if kind == "sh" and body.strip() == command:
            assert after == "text", f"{command!r} is not followed by its output"
            return output.rstrip("\n")
    raise AssertionError(f"the page lost the command {command!r}")


def sdk_args(command: str) -> list[str]:
    words = shlex.split(command)
    assert words[:3] == ["uv", "run", "python"], command
    return words[3:]


def sdk(cwd: Path, *args: str) -> tuple[int, str]:
    done = subprocess.run(
        [sys.executable, *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        env=ENV,
        check=False,
    )
    return done.returncode, done.stdout + done.stderr


def copy_of_example(tmp_path: Path) -> Path:
    dest = tmp_path / "iv-curve"
    ignore = shutil.ignore_patterns(".venv", "__pycache__", ".pytest_cache", "uv.lock")
    shutil.copytree(EXAMPLE, dest, ignore=ignore)
    return dest


@pytest.mark.parametrize("lang", LANGUAGES)
def test_the_first_experiments_outputs_are_what_the_commands_print(
    lang: str, tmp_path: Path
) -> None:
    text = page(lang, "first-experiment")
    plugin = copy_of_example(tmp_path)
    manifest = (plugin / "pyproject.toml").read_text(encoding="utf-8")
    (plugin / "pyproject.toml").write_text(MANIFEST.sub("", manifest), encoding="utf-8")
    for command in (
        "uv run python -m nanoapp_sdk sync",
        "uv run python -m nanoapp_sdk check",
        "uv run python -m nanoapp_sdk run --role smu=c --set points=20",
    ):
        code, output = sdk(plugin, *sdk_args(command))
        assert code == 0, output
        assert output.rstrip("\n") == shown(text, command), command
    written = (plugin / "pyproject.toml").read_text(encoding="utf-8")
    assert MANIFEST.search(written).group() == MANIFEST.search(manifest).group()  # type: ignore[union-attr]


def test_the_stop_the_pacing_page_shows_is_what_ctrl_c_prints() -> None:
    if sys.platform == "win32":
        pytest.skip(
            "SIGINT to a child is a POSIX signal; Linux and macOS cover the page"
        )
    command = "uv run python -m nanoapp_sdk run fet_sweeps:output_curve --role gate=a --role drain=b --set settle=1"
    blocks = {lang: shown(page(lang, "pacing"), command) for lang in LANGUAGES}
    assert blocks["en"] == blocks["it"]
    *rows, stop = blocks["en"].splitlines()
    proc = subprocess.Popen(
        [sys.executable, *sdk_args(command)],
        cwd=FULLER,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=ENV,
        # A run started in the background (`cmd &`, a CI job) has SIGINT ignored, and a
        # child inherits that: Python then installs no KeyboardInterrupt handler and
        # the run goes on to "done". Ctrl+C is what is under test, so give it back.
        preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL),
    )
    watchdog = threading.Timer(120, proc.kill)
    watchdog.start()
    try:
        assert proc.stdout is not None
        lines = [proc.stdout.readline().rstrip("\n") for _ in rows]
        proc.send_signal(signal.SIGINT)
        rest, err = proc.communicate()
    finally:
        watchdog.cancel()
        proc.kill()
    # the number of points a stop leaves depends on when it came; the rows it leaves do not
    assert lines == rows, rest + err
    words = re.escape(stop).replace(re.escape("3"), r"\d+", 1)
    assert re.search(f"^{words}$", err, re.M), err


@pytest.mark.parametrize("lang", LANGUAGES)
def test_the_italian_table_of_languages_passes_sync_against_the_first_experiment(
    lang: str, tmp_path: Path
) -> None:
    text = page(lang, "languages")
    table = next(
        body for kind, body in FENCE.findall(text) if kind == "toml" and "[it." in body
    )
    assert set(tomllib.loads(table)["it"]["iv_curve:iv_curve"]["params"]) <= {
        "start",
        "stop",
        "points",
    }
    plugin = copy_of_example(tmp_path)
    (plugin / "strings.toml").write_text(table, encoding="utf-8")
    for command in ("sync", "check"):
        code, output = sdk(plugin, "-m", "nanoapp_sdk", command)
        assert code == 0, output
    declared = (plugin / "pyproject.toml").read_text(encoding="utf-8")
    assert "Tensione iniziale" in declared and "Curva IV" in declared
