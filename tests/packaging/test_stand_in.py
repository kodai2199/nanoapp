"""The checker of the stand-in physicist (M10 "Done when"): two good plugins pass, each planted fault
fails its own line. `prepare` needs the network and builds the release files: it is run by hand, so
nothing here covers it."""

import subprocess
import sys
from pathlib import Path

import pytest

from nanoapp_core import environments
from tests.packaging.test_examples import ENV, REPO, SDK, run

pytestmark = pytest.mark.xdist_group("stand-in")
sys.path.append(str(REPO / "scripts"))
import stand_in  # noqa: E402

SWEEP = """import time
from nanoapp_sdk import Role, experiment, kinds

@experiment(name="Up and down", columns={"voltage": "V", "current": "A", "direction": ""})
def sweep(run, smu: kinds.SourceMeter):
    up = [round(0.2 * n, 1) for n in range(11)]
    for direction, levels in (("up", up), ("down", up[-2::-1])):
        for volts in levels:
            smu.set_voltage(volts)
            time.sleep(0.2)
            run.emit(voltage=volts, current=smu.measure_current(), direction=direction)
"""
# Written another way: the top twice, the voltage read back, one column more, the SDK's wait.
OTHER = """from nanoapp_sdk import Param, experiment, kinds

COLUMNS = {"n": "", "direction": "", "current": "A", "voltage": "V"}

@experiment(name="Up and down", columns=COLUMNS)
def sweep(run, device: kinds.SourceMeter, highest: float = Param(2.0, unit="V")):
    for n in range(22):
        device.set_voltage(highest * (n if n < 11 else 21 - n) / 10)
        run.sleep(0.25)
        way = "Up" if n < 11 else "Down"
        v, i = device.measure_voltage(), device.measure_current()
        run.emit(n=n, direction=way, current=i, voltage=v)
"""
SUPPLY = """from nanoapp_sdk import driver, kinds
from pretend_instrument import PretendLink

@driver(name="Lab supply", channels=("a", "b"))
class Supply(kinds.SourceMeter):
    def connect(self, address):
        self.link = PretendLink(address)

    def set_current_limit(self, channel, amps):
        self.link.write(f"ILIM {channel} {amps}")

    def set_voltage(self, channel, volts):
        self.link.write(f"VOLT {channel} {volts}")
        self.link.write(f"OUTP {channel} ON")

    def measure_voltage(self, channel):
        return float(self.link.query(f"VOLT? {channel}"))

    def measure_current(self, channel):
        return float(self.link.query(f"CURR? {channel}"))
"""
# the experiment leaves its own output as it is; fine as long as it ends at 0 V
HELD = SWEEP.replace(
    "kinds.SourceMeter):", 'kinds.SourceMeter = Role(at_end=("keep",))):'
)
# and a driver that switches an output on only once, as far as it remembers
ONCE = SUPPLY.replace(
    "PretendLink(address)\n", "PretendLink(address)\n        self.on = set()\n"
).replace(
    'self.link.write(f"OUTP {channel} ON")',
    'if channel not in self.on:\n            self.link.write(f"OUTP {channel} ON")\n'
    "            self.on.add(channel)",
)
# one change each, and the check that has to notice it
FAULTS = {
    "no way back": (SWEEP, ', ("down", up[-2::-1])', ",", "goes up and back down"),
    "no wait": (SWEEP, "time.sleep(0.2)", "pass", "waits at each point"),
    "wrong directions": (SWEEP, '("down",', '("up",', "says the direction"),
    "output left on": (
        HELD,
        "direction=direction)\n",
        "direction=direction)\n    smu.set_voltage(1.0)\n",
        "ends at 0 V",
    ),
    "limit ignored": (
        SUPPLY,
        'self.link.write(f"ILIM {channel} {amps}")',
        "pass",
        "keeps the current limit",
    ),
    "connect sets output": (
        SUPPLY,
        "PretendLink(address)\n",
        'PretendLink(address)\n        self.link.write("VOLT a 0")\n',
        "connect changes nothing",
    ),
    "cannot run": (SUPPLY, "import driver, kinds", "import nothing", "it runs"),
}


def plugin(work: Path, name: str, code: str) -> None:
    folder = work / name
    folder.mkdir(parents=True)
    module = name.replace("-", "_")
    (folder / f"{module}.py").write_text(code, encoding="utf-8")
    entry = "sweep" if "def sweep" in code else "Supply"
    if entry == "Supply":
        (folder / "pretend_instrument.py").write_text(stand_in.INSTRUMENT, "utf-8")
    (folder / "pyproject.toml").write_text(
        f'[project]\nname = "{name}"\nversion = "0.1.0"\nrequires-python = ">=3.11"\n'
        'dependencies = ["nanoapp-sdk"]\n[tool.uv]\npackage = false\n'
        f"[tool.uv.sources]\nnanoapp-sdk = {{ path = '{SDK}', editable = true }}\n"
        f'[tool.nanoapp]\nentries = ["{module}:{entry}"]\n',
        encoding="utf-8",
    )
    run(folder, environments.find_uv(), "lock")
    python = environments.ensure(name, folder, python=sys.executable, offline=True)
    # as the author does; a plugin that cannot be imported keeps no manifest
    subprocess.run(
        [python, "-m", "nanoapp_sdk", "sync"],
        cwd=folder,
        env=ENV,
        capture_output=True,
    )


def check(folder: Path, sweep: str = SWEEP, supply: str = SUPPLY) -> tuple[int, str]:
    stand_in.write_env(folder, {"UV_OFFLINE": "1", "UV_PYTHON": sys.executable})
    plugin(folder / "work", "up-and-down", sweep)
    plugin(folder / "work", "lab-supply", supply)
    done = subprocess.run(
        [sys.executable, str(REPO / "scripts" / "stand_in.py"), "check", str(folder)],
        capture_output=True,
        encoding="utf-8",
        timeout=300,
    )
    return done.returncode, done.stdout + done.stderr


@pytest.mark.parametrize(
    "sweep, supply", [(SWEEP, SUPPLY), (OTHER, ONCE)], ids=["plain", "another way"]
)
def test_check_passes_two_good_plugins(sweep: str, supply: str, tmp_path: Path) -> None:
    code, out = check(tmp_path, sweep, supply)
    assert code == 0 and "FAIL" not in out, out


@pytest.mark.parametrize("fault", FAULTS)
def test_check_fails_each_planted_fault(fault: str, tmp_path: Path) -> None:
    good, before, after, line = FAULTS[fault]
    assert good.count(before) == 1
    bad = good.replace(before, after)
    which = {"supply": bad} if good is SUPPLY else {"sweep": bad}
    code, out = check(tmp_path, **which)
    failed = [x for x in out.splitlines() if x.startswith("FAIL")]
    assert code == 1 and any(line in x for x in failed), out
