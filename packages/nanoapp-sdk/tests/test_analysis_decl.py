"""M8 R3: declaring an analysis: ``@analysis``, ``Runs``, device fields, ``remember``, manifest."""

import tomllib

import pytest

from nanoapp_sdk import (
    DeclarationError,
    Group,
    Param,
    Plot,
    Role,
    Runs,
    analysis,
    device,
    experiment,
    kinds,
)
from nanoapp_sdk.declare.experiment import _plot_block
from nanoapp_sdk.spec import FORMAT, ManifestError
from nanoapp_sdk.manifest import read_table
from nanoapp_sdk.tooling import manifest

# -- Runs --------------------------------------------------------------------------


def test_runs_keeps_columns_units_optional_and_bounds():
    runs = Runs(vg="V", ids="A", vds=("V", None), min=2, max=5)
    assert runs.columns == {"vg": "V", "ids": "A", "vds": "V"}
    assert runs.optional == ("vds",)
    assert (runs.min, runs.max) == (2, 5)
    assert Runs(vg="V").max is None and Runs(vg="V").min == 1


def test_runs_repr_is_readable():
    assert repr(Runs(vg="V", vds=("V", None))) == "Runs(vg='V', vds=('V', None), min=1)"
    assert repr(Runs(vg="", max=3)) == "Runs(vg='', min=1, max=3)"


@pytest.mark.parametrize(
    "make, words",
    [
        (lambda: Runs(), "at least one column"),
        (lambda: Runs(vg=5), "'vg' needs a unit as text"),
        (lambda: Runs(vg=("V", 1)), "'vg' needs a unit as text"),
        (lambda: Runs(vg=None), "'vg' needs a unit as text"),
        (lambda: Runs(vg="V", min=0), "min must be a whole number, 1 or more"),
        (lambda: Runs(vg="V", min=True), "min must be a whole number"),
        (lambda: Runs(vg="V", max=1.5), "max must be a whole number"),
        (lambda: Runs(vg="V", min=3, max=2), "min 3 is above max 2"),
    ],
)
def test_runs_refuses_what_cannot_work(make, words):
    with pytest.raises(DeclarationError, match=words):
        make()


# -- @analysis ---------------------------------------------------------------------


def declare(**options):
    options.setdefault("name", "Peak")
    options.setdefault("columns", {"peak": "A"})

    def inner(func):
        return analysis(**options)(func)

    return inner


def test_a_valid_analysis_declares_and_keeps_what_it_was_given():
    @analysis(
        name={"en": "Threshold voltage", "it": "Tensione di soglia"},
        columns={"run": "", "vth": "V"},
        plots=[("run", "vth"), Plot("run", "vth", directions=True)],
        in_name=("window",),
    )
    def threshold(
        run,
        runs=Runs(vg="V", ids="A", vds=("V", None)),
        window: int = Param(5, min=3, label="Fit window"),
    ):
        pass

    decl = threshold.__nanoapp__
    spec = decl.spec
    assert spec.kind == "analysis"
    assert spec.name == {"en": "Threshold voltage", "it": "Tensione di soglia"}
    assert spec.runs.argument == "runs"
    assert spec.runs.columns == {"vg": "V", "ids": "A", "vds": "V"}
    assert spec.runs.optional == ("vds",)
    assert spec.units == {"run": "", "vth": "V"}
    assert spec.plots[0] == ["run", "vth"] and spec.plots[1]["directions"] is True
    assert [p.name for p in spec.parameters] == ["window"]
    assert spec.in_name == ("window",)
    assert decl.func is threshold


def test_the_runs_argument_may_have_any_name():
    @declare()
    def peak(run, curves=Runs(vg="V")):
        pass

    assert peak.__nanoapp__.spec.runs.argument == "curves"


def test_an_analysis_with_a_layout_keeps_no_fixed_columns():
    @analysis(name="Peak", layout=lambda form: None)
    def peak(run, runs=Runs(vg="V")):
        pass

    assert peak.__nanoapp__.spec.units == {} and peak.__nanoapp__.layout is not None


def test_an_analysis_without_a_runs_argument_is_refused():
    with pytest.raises(DeclarationError, match="needs one argument with a Runs"):

        @declare()
        def peak(run, window: int = Param(5)):
            pass


def test_an_analysis_with_two_runs_arguments_is_refused():
    with pytest.raises(DeclarationError, match="'more': a second Runs"):

        @declare()
        def peak(run, runs=Runs(vg="V"), more=Runs(vg="V")):
            pass


def test_an_instrument_argument_is_refused_readably():
    with pytest.raises(
        DeclarationError, match="'gate': an analysis has no instruments"
    ):

        @declare()
        def peak(run, gate: kinds.SourceMeter, runs=Runs(vg="V")):
            pass

    with pytest.raises(
        DeclarationError, match="'gate': an analysis has no instruments"
    ):

        @declare()
        def other(run, runs=Runs(vg="V"), gate: kinds.SourceMeter = Role()):
            pass


def test_a_plain_argument_without_param_is_refused():
    with pytest.raises(DeclarationError, match="'window': write it as"):

        @declare()
        def peak(run, runs=Runs(vg="V"), window=3):
            pass


def test_the_first_argument_must_be_run_and_the_name_is_checked():
    with pytest.raises(DeclarationError, match="first argument must be called 'run'"):

        @declare()
        def peak(runs=Runs(vg="V")):
            pass

    with pytest.raises(DeclarationError, match="name"):
        analysis(name="", columns={"x": "V"})(lambda run, runs=Runs(vg="V"): None)


def test_columns_plots_and_in_name_are_checked_as_for_an_experiment():
    with pytest.raises(DeclarationError, match="not both|needs one of them"):
        analysis(name="P")(lambda run, runs=Runs(vg="V"): None)
    with pytest.raises(DeclarationError, match="not in columns|which is not in"):
        analysis(name="P", columns={"a": "V"}, plots=[("a", "b")])(
            lambda run, runs=Runs(vg="V"): None
        )
    with pytest.raises(DeclarationError, match="in_name 'nope' is not a parameter"):
        analysis(name="P", columns={"a": "V"}, in_name=("nope",))(
            lambda run, runs=Runs(vg="V"): None
        )
    with pytest.raises(DeclarationError, match="'elapsed' is reserved"):
        analysis(name="P", columns={"elapsed": "s"})(
            lambda run, runs=Runs(vg="V"): None
        )


# -- Param(remember=), optional fields ---------------------------------------------


def test_remember_sample_is_in_describe_only_when_set():
    assert (
        Param(1.0, remember="sample").describe("x", float).to_data()["remember"]
        == "sample"
    )
    assert "remember" not in Param(1.0).describe("x", float).to_data()


@pytest.mark.parametrize("value", ["x", "user", True, 1])
def test_remember_other_values_are_refused(value):
    with pytest.raises(DeclarationError, match="remember must be"):
        Param(1.0, remember=value).describe("x", float).to_data()


@pytest.mark.parametrize(
    "annotation, kind, default",
    [
        (float | None, "float", None),
        (int | None, "int", None),
        (str | None, "str", None),
    ],
)
def test_an_optional_field_has_no_default_and_says_so(annotation, kind, default):
    spec = Param(None, label="X").describe("x", annotation).to_data()
    assert spec["type"] == kind and spec["optional"] is True
    assert "default" not in spec


def test_an_optional_field_may_have_a_default_and_bounds_still_apply():
    spec = Param(2.0, min=1).describe("x", float | None).to_data()
    assert spec["default"] == 2.0 and spec["optional"] is True
    with pytest.raises(DeclarationError, match="below min"):
        Param(0.5, min=1).describe("x", float | None).to_data()


def test_none_default_needs_an_optional_annotation():
    with pytest.raises(DeclarationError, match="needs an optional annotation"):
        Param(None).describe("x", float).to_data()
    with pytest.raises(
        DeclarationError, match="only a float, int or str can be optional"
    ):
        Param(None).describe("x", bool | None).to_data()


def test_an_optional_field_accepts_none_and_a_number_at_run_time():
    from nanoapp_sdk.values import fill_values

    spec = Param(None, min=0).describe("x", float | None)
    assert fill_values([spec], {"x": None}) == {"x": None}
    assert fill_values([spec], {"x": 3}) == {"x": 3.0}
    with pytest.raises(Exception, match="at least 0"):
        fill_values([spec], {"x": -1})
    assert fill_values([spec], {}) == {"x": None}
    # a field that is not optional still refuses None
    plain = Param(1.0).describe("y", float)
    with pytest.raises(Exception, match="must be a finite number"):
        fill_values([plain], {"y": None})


# -- device fields -----------------------------------------------------------------


@pytest.mark.parametrize(
    "factory, name, unit, en, it",
    [
        (
            device.channel_length,
            "channel_length",
            "m",
            "Channel length",
            "Lunghezza del canale",
        ),
        (
            device.channel_width,
            "channel_width",
            "m",
            "Channel width",
            "Larghezza del canale",
        ),
        (
            device.oxide_capacitance,
            "oxide_capacitance",
            "F/m2",
            "Oxide capacitance",
            "Capacità dell'ossido",
        ),
    ],
)
def test_device_fields_carry_unit_labels_and_remember(factory, name, unit, en, it):
    spec = factory().describe(name, float | None).to_data()
    assert spec["unit"] == unit and spec["optional"] is True
    assert spec["label"] == {"en": en, "it": it}
    assert spec["remember"] == "sample"
    assert spec["group"] == {"en": "Device", "it": "Dispositivo"}
    assert factory() is not factory()  # a fresh Param each time


def test_device_fields_work_in_an_analysis_under_their_own_names():
    @declare()
    def peak(
        run,
        runs=Runs(vg="V"),
        channel_length: float | None = device.channel_length(),
        channel_width: float | None = device.channel_width(),
        oxide_capacitance: float | None = device.oxide_capacitance(),
    ):
        pass

    names = [p.name for p in peak.__nanoapp__.spec.parameters]
    assert names == ["channel_length", "channel_width", "oxide_capacitance"]
    assert all(p.remember == "sample" for p in peak.__nanoapp__.spec.parameters)


def test_a_device_field_under_another_name_is_refused():
    with pytest.raises(DeclarationError, match="call this argument 'channel_length'"):

        @declare()
        def peak(
            run, runs=Runs(vg="V"), length: float | None = device.channel_length()
        ):
            pass

    with pytest.raises(
        DeclarationError, match="call this argument 'oxide_capacitance'"
    ):

        @declare()
        def other(
            run,
            runs=Runs(vg="V"),
            channel_width: float | None = device.oxide_capacitance(),
        ):
            pass


def test_the_device_group_can_still_be_given_a_group_object():
    assert Group("Device").text == "Device"


# -- Plot(directions=) -------------------------------------------------------------


def test_plot_directions_is_in_the_manifest_form_only_when_true():
    on = _plot_block(Plot("vg", "ids", directions=True))
    assert on == {"x": "vg", "y": "ids", "directions": True}
    assert _plot_block(Plot("vg", "ids", log_y=True)) == {
        "x": "vg",
        "y": "ids",
        "log_y": True,
    }
    assert Plot("vg", "ids").directions is False
    assert "directions" not in repr(Plot("vg", "ids"))
    assert repr(Plot("vg", "ids", directions=True)).endswith(", directions=True)")


def test_plot_directions_must_be_a_bool_and_keeps_a_pair_distinct():
    with pytest.raises(DeclarationError, match="directions must be True or False"):

        @experiment(
            name="E", columns={"a": "V", "b": "V"}, plots=[Plot("a", "b", directions=1)]
        )
        def bad(run):
            pass

    @experiment(
        name="E",
        columns={"a": "V", "b": "V"},
        plots=[("a", "b"), Plot("a", "b", directions=True)],
    )
    def good(run):
        pass

    assert len(good.__nanoapp__.spec.plots) == 2


# -- @experiment(analyses=) --------------------------------------------------------


def test_an_experiment_keeps_the_analyses_it_suggests():
    @experiment(name="E", columns={"a": "V"}, analyses=["threshold"])
    def exp(run):
        pass

    assert exp.__nanoapp__.spec.analyses == ("threshold",)

    @experiment(name="E", columns={"a": "V"})
    def plain(run):
        pass

    assert plain.__nanoapp__.spec.analyses == ()


@pytest.mark.parametrize(
    "value",
    [
        "a:b",
        ["Threshold voltage"],
        ["fet:a:b"],
        ["1a"],
        [1],
        [""],
        ["a:b", "a:b"],
        ["a", "a"],
        ["a:b:c:d"],
    ]
    + [["a:"], ["x::y"], 5],
)
def test_experiment_analyses_must_be_a_list_of_distinct_ids(value):
    with pytest.raises(DeclarationError, match="analyses"):
        experiment(name="E", columns={"a": "V"}, analyses=value)(lambda run: None)


# -- manifest ----------------------------------------------------------------------

PYPROJECT = """\
[project]
name = "demo"
version = "0.1.0"

[tool.nanoapp]
entries = ["demo_plugin:measure", "demo_plugin:threshold"]
"""

CODE = """\
from nanoapp_sdk import Param, Plot, Runs, analysis, device, experiment


@experiment(
    name="Gate sweep",
    columns={"vg": "V", "ids": "A"},
    plots=[("vg", "ids")],
    analyses=["threshold"],
)
def measure(run):
    run.emit(vg=0.0, ids=1e-9)


@analysis(
    name={"en": "Threshold voltage", "it": "Tensione di soglia"},
    columns={"run": "", "vth": "V"},
    plots=[Plot("run", "vth", directions=True)],
)
def threshold(
    run,
    runs=Runs(vg="V", ids="A", vds=("V", None), max=9),
    window: int = Param(5, min=3, label="Fit window"),
    channel_length: float | None = device.channel_length(),
):
    pass
"""


def make_plugin(folder, code=CODE):
    (folder / "demo_plugin.py").write_text(code)
    (folder / "pyproject.toml").write_text(PYPROJECT)


def test_sync_writes_an_analysis_block_and_check_passes(tmp_path):
    make_plugin(tmp_path)
    assert manifest.sync(tmp_path) is True
    assert manifest.check(tmp_path) == []
    declared = tomllib.loads((tmp_path / "pyproject.toml").read_text())["tool"][
        "nanoapp"
    ]["declared"]
    exp, ana = declared
    assert exp["kind"] == "experiment" and exp["analyses"] == ["threshold"]
    assert ana["kind"] == "analysis" and ana["format"] == FORMAT
    assert ana["name"] == {"en": "Threshold voltage", "it": "Tensione di soglia"}
    assert ana["runs"] == {
        "argument": "runs",
        "min": 1,
        "max": 9,
        "columns": {
            "vg": "V",
            "ids": "A",
            "vds": {"unit": "V", "optional": True},
        },
    }
    assert ana["columns"] == [
        {"name": "run", "unit": "", "label": "Run"},
        {"name": "vth", "unit": "V", "label": "Vth"},
    ]
    assert ana["plots"] == [{"x": "run", "y": "vth", "directions": True}]
    assert "roles" not in ana
    names = {p["name"]: p for p in ana["parameters"]}
    assert names["channel_length"]["remember"] == "sample"
    assert names["channel_length"]["optional"] is True
    assert "default" not in names["channel_length"]
    assert read_table(tmp_path)["declared"] == declared
    assert manifest.sync(tmp_path) is False  # nothing left to change


def test_the_unbounded_runs_leaves_max_out(tmp_path):
    make_plugin(tmp_path, CODE.replace(", max=9", ""))
    manifest.sync(tmp_path)
    ana = read_table(tmp_path)["declared"][1]
    assert "max" not in ana["runs"]


def test_check_fails_when_the_analysis_changes_without_a_sync(tmp_path):
    make_plugin(tmp_path)
    manifest.sync(tmp_path)
    (tmp_path / "demo_plugin.py").write_text(CODE.replace("min=3", "min=2"))
    problems = manifest.check(tmp_path)
    assert any("threshold: parameter 'window' differs" in p for p in problems)
    (tmp_path / "demo_plugin.py").write_text(CODE.replace('vds=("V", None)', 'vds="V"'))
    assert any("threshold: runs differs" in p for p in manifest.check(tmp_path))
    manifest.sync(tmp_path)
    assert manifest.check(tmp_path) == []


def test_check_fails_when_the_suggested_analyses_change(tmp_path):
    make_plugin(tmp_path)
    manifest.sync(tmp_path)
    (tmp_path / "demo_plugin.py").write_text(
        CODE.replace('analyses=["threshold"]', 'analyses=["other-plugin:other"]')
    )
    assert any("measure: analyses differs" in p for p in manifest.check(tmp_path))


def test_ids_of_another_plugin_and_of_this_one_are_accepted(tmp_path):
    for ids in ('["threshold", "fet:x"]', '["fet-analyses:threshold_voltage"]'):
        make_plugin(tmp_path, CODE.replace('["threshold"]', ids))
        assert manifest.sync(tmp_path) is True
        assert manifest.check(tmp_path) == []


def test_sync_and_check_refuse_a_name_this_plugin_does_not_declare(tmp_path):
    make_plugin(tmp_path, CODE.replace('["threshold"]', '["thresold"]'))
    with pytest.raises(ManifestError, match="'thresold'.*'threshold'"):
        manifest.sync(tmp_path)
    (problem,) = manifest.check(tmp_path)
    assert "measure" in problem and "did you mean 'threshold'" in problem


def test_this_plugins_own_name_in_front_is_a_second_form_and_refused(tmp_path):
    make_plugin(tmp_path, CODE.replace('["threshold"]', '["demo:threshold"]'))
    with pytest.raises(ManifestError, match="'threshold' alone"):
        manifest.sync(tmp_path)


@pytest.mark.parametrize("written", ["Demo", "DEMO"])
def test_a_near_miss_of_this_plugins_name_in_front_is_refused_too(tmp_path, written):
    make_plugin(tmp_path, CODE.replace('["threshold"]', f'["{written}:threshold"]'))
    with pytest.raises(ManifestError, match="'threshold' alone") as caught:
        manifest.sync(tmp_path)
    assert f"'{written}' is spelled 'demo'" in str(caught.value)


def test_an_underscore_for_a_hyphen_in_this_plugins_name_is_refused(tmp_path):
    make_plugin(tmp_path, CODE.replace('["threshold"]', '["gate_sweep:threshold"]'))
    (tmp_path / "pyproject.toml").write_text(
        PYPROJECT.replace('"demo"', '"gate-sweep"')
    )
    with pytest.raises(ManifestError, match="'threshold' alone"):
        manifest.sync(tmp_path)
    assert "'gate_sweep' is spelled 'gate-sweep'" in manifest.check(tmp_path)[0]
    # a different plugin whose name only looks alike is still another plugin
    make_plugin(tmp_path, CODE.replace('["threshold"]', '["gate-sweeps:x"]'))
    assert manifest.sync(tmp_path) is True


def test_two_analyses_with_the_same_function_name_are_refused(tmp_path):
    other = CODE.split("@experiment(")[0] + CODE[CODE.index("@analysis(") :]
    make_plugin(tmp_path)
    (tmp_path / "second.py").write_text(other)
    (tmp_path / "pyproject.toml").write_text(
        PYPROJECT.replace(
            '"demo_plugin:threshold"]', '"demo_plugin:threshold", "second:threshold"]'
        )
    )
    with pytest.raises(ManifestError, match="both called 'threshold'"):
        manifest.sync(tmp_path)
    assert "both called 'threshold'" in manifest.check(tmp_path)[0]


def test_a_manifest_reads_back_as_format_2(tmp_path):
    make_plugin(tmp_path)
    manifest.sync(tmp_path)
    assert {b["format"] for b in read_table(tmp_path)["declared"]} == {2}
