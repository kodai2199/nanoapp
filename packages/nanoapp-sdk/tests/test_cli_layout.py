"""``nanoapp_sdk run`` on an experiment whose columns come from a ``layout`` function."""

from nanoapp_sdk.tooling.cli import main

PROJECT = """\
[project]
name = "demo"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = ["nanoapp-sdk"]

[tool.nanoapp]
entries = ["plugin:wide"]
"""

CODE = """\
from nanoapp_sdk import Layout, Param, experiment


def columns(form):
    names = {f"v{i}": "V" for i in range(form.n)}
    return Layout({"t": "s", **names})


@experiment(name="Wide", layout=columns)
def wide(run, n: int = Param(2, min=1, max=4)):
    for step in range(2):
        run.emit(t=float(step), **{f"v{i}": step + i / 10 for i in range(n)})
"""

REFUSED = CODE.replace(
    '    return Layout({"t": "s", **names})', '    raise RuntimeError("no layout")'
)


def plugin(tmp_path, code=CODE):
    (tmp_path / "pyproject.toml").write_text(PROJECT, encoding="utf-8", newline="\n")
    (tmp_path / "plugin.py").write_text(code, encoding="utf-8", newline="\n")
    return tmp_path


def test_the_header_is_the_layouts_columns_and_the_points_are_rows(tmp_path, capsys):
    code = main(["run", "--set", "n=3"], folder=plugin(tmp_path))
    captured = capsys.readouterr()
    lines = captured.out.splitlines()
    assert code == 0, captured.err
    assert lines[0].split() == ["t", "(s)", "v0", "(V)", "v1", "(V)", "v2", "(V)"]
    assert lines[1].split() == ["0", "0", "0.1", "0.2"]
    assert lines[2].split() == ["1", "1", "1.1", "1.2"]
    assert "done: 2 points" in captured.err


def test_a_refused_layout_fails_in_one_line_without_a_header(tmp_path, capsys):
    code = main(["run"], folder=plugin(tmp_path, REFUSED))
    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert "failed: RuntimeError: no layout" in captured.err
