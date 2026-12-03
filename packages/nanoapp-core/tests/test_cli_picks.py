"""`python -m nanoapp_core run` with picks, settings, endings and a file (M6.4 R4, R8):
both test experiments, through the command line on the simulated instruments."""

import importlib.util
from pathlib import Path

import pytest
from nanoapp_core import cli
from nanoapp_core import runner as runner_module
from nanoapp_core.bench import (
    Instrument,
    ProjectBench,
    ProjectChannel,
    ProjectRole,
    save_instruments,
    save_project,
)

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("cli_for_picks", HERE / "test_cli.py")
base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(base)
env, token = base.env, base.token
cli_run = base.cli_run

PLUGINS = [base.PLUGINS, base.REPO / "plugins"]
SWEEP = "lockin-sweep:lockin_sweep:lockin_sweep"
PULSES = "pulses:pulses:pulses"

LIMITS = {"max_level": 5.0, "max_step": 0.5, "step_delay": 0.0}
SMU_LIMITS = {"max_voltage": 10.0, "max_step": 0.5, "step_delay": 0.0}


def lock_in_bench(tmp_path):
    instruments = {
        "lockin1": Instrument(
            "lockin1", "sim-lock-in", "SIM830::1", {}, {}, check_every=0.0
        )
    }
    roles = {
        "lockin": ProjectRole("lockin1:ref", {"max_frequency": 102000.0}),
        "sources": ProjectRole(
            channels=tuple(ProjectChannel(f"lockin1:aux{i}", LIMITS) for i in (1, 2, 3))
        ),
    }
    return files(tmp_path, instruments, roles)


def source_meter_bench(tmp_path):
    instruments = {
        "sim": Instrument("sim", "sim-source-meter", "SIM::1", {}, {}, check_every=0.0)
    }
    roles = {
        "gate": ProjectRole("sim:a", SMU_LIMITS),
        "bias": ProjectRole("sim:b", SMU_LIMITS),
    }
    return files(tmp_path, instruments, roles)


def files(tmp_path, instruments, roles):
    """This PC's instruments.toml and the project's bench.toml; the settings folder."""
    cfg = tmp_path / "cfg"
    save_instruments(cfg / "instruments.toml", instruments)
    save_project(
        tmp_path / "data" / "Giulio" / "FETs" / "bench.toml", ProjectBench(roles)
    )
    return cfg


def run(env, cfg, tmp_path, experiment, *args):
    plugins = [arg for p in PLUGINS for arg in ("--plugins", p)]
    return cli_run(
        env,
        "run",
        experiment,
        *base.save_args(tmp_path),
        "--settings",
        cfg,
        *plugins,
        *args,
    )


def table(out):
    lines = out.splitlines()
    return lines[0].split(), [line.split() for line in lines[1:]]


@pytest.fixture
def inside(tmp_path, monkeypatch, capsys):
    """`inside(cfg, experiment, *args)`: the command in this process, the record out of the
    way (a saved run needs the record to take its columns from a layout and a file from its
    name and hash: step 4c). Returns `(code, header words, rows)` and the stderr text."""
    monkeypatch.setenv("UV_OFFLINE", "1")
    monkeypatch.setattr(runner_module.Runner, "_open_record", lambda self, *a: None)

    def go(cfg, experiment, *args):
        plugins = [arg for p in PLUGINS for arg in ("--plugins", p)]
        code = cli.main(
            [
                "run",
                experiment,
                *map(str, base.save_args(tmp_path)),
                "--settings",
                str(cfg),
            ]
            + list(map(str, plugins))
            + list(args)
        )
        out = capsys.readouterr()
        header, points = table(out.out) if out.out.strip() else ([], [])
        return code, header, points, out.err

    return go


def test_a_run_picks_channels_in_order_with_settings_and_prints_the_layouts_columns(
    tmp_path, inside
):
    code, header, points, err = inside(
        lock_in_bench(tmp_path),
        SWEEP,
        "--set",
        "tau=0.01",
        "--pick",
        "sources=lockin1:aux3,lockin1:aux1",
        "--setting",
        "sources[0].use=inner",
        "--setting",
        "sources[0].points=3",
        "--setting",
        "sources[1].value=0.5",
    )
    assert code == 0, err
    assert header[:5] == ["aux3", "(V)", "aux1", "(V)", "X"]  # the layout's columns
    assert len(points) == 3
    assert [p[0] for p in points] == ["0", "0.5", "1"]
    assert {p[1] for p in points} == {"0.5"}


def test_an_ending_the_role_does_not_allow_is_one_error_line(env, tmp_path):
    code, out, err = run(
        env,
        lock_in_bench(tmp_path),
        tmp_path,
        SWEEP,
        "--set",
        "tau=0.01",
        "--pick",
        "sources=lockin1:aux1",
        "--end",
        "sources[0]=sideways",
    )
    assert code == 1 and err.startswith("error: ") and len(err.splitlines()) == 1
    code, out, err = run(
        env,
        lock_in_bench(tmp_path),
        tmp_path,
        SWEEP,
        "--pick",
        "sources=lockin1:aux9",
    )
    assert code == 1 and "sources[0]" in err and "aux9" in err


def test_a_file_parameter_is_read_from_a_path_and_the_run_follows_it(tmp_path, inside):
    voltages = tmp_path / "volts.csv"
    voltages.write_text("gate\n0.0\n1.0\n", encoding="utf-8")
    code, header, points, err = inside(
        source_meter_bench(tmp_path),
        PULSES,
        "--set",
        f"voltages=@{voltages}",
        "--set",
        "bias_points=2",
    )
    assert code == 0, err
    assert (
        header[:2] == ["gate", "(V)"] and len(points) == 4
    )  # 2 gate values x 2 biases
    assert [p[0] for p in points] == ["0", "1", "0", "1"]


def test_a_missing_or_wrong_file_is_one_error_line(env, tmp_path):
    cfg = source_meter_bench(tmp_path)
    code, out, err = run(env, cfg, tmp_path, PULSES, "--set", "voltages=@/no/such.csv")
    assert code == 1 and err.startswith("error: cannot read") and out == ""
    code, out, err = run(env, cfg, tmp_path, PULSES, "--set", "voltages=1.0")
    assert code == 1 and "@PATH" in err
    other = tmp_path / "volts.txt"
    other.write_text("0.0\n", encoding="utf-8")
    code, out, err = run(env, cfg, tmp_path, PULSES, "--set", f"voltages=@{other}")
    assert code == 1 and ".csv file" in err
