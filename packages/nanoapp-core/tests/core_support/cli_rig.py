"""What the command line tests share: a bench file on disk, and the command run in a process of its own."""

import json
import subprocess
import sys
import pytest

from core_support.live import PLUGINS


WAIT = 120.0


LIMITS = {"max_voltage": 10, "max_step": 0.5}


def spawn(env, *args, cwd=None, **kwargs):
    return subprocess.Popen(
        [sys.executable, "-m", "nanoapp_core", *map(str, args)],
        env=env,
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        **kwargs,
    )


def cli_run(env, *args, cwd=None):
    proc = spawn(env, *args, cwd=cwd)
    try:
        out, err = proc.communicate(timeout=WAIT)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, err = proc.communicate()
        pytest.fail(f"the command did not end in time\n{out}\n{err}")
    return proc.returncode, out, err


def toml_text(value):
    return json.dumps(value)  # a JSON string is a TOML basic string


def instrument(tmp_path, name, limits=LIMITS, **keys):
    address = tmp_path / name
    keys = {"check_every": 0, "connect_timeout": 5, **keys}
    lines = [
        f"[instruments.{name}]",
        'plugin = "file-source-meter"',
        f"address = {toml_text(str(address))}",
        *(f"{key} = {value}" for key, value in keys.items()),
        f"[instruments.{name}.limits]",
        *(f"{key} = {value}" for key, value in limits.items()),
    ]
    return "\n".join(lines) + "\n"


def write_bench(tmp_path, limits=LIMITS, extra=""):
    roles = '[roles]\ngate = "m:a"\ndrain = "m:b"\n'
    path = tmp_path / "bench.toml"
    path.write_text(instrument(tmp_path, "m", limits) + extra + roles, encoding="utf-8")
    return path


def common(bench):
    return ("--bench", bench, "--plugins", PLUGINS)


def save_args(tmp_path, *more):
    return ("--data", tmp_path / "data", "--user", "Giulio", "--project", "FETs", *more)
