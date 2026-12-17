"""M9.1 J1: `Line` keeps fields on one line; `check` warns about big headings and repeated labels."""

from sdk_support import refused

from nanoapp_sdk import Experiment, Heading, Line, Param, experiment
from nanoapp_sdk.manifest import read_table
from nanoapp_sdk.tooling import manifest
from nanoapp_sdk.tooling.cli import main

PROJECT = """\
[project]
name = "line-plugin"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = ["nanoapp-sdk"]

[tool.nanoapp]
entries = ["line_plugin:Thing"]
"""

HEADER = """\
from nanoapp_sdk import Experiment, Heading, Line, Param, experiment


@experiment(name="Thing", columns={"x": ""})
class Thing(Experiment):
"""

FOOTER = """
    def measure(self, run):
        pass
"""

LINES = """\
    start: float = Param(0.0)
    stop: float = Param(1.0)
    points: int = Param(11)
    other: float = Param(2.0)
    third: float = Param(3.0)
    sweep = Heading("Sweep", [Line(start, stop), other, Line(points, third)])
"""


def parameters(obj):
    return obj.__nanoapp__.spec.parameters


def plugin(tmp_path, body):
    (tmp_path / "pyproject.toml").write_text(PROJECT, "utf-8")
    (tmp_path / "line_plugin.py").write_text(HEADER + body + FOOTER, "utf-8")
    return tmp_path


def test_line_numbers_its_members():
    @experiment(name="L", columns={"x": ""})
    class L(Experiment):
        a: float = Param(0.0)
        b: float = Param(0.0)
        c: float = Param(0.0)
        d: float = Param(0.0)
        e: float = Param(0.0)
        one = Heading("One", [Line(a, b), c])
        two = Heading("Two", [d, Line(e)])

        def measure(self, run):
            pass

    assert [(p.name, p.line) for p in parameters(L)] == [
        ("a", 1),
        ("b", 1),
        ("c", None),
        ("d", None),
        ("e", 2),
    ]
    assert "line" not in parameters(L)[2].to_data()
    assert parameters(L)[0].to_data()["line"] == 1


def test_line_outside_a_heading_refused():
    def in_the_body():
        @experiment(name="L", columns={"x": ""})
        class L(Experiment):
            a: float = Param(0.0)
            row = Line(a)

            def measure(self, run):
                pass

    def as_a_default():
        @experiment(name="L", columns={"x": ""})
        def thing(run, a: float = Line(Param(0.0))):
            pass

    def inside_a_line():
        @experiment(name="L", columns={"x": ""})
        class L(Experiment):
            a: float = Param(0.0)
            one = Heading("One", [Line(Line(a))])

            def measure(self, run):
                pass

    for build in (in_the_body, as_a_default, inside_a_line):
        assert "Line" in refused(build)
    assert "'row'" in refused(in_the_body)


def test_field_in_two_lines_refused():
    def build():
        @experiment(name="L", columns={"x": ""})
        class L(Experiment):
            a: float = Param(0.0)
            b: float = Param(0.0)
            one = Heading("One", [Line(a, b), Line(a)])

            def measure(self, run):
                pass

    message = refused(build)
    assert "'a'" in message and "two lines" in message


def test_line_round_trips_the_manifest(tmp_path):
    folder = plugin(tmp_path, LINES)
    block = manifest.declared_from_code(folder)[0]
    assert [(p["name"], p.get("line")) for p in block["parameters"]] == [
        ("start", 1),
        ("stop", 1),
        ("points", 2),
        ("other", None),
        ("third", 2),
    ]
    manifest.sync(folder)
    assert read_table(folder)["declared"] == [block]
    assert manifest.check(folder) == []


def many(count):
    return (
        "".join(f"    f{i}: float = Param(0.0)\n" for i in range(count))
        + f"    big = Heading('Big', [{', '.join(f'f{i}' for i in range(count))}])\n"
    )


def test_check_warns_above_eight_fields(tmp_path, capsys):
    folder = plugin(tmp_path, many(9))
    main(["sync"], folder=folder)
    capsys.readouterr()
    assert main(["check"], folder=folder) == 0
    assert "split «Big» into smaller headings" in capsys.readouterr().err
    plugin(tmp_path, many(8))
    main(["sync"], folder=folder)
    capsys.readouterr()
    assert main(["check"], folder=folder) == 0
    assert capsys.readouterr().err == ""


def test_check_warns_on_repeated_labels(tmp_path, capsys):
    body = (
        '    a: float = Param(0.0, label="Value", heading="One")\n'
        '    b: float = Param(0.0, label="Value", heading="One")\n'
        '    c: float = Param(0.0, label="Value", heading="Two")\n'
        '    d: float = Param(0.0, label="Other")\n'
        '    e: float = Param(0.0, label="Other")\n'
    )
    folder = plugin(tmp_path, body)
    main(["sync"], folder=folder)
    capsys.readouterr()
    assert main(["check"], folder=folder) == 0
    warnings = capsys.readouterr().err
    assert warnings.count("«Value»") == 1 and warnings.count("«Other»") == 1
    assert "«One»" in warnings


def test_sync_writes_despite_warnings(tmp_path, capsys):
    folder = plugin(tmp_path, many(9))
    assert main(["sync"], folder=folder) == 0
    assert "Big" in (folder / "pyproject.toml").read_text("utf-8")
    assert len(read_table(folder)["declared"][0]["parameters"]) == 9
    assert main(["check"], folder=folder) == 0
    assert capsys.readouterr().out.strip().endswith("the manifest matches the code")


def test_a_class_loaded_without_sys_modules_declares(tmp_path):
    # a test loading a sibling plugin's file by path never registers it in sys.modules
    import importlib.util

    source = tmp_path / "sibling.py"
    source.write_text(
        "from nanoapp_sdk import Experiment, Param, experiment\n"
        '@experiment(name="Probe", columns={"x": ""})\n'
        "class probe(Experiment):\n"
        "    x: float = Param(1.0)\n"
        "    def measure(self, run):\n"
        "        pass\n",
        encoding="utf-8",
    )
    spec = importlib.util.spec_from_file_location("_unregistered_sibling", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.probe
