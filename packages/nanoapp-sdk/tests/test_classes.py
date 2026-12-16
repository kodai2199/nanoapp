"""M9.1 A2: experiments and analyses as classes: one result, headings two ways, loops, blocks."""

import sys
import textwrap
import typing

import pytest
from sdk_support import refused

from nanoapp_sdk import (
    Analysis,
    Experiment,
    Heading,
    Input,
    Inputs,
    Layout,
    Param,
    Params,
    Role,
    Roles,
    Settings,
    analysis,
    experiment,
    kinds,
    testing,
)
from nanoapp_sdk.tooling import manifest
from nanoapp_sdk.tooling.cli import main


def block(obj):
    return manifest.block_of("plugin:thing", obj)


def parameters(obj):
    return obj.__nanoapp__.spec.parameters


def run_of(exp, **params):
    result = testing.start(exp, params=params).wait(timeout=20)
    assert result.state == "done", result.error
    return result


# -- one result, two forms ----------------------------------------------------------


@experiment(name="Gate", columns={"vg": "V", "ids": "A"}, plots=[("vg", "ids")])
def gate_function(
    run,
    gate: kinds.SourceMeter,
    meters: list[kinds.SourceMeter] = Roles(max=2),
    vds: float = Param(0.1, unit="V", min=-1, max=1, heading="Drain"),
    steps: int = Param(3, min=1),
):
    pass


@experiment(name="Gate", columns={"vg": "V", "ids": "A"}, plots=[("vg", "ids")])
class GateClass(Experiment):
    gate: kinds.SourceMeter = Role()
    meters: list[kinds.SourceMeter] = Roles(max=2)
    vds: float = Param(0.1, unit="V", min=-1, max=1, heading="Drain")
    steps: int = Param(3, min=1)

    def measure(self, run):
        pass


def test_class_and_function_give_one_manifest():
    assert block(GateClass) == block(gate_function)
    assert GateClass.__nanoapp__.spec.entry.endswith(":GateClass")
    assert [p.name for p in parameters(GateClass)] == ["vds", "steps"]


def test_order_follows_class_body_and_bases():
    class Base(Experiment):
        first: float = Param(1.0)
        second: float = Param(2.0)

    @experiment(name="Order", columns={"x": ""})
    class Child(Base):
        third: float = Param(3.0)
        first: float = Param(1.5)  # overrides, keeps its place
        fourth: int = Param(4)

        def measure(self, run):
            pass

    names = [p.name for p in parameters(Child)]
    assert names == ["first", "second", "third", "fourth"]
    assert parameters(Child)[0].default == 1.5


# -- headings -----------------------------------------------------------------------


def test_heading_two_ways_same_spec():
    by_param = Heading("Filter")

    @experiment(name="A", columns={"x": ""})
    class PerParam(Experiment):
        slope: int = Param(12, choices=(6, 12), heading=by_param)
        tau: float = Param(0.1, heading=by_param)
        plain: float = Param(1.0)

        def measure(self, run):
            pass

    @experiment(name="A", columns={"x": ""})
    class FromList(Experiment):
        slope: int = Param(12, choices=(6, 12))
        tau: float = Param(0.1)
        plain: float = Param(1.0)
        filter = Heading("Filter", [slope, tau])

        def measure(self, run):
            pass

    assert block(FromList) == block(PerParam)
    assert [(p.name, p.heading) for p in parameters(FromList)] == [
        ("slope", "Filter"),
        ("tau", "Filter"),
        ("plain", None),
    ]


def test_both_heading_ways_mix_in_one_class_and_folding_carries():
    reference = Heading({"en": "Reference", "it": "Riferimento"})

    @experiment(name="Mixed", columns={"x": ""})
    class Mixed(Experiment):
        frequency: float = Param(137.0, heading=reference)
        slope: int = Param(12)
        tau: float = Param(0.1)
        filter = Heading("Filter", [slope, tau], folded=True)

        def measure(self, run):
            pass

    frequency, slope, tau = parameters(Mixed)
    assert frequency.heading == {"en": "Reference", "it": "Riferimento"}
    assert (slope.heading, slope.folded, tau.folded) == ("Filter", True, True)


def test_parameter_under_two_headings_refused():
    def build():
        @experiment(name="Two", columns={"x": ""})
        class Two(Experiment):
            slope: int = Param(12, heading="Other")
            tau: float = Param(0.1)
            filter = Heading("Filter", [slope, tau])

            def measure(self, run):
                pass

    message = refused(build)
    assert "test_classes.py" in message
    assert "'slope'" in message and "two headings" in message


def test_the_same_parameter_in_two_lists_is_refused():
    def build():
        @experiment(name="Two", columns={"x": ""})
        class Two(Experiment):
            tau: float = Param(0.1)
            one = Heading("One", [tau])
            two = Heading("Two", [tau])

            def measure(self, run):
                pass

    assert "'tau'" in refused(build) and "two headings" in refused(build)


def test_foreign_heading_member_refused():
    outsider = Param(1.0)

    def build():
        @experiment(name="Foreign", columns={"x": ""})
        class Foreign(Experiment):
            tau: float = Param(0.1)
            filter = Heading("Filter", [tau, outsider])

            def measure(self, run):
                pass

    message = refused(build)
    assert "Filter" in message and "not a parameter of this class" in message


def test_a_heading_with_members_is_for_classes():
    heading = Heading("Filter", [Param(1.0)])

    def build():
        @experiment(name="Fn", columns={"x": ""})
        def fn(run, tau: float = Param(0.1, heading=heading)):
            pass

    assert "members" in refused(build) and "class" in refused(build)


# -- Params: parameters made by a loop ----------------------------------------------

READINGS = Heading("Readings")


@experiment(name="Loop", columns={"x": ""})
class Loop(Experiment):
    before: float = Param(1.0)
    inputs = Params(
        {
            f"in{i}": Param(i == 1, label=f"Input {i}", heading=READINGS)
            for i in (1, 2, 3)
        }
    )
    after: float = Param(2.0)

    seen = []

    def measure(self, run):
        Loop.seen.append((self.in1, self.in2, self.inputs["in3"], dict(self.inputs)))
        run.emit(x=1.0)


def test_params_mapping_order_and_access():
    assert [p.name for p in parameters(Loop)] == [
        "before",
        "in1",
        "in2",
        "in3",
        "after",
    ]
    assert [p.type for p in parameters(Loop)] == [
        "float",
        "bool",
        "bool",
        "bool",
        "float",
    ]
    assert parameters(Loop)[2].heading == "Readings"
    Loop.seen.clear()
    run_of(Loop, in2=True)
    assert Loop.seen == [(True, True, False, {"in1": True, "in2": True, "in3": False})]


@pytest.mark.parametrize(
    "keys, words",
    [
        (("before",), ["'before'", "before"]),
        (("in-1",), ["'in-1'", "Python name"]),
        (("class",), ["'class'", "Python name"]),
    ],
)
def test_params_clash_refused(keys, words):
    def build():
        @experiment(name="Clash", columns={"x": ""})
        class Clash(Experiment):
            before: float = Param(1.0)
            inputs = Params({key: Param(False) for key in keys})

            def measure(self, run):
                pass

    message = refused(build)
    assert "test_classes.py" in message
    for word in words:
        assert word in message
    assert "inputs" in message  # both places: the attribute that holds the loop


def test_params_entries_need_a_default_of_a_plain_type():
    def build():
        @experiment(name="Bad", columns={"x": ""})
        class Bad(Experiment):
            inputs = Params({"a": Param(None)})

            def measure(self, run):
                pass

    assert "'a'" in refused(build)


# -- Settings.under: reusable blocks ------------------------------------------------


class Reference(Settings):
    frequency: float = Param(137.0, unit="Hz")
    mode: str = Param("internal", choices=("internal", "external"))
    level: float = Param(1.0, unit="V", when=("mode", "internal"))


def test_settings_under_names_and_prefix():
    shown = Heading("Reference", folded=True)

    @experiment(name="Block", columns={"x": ""})
    class Block(Experiment):
        reference = Reference.under(shown)
        second = Reference.under("Second", prefix="b")
        gain: float = Param(1.0)

        seen = []

        def measure(self, run):
            Block.seen.append(
                (
                    self.reference.frequency,
                    self.reference.level,
                    self.second.frequency,
                    self.second.mode,
                    self.gain,
                )
            )
            run.emit(x=1.0)

    specs = parameters(Block)
    assert [p.name for p in specs] == [
        "frequency",
        "mode",
        "level",
        "b_frequency",
        "b_mode",
        "b_level",
        "gain",
    ]
    assert [p.heading for p in specs] == ["Reference"] * 3 + ["Second"] * 3 + [None]
    assert specs[0].folded and not specs[3].folded
    assert specs[2].when.name == "mode" and specs[5].when.name == "b_mode"
    run_of(Block, b_frequency=5.0, b_mode="external")
    assert Block.seen == [(137.0, 1.0, 5.0, "external", 1.0)]


def test_settings_under_clash_without_prefix_refused():
    def build():
        @experiment(name="Twice", columns={"x": ""})
        class Twice(Experiment):
            one = Reference.under("One")
            two = Reference.under("Two")

            def measure(self, run):
                pass

    message = refused(build)
    assert "'frequency'" in message and "'one'" in message and "'two'" in message
    assert "prefix=" in message


def test_block_field_clashing_with_a_parameter_refused():
    def build():
        @experiment(name="Clash", columns={"x": ""})
        class Clash(Experiment):
            frequency: float = Param(1.0)
            reference = Reference.under("Ref")

            def measure(self, run):
                pass

    message = refused(build)
    assert "'frequency'" in message and "prefix=" in message


# -- methods, values ----------------------------------------------------------------


def test_hooks_are_methods():
    @experiment(name="Hooks")
    class Hooks(Experiment):
        gate: kinds.SourceMeter = Role()
        top: float = Param(1.0, min=0.0)
        flag: bool = Param(False)

        def check(self):
            if self.top > 5:
                return {"top": "Too high"}
            if self.flag:
                return {self.field("gate"): "No flag"}

        def layout(self):
            return Layout({"x": "V"}, plots=[("x", "x")])

        def plan(self):
            return {"gate": [0.0, self.top]}

        def confirm(self):
            return [f"Sweep to {self.top} V on {self.gate.kind}"]

        def measure(self, run):
            run.emit(x=self.top)

    spec = Hooks.__nanoapp__.spec
    assert (spec.check, spec.layout, spec.plan, spec.confirm) == (True,) * 4
    assert testing.check(Hooks, params={"top": 9}) == [
        {"field": "top", "message": "Too high"}
    ]
    assert testing.check(Hooks, params={"flag": True}) == [
        {"field": "gate", "message": "No flag"}
    ]
    assert list(testing.layout(Hooks, params={"top": 2}).columns) == ["x"]
    assert testing.confirm(Hooks, params={"top": 2}) == [
        "Sweep to 2.0 V on SourceMeter"
    ]
    assert testing.plan(Hooks, params={"top": 2})["levels"] == {"gate": [0.0, 2.0]}


def test_a_hook_not_written_is_not_given():
    spec = GateClass.__nanoapp__.spec
    assert (spec.check, spec.layout, spec.plan, spec.confirm) == (False,) * 4


def test_hooks_come_as_methods_not_arguments():
    def build():
        @experiment(name="Both", columns={"x": ""}, check=lambda form: None)
        class Both(Experiment):
            def measure(self, run):
                pass

    message = refused(build)
    assert "check" in message and "method" in message


def test_values_read_only():
    caught = []

    @experiment(name="Frozen", columns={"x": ""})
    class Frozen(Experiment):
        vds: float = Param(0.1)
        reference = Reference.under("Reference")
        inputs = Params({"in1": Param(False)})

        def measure(self, run):
            def item():
                self.inputs["in1"] = True

            for change in (
                lambda: setattr(self, "vds", 2.0),
                lambda: setattr(self.reference, "frequency", 2.0),
                item,
                lambda: delattr(self, "vds"),
            ):
                try:
                    change()
                except (AttributeError, TypeError) as error:
                    caught.append(type(error).__name__)
            self.helper = 3  # the author's own state is the author's
            run.emit(x=self.vds)

    assert run_of(Frozen).points == [{"x": 0.1}]
    assert caught == ["AttributeError", "AttributeError", "TypeError", "AttributeError"]


def test_a_value_hidden_by_when_is_none():
    @experiment(name="Hidden", columns={"x": ""})
    class Hidden(Experiment):
        use: str = Param("a", choices=("a", "b"))
        extra: float = Param(1.0, when=("use", "b"))
        got = []

        def measure(self, run):
            Hidden.got.append(self.extra)
            run.emit(x=1.0)

    run_of(Hidden)
    assert Hidden.got == [None]


def test_helper_methods_work():
    @experiment(name="Helper", columns={"x": ""})
    class Helper(Experiment):
        top: float = Param(2.0)

        def doubled(self):
            return 2 * self.top

        def measure(self, run):
            run.emit(x=self.doubled())

    assert run_of(Helper).points == [{"x": 4.0}]


# -- refusals -----------------------------------------------------------------------


def test_body_argument_must_be_run():
    def build():
        @experiment(name="Named", columns={"x": ""})
        class Named(Experiment):
            def measure(self, writer):
                pass

    message = refused(build)
    assert "'run'" in message and "measure" in message and "test_classes.py" in message


def test_measure_is_required():
    def build():
        @experiment(name="Empty", columns={"x": ""})
        class Empty(Experiment):
            vds: float = Param(1.0)

    assert "measure(self, run)" in refused(build)


def test_an_instrument_needs_its_role():
    def build():
        @experiment(name="Bare", columns={"x": ""})
        class Bare(Experiment):
            gate: kinds.SourceMeter

            def measure(self, run):
                pass

    message = refused(build)
    assert "'gate'" in message and "Role()" in message


def test_a_bare_annotation_is_not_a_field():
    def build():
        @experiment(name="Bare", columns={"x": ""})
        class Bare(Experiment):
            vds: float

            def measure(self, run):
                pass

    message = refused(build)
    assert "'vds'" in message and "Param(" in message


def test_a_plain_value_in_the_place_of_a_param_is_refused():
    def build():
        @experiment(name="Plain", columns={"x": ""})
        class Plain(Experiment):
            vds: float = 0.1

            def measure(self, run):
                pass

    assert "Param(0.1" in refused(build)


def test_a_parameter_needs_its_type():
    def build():
        @experiment(name="Untyped", columns={"x": ""})
        class Untyped(Experiment):
            vds = Param(0.1)

            def measure(self, run):
                pass

    assert "'vds'" in refused(build) and "vds: float = Param(" in refused(build)


def test_reserved_names_are_refused():
    def build():
        @experiment(name="Reserved", columns={"x": ""})
        class Reserved(Experiment):
            plan: float = Param(1.0)

            def measure(self, run):
                pass

    assert "'plan'" in refused(build)


def test_only_classes_of_the_base_are_taken():
    def build():
        @experiment(name="Loose", columns={"x": ""})
        class Loose:
            def measure(self, run):
                pass

    assert "Experiment" in refused(build)


# -- analyses -----------------------------------------------------------------------


@analysis(name="Peak", columns={"run": "", "peak": "A"})
def peak_function(
    run,
    source=Input(vg="V", ids="A"),
    top: int = Param(1, min=1),
    flag: bool = Param(False),
):
    pass


@analysis(name="Peak", columns={"run": "", "peak": "A"})
class PeakClass(Analysis):
    top: int = Param(1, min=1)
    flag: bool = Param(False)

    def analyse(self, run, source=Input(vg="V", ids="A")):
        run.emit(run=source.name, peak=max(source["ids"]) * self.top)


def test_analysis_class_gives_one_manifest():
    assert block(PeakClass) == block(peak_function)
    assert PeakClass.__nanoapp__.spec.runs.argument == "source"
    assert PeakClass.__nanoapp__.single
    result = testing.start(
        PeakClass,
        params={"top": 2},
        runs=[{"name": "r1", "columns": {"vg": [0.0, 1.0], "ids": [1.0, 3.0]}}],
    ).wait(timeout=20)
    assert (result.state, result.points) == ("done", [{"run": "r1", "peak": 6.0}])


def test_analysis_class_with_several_runs_and_a_check():
    @analysis(name="Many", columns={"n": ""})
    class Many(Analysis):
        scale: float = Param(1.0)

        def check(self):
            if self.scale > 5:
                return {"scale": "Too big"}

        def analyse(self, run, inputs=Inputs(ids="A", min=1)):
            run.emit(n=len(inputs) * self.scale)

    assert Many.__nanoapp__.spec.check
    assert not Many.__nanoapp__.single
    runs = [{"columns": {"ids": [1.0]}}, {"columns": {"ids": [2.0]}}]
    assert testing.start(Many, params={"scale": 2}, runs=runs).wait(20).points == [
        {"n": 4.0}
    ]
    refused_run = testing.start(Many, params={"scale": 9}, runs=runs).wait(20)
    assert refused_run.problems == [{"field": "scale", "message": "Too big"}]


@pytest.mark.parametrize(
    "body, words",
    [
        ("def analyse(self, writer, source=Input(vg='V')): pass", "'run'"),
        ("def analyse(self, run): pass", "Inputs(...)"),
        ("pass", "analyse(self, run"),
    ],
)
def test_analysis_class_refusals(body, words):
    namespace = {"Analysis": Analysis, "Input": Input, "analysis": analysis}
    source = textwrap.dedent(
        f"""
        @analysis(name="Bad", columns={{"n": ""}})
        class Bad(Analysis):
            {body}
        """
    )

    def build():
        exec(compile(source, "bad_analysis.py", "exec"), namespace)

    assert words in refused(build)


# -- typing, drift ------------------------------------------------------------------


def test_dataclass_transform_declared():
    assert Experiment.__dataclass_transform__["kw_only_default"] is True
    assert Experiment.__dataclass_transform__["field_specifiers"] == (
        Param,
        Role,
        Roles,
    )
    assert Analysis.__dataclass_transform__["kw_only_default"] is True
    assert Analysis.__dataclass_transform__["field_specifiers"] == (Param,)
    assert typing.get_type_hints(Experiment) == {}


PLUGIN = """\
from nanoapp_sdk import Experiment, Param, Params, experiment

COUNT = {count}


@experiment(name="Loop", columns={{"x": ""}})
class Loop(Experiment):
    flags = Params({{f"in{{i}}": Param(False) for i in range(1, COUNT)}})

    def measure(self, run):
        run.emit(x=1.0)
"""


def test_check_refuses_drifted_loop(tmp_path, capsys):
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\nversion = "0.1.0"\nrequires-python = ">=3.11"\n'
        'dependencies = ["nanoapp-sdk"]\n\n[tool.nanoapp]\nentries = ["plugin:Loop"]\n',
        encoding="utf-8",
        newline="\n",
    )
    (tmp_path / "plugin.py").write_text(PLUGIN.format(count=4), encoding="utf-8")
    assert main(["sync"], folder=tmp_path) == 0
    assert main(["check"], folder=tmp_path) == 0
    capsys.readouterr()
    (tmp_path / "plugin.py").write_text(PLUGIN.format(count=6), encoding="utf-8")
    sys.modules.pop("plugin", None)
    assert main(["check"], folder=tmp_path) == 1
    error = capsys.readouterr().err
    assert "plugin:Loop" in error and "python -m nanoapp_sdk sync" in error
