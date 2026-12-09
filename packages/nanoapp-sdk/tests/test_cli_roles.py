"""``nanoapp_sdk run --role`` with optional and list roles."""

import pytest

from nanoapp_sdk.tooling.cli import main

PROJECT = """\
[project]
name = "demo"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = ["nanoapp-sdk"]

[tool.nanoapp]
entries = ["plugin:shapes"]
"""

CODE = """\
from nanoapp_sdk import Roles, experiment, kinds


@experiment(name="Shapes", columns={"n": "", "has": ""})
def shapes(
    run,
    gate: kinds.SourceMeter,
    meter: kinds.SourceMeter | None = None,
    sources: list[kinds.SourceMeter] = Roles(max=3),
):
    run.emit(n=len(sources), has=0 if meter is None else 1)
"""

MIN_CODE = CODE.replace("Roles(max=3)", "Roles(min=2, max=3)")

ODD_CODE = """\
from nanoapp_sdk import experiment, kinds


class Odd(kinds.Kind):
    methods = ("read",)


@experiment(name="Shapes", columns={"n": ""})
def shapes(run, odd: Odd, meter: kinds.SourceMeter | None = None):
    run.emit(n=0)
"""


def plugin(tmp_path, code=CODE):
    (tmp_path / "pyproject.toml").write_text(PROJECT, encoding="utf-8", newline="\n")
    (tmp_path / "plugin.py").write_text(code, encoding="utf-8", newline="\n")
    return tmp_path


def row(capsys):
    captured = capsys.readouterr()
    return captured, captured.out.splitlines()[1].split()


def test_optional_and_list_roles_may_be_left_out(tmp_path, capsys):
    assert main(["run"], folder=plugin(tmp_path)) == 0
    assert row(capsys)[1] == ["0", "0"]


def test_an_optional_role_can_be_wired(tmp_path, capsys):
    assert main(["run", "--role", "meter=b"], folder=plugin(tmp_path)) == 0
    assert row(capsys)[1] == ["0", "1"]


@pytest.mark.parametrize(
    "args, count",
    [
        (["--role", "sources=a", "--role", "sources=b"], "2"),
        (["--role", "sources=a,b"], "2"),
        (["--role", "sources=c", "--role", "sources=a,b"], "3"),
    ],
)
def test_a_list_role_takes_repeated_options_or_a_comma_list(
    tmp_path, capsys, args, count
):
    assert main(["run", *args], folder=plugin(tmp_path)) == 0
    assert row(capsys)[1][0] == count


def test_a_list_role_below_its_minimum_is_refused_in_one_line(tmp_path, capsys):
    folder = plugin(tmp_path, MIN_CODE)
    assert main(["run", "--role", "sources=a"], folder=folder) == 1
    err = capsys.readouterr().err
    assert err.startswith("error: ") and "'sources'" in err and "2" in err
    assert len(err.splitlines()) == 1


@pytest.mark.parametrize(
    "args, words",
    [
        (["--role", "sources=a,"], ["'sources'"]),
        (["--role", "sources=a,a"], ["'sources'"]),
        (["--role", "sources=a,d"], ["'d'"]),
        (["--role", "meter=a,b"], ["'meter'"]),
        (["--role", "meter=a", "--role", "meter=b"], ["'meter'", "twice"]),
    ],
)
def test_bad_list_and_optional_wirings_are_one_line(tmp_path, capsys, args, words):
    assert main(["run", *args], folder=plugin(tmp_path)) == 1
    err = capsys.readouterr().err
    assert err.startswith("error: ") and len(err.splitlines()) == 1
    for word in words:
        assert word in err


def test_a_required_role_no_simulator_can_fill_is_still_required(tmp_path, capsys):
    folder = plugin(tmp_path, ODD_CODE)
    assert main(["run"], folder=folder) == 1
    err = capsys.readouterr().err
    assert err.startswith("error: ") and "'odd'" in err and len(err.splitlines()) == 1


def test_run_help_explains_the_list_syntax(capsys):
    assert main(["run", "--help"]) == 0
    out = " ".join(capsys.readouterr().out.split())
    assert "repeat" in out and "comma" in out
