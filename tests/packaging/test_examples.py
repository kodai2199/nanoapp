"""The three example plugins in the core package (M10 R1): carried by the wheel, each good on its own,
and fitting together. Every test works on a copy: nothing may be made inside the package."""

import os
import shutil
import subprocess
import sys
import sysconfig
import tomllib
import zipfile
from pathlib import Path

import pytest

from nanoapp_core import environments
from nanoapp_core.record import read_record
from nanoapp_core.table import read_points

pytestmark = pytest.mark.xdist_group("examples")

REPO = Path(__file__).resolve().parent.parent.parent
CORE = REPO / "packages" / "nanoapp-core"
EXAMPLES = CORE / "src" / "nanoapp_core" / "examples"
SDK = REPO / "packages" / "nanoapp-sdk"
SOURCE_LINE = 'nanoapp-sdk = { path = "../../../../../nanoapp-sdk", editable = true }'
FILES = {
    "iv-curve": {"iv_curve.py", "test_iv_curve.py", "pyproject.toml"},
    "pretend-meter": {"pretend_meter.py", "test_pretend_meter.py", "pyproject.toml"},
    "peak-current": {"peak_current.py", "test_peak_current.py", "pyproject.toml"},
}
ENV = {
    **os.environ,
    "PYTHONDONTWRITEBYTECODE": "1",
    "UV_OFFLINE": "1",
    "UV_PYTHON": sys.executable,
}


def run(cwd: Path, *command: str, env=ENV) -> str:
    done = subprocess.run(
        command, cwd=cwd, capture_output=True, text=True, env=env, timeout=240
    )
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]
    return done.stdout


def copy_of(name: str, into: Path) -> Path:
    """The example as creating a plugin from it leaves it, locked: the SDK line points at this checkout.

    The `dev` group is left out, so that `uv lock` needs nothing from the network."""
    folder = into / name
    shutil.copytree(EXAMPLES / name, folder)
    path = folder / "pyproject.toml"
    text = path.read_text(encoding="utf-8")
    assert text.count(SOURCE_LINE) == 1
    text = text.replace(
        SOURCE_LINE, f"nanoapp-sdk = {{ path = '{SDK}', editable = true }}"
    )
    assert '[dependency-groups]\ndev = ["pytest>=8"]\n' in text
    text = text.replace('[dependency-groups]\ndev = ["pytest>=8"]\n', "")
    path.write_text(text, encoding="utf-8")
    run(folder, environments.find_uv(), "lock")
    return folder


def test_wheel_carries_the_examples(tmp_path: Path) -> None:
    copy = tmp_path / "nanoapp-core"
    shutil.copytree(CORE, copy, ignore=shutil.ignore_patterns("tests", "__pycache__"))
    run(
        copy,
        environments.find_uv(),
        "build",
        "--wheel",
        "--no-sources",
        "--out-dir",
        "dist",
        # the build backend may have to be fetched, as for the app's own wheel
        env={k: v for k, v in ENV.items() if k != "UV_OFFLINE"},
    )
    (wheel,) = (copy / "dist").glob("*.whl")
    prefix = "nanoapp_core/examples/"
    with zipfile.ZipFile(wheel) as archive:
        carried = {
            n[len(prefix) :]
            for n in archive.namelist()
            if n.startswith(prefix) and not n.endswith("/")
        }
    expected = {f"{name}/{file}" for name, files in FILES.items() for file in files}
    assert carried == expected | {"LICENSE"}
    assert (EXAMPLES / "LICENSE").read_text(encoding="utf-8").startswith("MIT License")


@pytest.mark.parametrize("name", FILES)
def test_each_example_passes_its_own_tests(name: str, tmp_path: Path) -> None:
    folder = copy_of(name, tmp_path)
    python = environments.ensure(name, folder, python=sys.executable, offline=True)
    # pytest is this environment's; it is added after the plugin's own packages
    code = (
        "import sys; sys.path.append(sys.argv.pop(1)); import pytest; "
        "sys.exit(pytest.main(['-q', '-p', 'no:cacheprovider']))"
    )
    run(folder, str(python), "-c", code, sysconfig.get_path("purelib"))


@pytest.mark.parametrize("name", FILES)
def test_manifest_matches_the_code(name: str) -> None:
    run(EXAMPLES / name, sys.executable, "-m", "nanoapp_sdk", "check")
    project = tomllib.loads(
        (EXAMPLES / name / "pyproject.toml").read_text(encoding="utf-8")
    )
    assert project["project"]["name"] == name


def test_connect_changes_no_output(tmp_path: Path) -> None:
    folder = tmp_path / "pretend-meter"
    shutil.copytree(EXAMPLES / "pretend-meter", folder)
    code = """
import pretend_meter as m

sent = []
class Spy(m.Link):
    def write(self, command):
        sent.append(command)
        super().write(command)

m.Link = Spy
meter = m.PretendMeter()
meter.discover()
meter.connect(Spy.ADDRESS)
meter.identify()
meter.disconnect()
assert sent == [], sent
"""
    run(folder, sys.executable, "-c", code)


def test_the_three_fit_together(tmp_path: Path) -> None:
    """The pretend meter is the instrument, the IV curve runs on it, the analysis reads that run."""
    plugins = tmp_path / "plugins"
    for name in FILES:
        copy_of(name, plugins)
    instruments = tmp_path / "instruments.toml"
    instruments.write_text(
        '[instruments.meter]\nplugin = "pretend-meter"\naddress = "PRETEND::1"\n'
        "[instruments.meter.limits]\ncurrent_limit = 1e-6\n"
        '[roles]\nsmu = "meter:main"\n',
        encoding="utf-8",
    )

    def cli(command: str, *args: str) -> Path:
        out = run(
            tmp_path,
            sys.executable,
            "-m",
            "nanoapp_core",
            command,
            "--plugins",
            str(plugins),
            *args,
        )
        (line,) = [x for x in out.splitlines() if x.startswith("run folder: ")]
        return Path(line.removeprefix("run folder: "))

    curve = cli(
        "run",
        "iv-curve",
        "--instruments",
        str(instruments),
        "--data",
        str(tmp_path / "data"),
        "--user",
        "ada",
        "--project",
        "Examples",
    )
    record = read_record(curve)
    assert record.simulated, "a pretend meter's run is never taken for a real one"
    (peak,) = read_points(cli("analyse", "peak-current", str(curve))).to_pylist()
    # 10 MOhm from -1 V to 0.9 V: the largest current in size is the reverse one, sign kept
    assert peak["peak"] == pytest.approx(-1e-7)
    assert peak["v"] == pytest.approx(-1.0)


def test_no_environment_inside_the_package() -> None:
    found = [
        p.relative_to(EXAMPLES).as_posix()
        for p in EXAMPLES.rglob("*")
        if p.name in (".venv", "uv.lock", ".pytest_cache", "__pycache__")
    ]
    assert found == []
    assert {p.name for p in EXAMPLES.iterdir()} == set(FILES) | {"LICENSE"}
