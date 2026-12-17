"""`python -m nanoapp_core run` with picks, settings, at_end and a file (M6.4 R4, R8):
both test experiments, through the command line on the simulated instruments."""

import pytest
from nanoapp_core import cli

from core_support.cli_rig import (
    PULSE_CHECK,
    SWEEP,
    cli_run,
    lock_in_instruments,
    save_args,
    source_meter_instruments,
)
from core_support.live import FOLDERS


def run(env, cfg, tmp_path, experiment, *args):
    plugins = [arg for p in FOLDERS for arg in ("--plugins", p)]
    return cli_run(
        env,
        "run",
        experiment,
        *save_args(tmp_path),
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
    """`inside(cfg, experiment, *args)`: the command in this process. Returns `(code, header words, rows)` and the stderr text."""
    monkeypatch.setenv("UV_OFFLINE", "1")

    def go(cfg, experiment, *args):
        plugins = [arg for p in FOLDERS for arg in ("--plugins", p)]
        code = cli.main(
            [
                "run",
                experiment,
                *map(str, save_args(tmp_path)),
                "--settings",
                str(cfg),
            ]
            + list(map(str, plugins))
            + list(args)
        )
        out = capsys.readouterr()
        header, points = table(out.out) if out.out.strip() else ([], [])
        # a saved run also lists what it exported, a line each
        points = [r for r in points if len(r) > 1 and r[0] not in ("run", "exported:")]
        return code, header, points, out.err

    return go


def test_a_run_picks_channels_in_order_with_settings_and_prints_the_layouts_columns(
    tmp_path, inside
):
    code, header, points, err = inside(
        lock_in_instruments(tmp_path),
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


def test_an_at_end_the_role_does_not_allow_is_one_error_line(env, tmp_path):
    code, out, err = run(
        env,
        lock_in_instruments(tmp_path),
        tmp_path,
        SWEEP,
        "--set",
        "tau=0.01",
        "--pick",
        "sources=lockin1:aux1",
        "--at-end",
        "sources[0]=sideways",
    )
    assert code == 1 and err.startswith("error: ") and len(err.splitlines()) == 1
    code, out, err = run(
        env,
        lock_in_instruments(tmp_path),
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
        source_meter_instruments(tmp_path),
        PULSE_CHECK,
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
    cfg = source_meter_instruments(tmp_path)
    code, out, err = run(
        env, cfg, tmp_path, PULSE_CHECK, "--set", "voltages=@/no/such.csv"
    )
    assert code == 1 and err.startswith("error: cannot read") and out == ""
    code, out, err = run(env, cfg, tmp_path, PULSE_CHECK, "--set", "voltages=1.0")
    assert code == 1 and "@PATH" in err
    other = tmp_path / "volts.txt"
    other.write_text("0.0\n", encoding="utf-8")
    code, out, err = run(env, cfg, tmp_path, PULSE_CHECK, "--set", f"voltages=@{other}")
    assert code == 1 and ".csv file" in err
