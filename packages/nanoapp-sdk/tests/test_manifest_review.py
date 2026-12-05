"""Review fixes: a format-1 block reports the format first; an unknown format is refused."""

import pytest

from nanoapp_sdk import manifest
from nanoapp_sdk.manifest import ManifestError

PROJECT = """\
[project]
name = "demo"
version = "0.1.0"

[tool.nanoapp]
entries = ["demo_plugin:demo"]

# >>> nanoapp: written by "python -m nanoapp_sdk sync". Do not edit.
[[tool.nanoapp.declared]]
entry = "demo_plugin:demo"
kind = "experiment"
{format}name = "Demo"
roles = [{{ name = "gate", kind = "SourceMeter" }}]
columns = [{{ name = "x", unit = "V" }}]
plots = []
parameters = []
# <<< nanoapp
"""

CODE = """\
from nanoapp_sdk import experiment, kinds


@experiment(name="Demo", columns={"x": "V"})
def demo(run, gate: kinds.SourceMeter):
    pass
"""


def project(tmp_path, format_line):
    (tmp_path / "pyproject.toml").write_text(
        PROJECT.format(format=format_line), encoding="utf-8", newline="\n"
    )
    (tmp_path / "demo_plugin.py").write_text(CODE, encoding="utf-8", newline="\n")
    return tmp_path


def test_format_is_public():
    assert manifest.FORMAT == 2
    assert "FORMAT" in manifest.__all__


def test_a_format_1_block_puts_the_format_difference_first(tmp_path):
    problems = manifest.check(project(tmp_path, ""))
    assert problems[0].startswith("demo_plugin:demo:")
    assert "format 1" in problems[0] and "format 2" in problems[0]
    assert problems[-1].count("sync")


@pytest.mark.parametrize(
    ("value", "shown"),
    [
        ("3", "3"),
        ("0", "0"),
        ("true", "True"),
        ('"2"', "'2'"),
        ("2.0", "2.0"),
        ("-1", "-1"),
    ],
)
def test_read_refuses_an_unknown_format_and_names_it(tmp_path, value, shown):
    folder = project(tmp_path, f"format = {value}\n")
    with pytest.raises(ManifestError) as caught:
        manifest.read(folder)
    message = str(caught.value)
    assert "format" in message and "demo_plugin:demo" in message
    assert shown in message
    assert "1" in message and "2" in message


@pytest.mark.parametrize("value", ["1", "2"])
def test_read_accepts_format_1_and_2(tmp_path, value):
    folder = project(tmp_path, f"format = {value}\n")
    assert manifest.read(folder)["declared"][0].get("format") == int(value)


def test_check_reports_an_unknown_format_as_one_problem(tmp_path):
    problems = manifest.check(project(tmp_path, "format = 9\n"))
    assert len(problems) == 1 and "format" in problems[0] and "9" in problems[0]


BAD_KIND = """\
from nanoapp_sdk import driver, kinds


class Hv(kinds.Kind):
    methods = ("set_v",)
    setting = ("v", "V", "set_v")


@driver(name="Hv", channels=("a",))
class Supply(Hv):
    def connect(self, address):
        pass

    def set_v(self, channel, volts):
        pass
"""


def bad_kind_project(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        PROJECT.split("# >>>")[0].replace("demo_plugin:demo", "bad_kind:Supply"),
        encoding="utf-8",
        newline="\n",
    )
    (tmp_path / "bad_kind.py").write_text(BAD_KIND, encoding="utf-8", newline="\n")
    return tmp_path


def test_check_returns_a_bad_kind_as_a_sentence_with_its_file_and_line(tmp_path):
    problems = manifest.check(bad_kind_project(tmp_path))
    assert len(problems) == 1
    assert "bad_kind.py:4: kind Hv declares" in problems[0]
    assert "bad_kind:Supply" in problems[0]


def test_sync_raises_a_manifest_error_for_a_bad_kind(tmp_path):
    with pytest.raises(
        ManifestError, match=r"bad_kind:Supply.*bad_kind\.py:4: kind Hv"
    ):
        manifest.sync(bad_kind_project(tmp_path))
