"""What the command line tests share: a set of instruments file on disk, and the command run in a process of its own."""

import json
import subprocess
import sys
import pytest

from core_support.rolespec import Role, RoleChannel, Roles, chosen, limited
from core_support.roles import FOLDERS
from nanoapp_core import plugins
from nanoapp_core.instrument_files import Instrument, load_instruments, save_instruments
from nanoapp_core.wiring import save
from core_support.live import PLUGINS


WAIT = 120.0
SWEEP = "lockin-sweep:lockin_sweep:lockin_sweep"
PULSE_CHECK = "pulse-check:pulse_check:pulse_check"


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


def write_instruments(tmp_path, limits=LIMITS, extra=""):
    roles = '[roles]\ngate = "m:a"\ndrain = "m:b"\n'
    path = tmp_path / "instruments.toml"
    path.write_text(instrument(tmp_path, "m", limits) + extra + roles, encoding="utf-8")
    return path


def common(instruments):
    return ("--instruments", instruments, "--plugins", PLUGINS)


def save_args(tmp_path, *more):
    return ("--data", tmp_path / "data", "--user", "Giulio", "--project", "FETs", *more)


LOCK_IN_LIMITS = {"max_level": 5.0, "max_step": 0.5, "step_delay": 0.0}
REF_LIMITS = {"max_frequency": 102000.0}
SMU_LIMITS = {"max_voltage": 10.0, "max_step": 0.5, "step_delay": 0.0}


def lock_in_instruments(tmp_path):
    instruments = {
        "lockin1": Instrument(
            "lockin1", "sim-lock-in", "SIM830::1", {}, {}, check_every=0.0
        )
    }
    roles = {
        "lockin": Role("lockin1:ref", REF_LIMITS),
        "sources": Role(
            channels=tuple(
                RoleChannel(f"lockin1:aux{i}", LOCK_IN_LIMITS) for i in (1, 2, 3)
            )
        ),
    }
    return files(tmp_path, instruments, roles)


def source_meter_instruments(tmp_path):
    instruments = {
        "sim": Instrument("sim", "sim-source-meter", "SIM::1", {}, {}, check_every=0.0)
    }
    roles = {
        "gate": Role("sim:a", SMU_LIMITS),
        "bias": Role("sim:b", SMU_LIMITS),
    }
    return files(tmp_path, instruments, roles)


def files(tmp_path, instruments, roles):
    """This PC's instruments.toml (the roles' limits on their channels) and the project's
    connections.toml: every installed experiment that declares a role of that name has it on
    that channel. The settings folder."""
    cfg = tmp_path / "cfg"
    wanted = chosen(Roles(roles))
    save_instruments(cfg / "instruments.toml", limited(instruments, Roles(roles)))
    path = tmp_path / "data" / "Giulio" / "FETs" / "connections.toml"
    for plugin in plugins.find(list(FOLDERS)):
        for entry in plugin.entries:
            if entry.kind != "experiment":
                continue
            names = [r.name for r in entry.spec.roles if r.name in wanted]
            if names:
                table = {name: wanted[name] for name in names}
                save(
                    path,
                    f"{plugin.name}:{entry.ref}",
                    table,
                    load_instruments(cfg / "instruments.toml"),
                )
    return cfg
