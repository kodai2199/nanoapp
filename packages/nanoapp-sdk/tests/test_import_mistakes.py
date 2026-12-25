"""A mistake met while importing names the plugin's file and line (M10 R22)."""

import subprocess
import sys

import pytest
from nanoapp_sdk.spec import ManifestError
from nanoapp_sdk.tooling import manifest

GOOD = """from nanoapp_sdk import experiment


@experiment(name="Demo", columns={"x": "V"})
def demo(run):
    run.emit(x=1.0)
"""

PROJECT = """[project]
name = "plug"
version = "0.1.0"

[tool.nanoapp]
entries = [
  "exp:demo",
]
"""


def plugin(folder, code: str, name: str = "exp.py"):
    (folder / "pyproject.toml").write_text(PROJECT, encoding="utf-8")
    (folder / name).write_text(code, encoding="utf-8")
    return folder


def said(folder) -> str:
    with pytest.raises(ManifestError) as failed:
        manifest.load(folder)
    return str(failed.value)


BROKEN = {
    "syntax": ("x = 1\ny = (\n", "exp.py:2: SyntaxError: '(' was never closed"),
    "unknown name": (
        "x = 1\nnothing\n",
        "exp.py:2: NameError: name 'nothing' is not defined",
    ),
    "missing library": (
        "import no_such_library\n",
        "exp.py:1: ModuleNotFoundError: No module named 'no_such_library'",
    ),
    "wrong declaration": (
        GOOD.replace('columns={"x": "V"}', 'colums={"x": "V"}'),
        "exp.py:4: TypeError: ",
    ),
    "in a function of the plugin": (
        "def table():\n    return {}['row']\n\n\ntable()\n",
        "exp.py:2: KeyError: 'row'",
    ),
    "its message has lines": (
        "raise ValueError('one\\ntwo')\n",
        "exp.py:1: ValueError: one two",
    ),
}


@pytest.mark.parametrize("case", BROKEN)
def test_broken_files(tmp_path, case):
    code, wanted = BROKEN[case]
    assert said(plugin(tmp_path, code)).startswith(wanted)


@pytest.mark.parametrize("data", [b"x = 1\ny = 'caf\xe9'\n", b"x = 1\ny = '\x00'\n"])
def test_a_file_that_is_no_source_is_named(tmp_path, data):
    folder = plugin(tmp_path, "")
    (folder / "exp.py").write_bytes(data)
    text = said(folder)
    assert text.startswith("exp.py") and "SyntaxError" in text
    assert "None" not in text and ":0:" not in text


@pytest.mark.parametrize(
    "line", ["import ast; ast.literal_eval('1 +')", "raise SyntaxError('boom')"]
)
def test_the_worker_keeps_the_traceback_of_a_syntax_error_with_no_file(tmp_path, line):
    plugin(tmp_path, f"x = 1\n{line}\n")
    command = [sys.executable, "-m", "nanoapp_sdk", "worker", "exp:demo"]
    run = subprocess.run(command, cwd=tmp_path, input=b"", capture_output=True)
    said = run.stderr.decode(errors="replace")
    assert "Traceback" in said and 'exp.py", line 2' in said


def test_a_mistake_in_a_helper_names_the_helper(tmp_path):
    folder = plugin(tmp_path, "import helper\n" + GOOD)
    (folder / "helper.py").write_text("\n1 / 0\n", encoding="utf-8")
    assert said(folder) == "helper.py:2: ZeroDivisionError: division by zero"


@pytest.mark.parametrize(
    "call, wanted",
    [
        ("exit()", "exp.py:2: SystemExit"),
        ("exit(3)", "exp.py:2: SystemExit: 3"),
        ("import sys; sys.exit('no table')", "exp.py:2: SystemExit: no table"),
    ],
)
def test_exit_is_a_mistake(tmp_path, call, wanted):
    assert said(plugin(tmp_path, f"x = 1\n{call}\n")) == wanted


LINE_7 = (
    "pyproject.toml, line 7: “exp:demo” is not in the plugin. If you renamed it, "
    "write the new name there."
)


def test_renamed_function_names_the_line(tmp_path):
    folder = plugin(tmp_path, GOOD.replace("def demo", "def other"))
    # the generated part repeats the entry: the line is the author's
    generated = f'{manifest.BEGIN}\n[[tool.nanoapp.declared]]\nentry = "exp:demo"\n'
    (folder / "pyproject.toml").write_text(
        generated + manifest.END + "\n" + PROJECT, encoding="utf-8"
    )
    assert said(folder) == LINE_7.replace("line 7", "line 11")


def test_renamed_file_names_the_line(tmp_path):
    assert said(plugin(tmp_path, GOOD, "other.py")) == LINE_7


def test_each_module_is_told_before_it_is_loaded(tmp_path):
    told = []
    manifest.sync(plugin(tmp_path, GOOD), told.append)
    assert told == ["exp"]
