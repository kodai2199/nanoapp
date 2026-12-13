"""A block of any format but the current one is refused, and named."""

import pytest

from nanoapp_sdk import spec
from nanoapp_sdk.manifest import Manifest, read_table
from nanoapp_sdk.spec import FORMAT, ManifestError
from nanoapp_sdk.tooling import manifest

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
    assert FORMAT == 2
    assert "FORMAT" in spec.__all__


@pytest.mark.parametrize(
    ("value", "shown"),
    [
        ("1", "1"),
        ("3", "3"),
        ("0", "0"),
        ("true", "True"),
        ('"2"', "'2'"),
        ("2.0", "2.0"),
        ("-1", "-1"),
    ],
)
def test_read_refuses_another_format_and_names_it(tmp_path, value, shown):
    folder = project(tmp_path, f"format = {value}\n")
    with pytest.raises(ManifestError) as caught:
        Manifest.read(folder)
    message = str(caught.value)
    assert "out of date" in message and "demo_plugin:demo" in message
    assert shown in message and "sync" in message


def test_read_refuses_a_block_without_format(tmp_path):
    with pytest.raises(ManifestError, match="out of date.*None.*sync"):
        Manifest.read(project(tmp_path, ""))


def test_read_accepts_the_current_format(tmp_path):
    folder = project(tmp_path, f"format = {FORMAT}\n")
    assert read_table(folder)["declared"][0]["format"] == FORMAT


def test_check_reports_another_format_as_one_problem_and_sync_rewrites_it(tmp_path):
    folder = project(tmp_path, "format = 9\n")
    problems = manifest.check(folder)
    assert len(problems) == 1 and "out of date" in problems[0] and "9" in problems[0]
    assert manifest.sync(folder) is True
    assert manifest.check(folder) == []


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
