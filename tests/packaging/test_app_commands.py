"""The installed `nanoapp` passes every core command on (M10 R26): run from the app's wheel, in an
empty folder, with Qt unimportable, on the example plugins as the shipped ones."""

import sys
import zipfile
from pathlib import Path

import pytest

from nanoapp import __version__, app
from nanoapp_core import cli, environments
from tests.packaging.test_examples import ENV, FILES, REPO, copy_of, run

pytestmark = pytest.mark.xdist_group("app-commands")
# `nanoapp` as its script starts it; importing Qt fails
NANOAPP = (
    "import sys; sys.modules['PySide6'] = sys.modules['shiboken6'] = None; "
    "from nanoapp.app import main; sys.exit(main())"
)


@pytest.fixture(scope="module")
def installed(tmp_path_factory) -> dict[str, str]:
    """The environment of a `nanoapp` installed from its wheel, with its own system folders."""
    work = tmp_path_factory.mktemp("app")
    online = {k: v for k, v in ENV.items() if k != "UV_OFFLINE"}  # the build backend
    run(
        REPO,
        environments.find_uv(),
        *("build", "--wheel", "--no-sources", "--out-dir", str(work / "dist")),
        env=online,
    )
    (wheel,) = (work / "dist").glob("*.whl")
    with zipfile.ZipFile(wheel) as archive:
        archive.extractall(work / "site")
    for name in FILES:  # as scripts/ship_plugins.py puts them in a release
        copy_of(name, work / "site" / "nanoapp" / "plugins")
    folders = ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME")
    return {
        **ENV,
        **{name: str(work / name) for name in (*folders, "APPDATA", "LOCALAPPDATA")},
        "PYTHONPATH": str(work / "site"),
        "PYTHONIOENCODING": "cp1252",  # a Windows pipe
    }


def nanoapp(env: dict[str, str], cwd: Path, *args: str) -> str:
    return run(cwd, sys.executable, "-c", NANOAPP, *args, env=env)


def test_every_core_command_passes(installed, tmp_path) -> None:
    instruments = tmp_path / "instruments.toml"
    instruments.write_text(
        '[instruments.meter]\nplugin = "pretend-meter"\naddress = "PRETEND::1"\n'
        "[instruments.meter.limits]\ncurrent_limit = 1e-6\n"
        '[roles]\nsmu = "meter:main"\n',
        encoding="utf-8",
    )
    used = set()

    def does(command: str, *args: str) -> str:
        used.add(command)
        return nanoapp(installed, tmp_path, command, *args)

    assert "peak-current" in does("new")
    assert "pretend-meter" in does("plugins")
    assert "connected" in does("instruments", str(instruments))
    data = ("--data", "data")
    out = does(
        "run",
        "iv-curve",
        "--instruments",
        str(instruments),
        *data,
        *("--user", "ada", "--project", "P", "--name", "Ω 測"),
    )
    (curve,) = [x[12:] for x in out.splitlines() if x.startswith("run folder: ")]
    assert "Ω 測" in does("runs", *data)
    assert "Ω 測" in does("show", curve)
    assert ".csv" in does("export", curve, "--to", "csv")
    assert "run folder: " in does("analyse", "peak-current", curve)
    parser = cli._parser()
    assert used == set(parser._subparsers._group_actions[0].choices)
    # the shipped plugins' environments are made outside the install
    site = Path(installed["PYTHONPATH"])
    assert not list(site.glob("nanoapp/plugins/*/.venv"))


def test_todays_options_stay(tmp_path, monkeypatch, capsys) -> None:
    def window(**_: object) -> None:
        raise LookupError("a window")

    monkeypatch.setattr(app, "create", window)
    # nothing, --check, what a system adds: an option of its own, a file dropped on the program
    for args in ([], ["--check"], ["-psn_0_1"], [str(tmp_path / "a file")]):
        with pytest.raises(LookupError):
            app.main(args)
    assert app.main(["--version"]) == 0
    assert capsys.readouterr().out == f"NanoApp {__version__}\n"
    assert app.main(["--help"]) == 0
    told = capsys.readouterr().out
    assert told.startswith("usage: nanoapp ") and "--self-test" in told
    assert app.main(["plugins", "--help"]) == 0
    assert "folders the app looks in" in " ".join(capsys.readouterr().out.split())
    assert app.main(["no-such-command"]) == 1
    out, err = capsys.readouterr()
    assert out == "" and err.startswith("error: ") and err.count("\n") == 1
    # a windowed program on Windows, started without a console, has no streams
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    assert app.main(["new"]) == 0
    assert sys.stdout is not None and sys.stderr is not None  # `run` asks them
