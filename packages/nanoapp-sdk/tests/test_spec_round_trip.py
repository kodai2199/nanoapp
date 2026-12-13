"""One model: every spec class reads back equal from the data it wrote (`to_data`, `from_data`)."""

from nanoapp_sdk import (
    File,
    Group,
    Layout,
    Map,
    Param,
    Plot,
    Role,
    Roles,
    Runs,
    Settings,
    analysis,
    driver,
    experiment,
    kinds,
)
from nanoapp_sdk.spec import (
    AnalysisSpec,
    ChannelSpec,
    ColumnSpec,
    DriverSpec,
    ExperimentSpec,
    KindSpec,
    ParamSpec,
    RoleSpec,
    RunsSpec,
    When,
    spec_from_data,
)


class DC(kinds.Kind):
    label = {"en": "DC source", "it": "Sorgente DC"}
    methods = ("set_level", "level")
    setting = ("level", "V", "set_level")
    level = "level"
    bound = "max_level"
    limits = ("max_level",)
    limit_units = {"max_level": "V"}
    at_end = ("zero", "keep")


class Volt(kinds.Kind):
    methods = ("read",)
    readings = (("voltage", "V", "read"),)


class Source(Settings):
    use: str = Param("fixed", choices=("fixed", "inner"))
    value: float = Param(0.0, unit="V", when=("use", "fixed"))


@experiment(name="Everything", columns={"x": "V", "y": "A", "z": ""}, in_name=("tau",))
def everything(
    run,
    meter: Volt | None = Role(label="Meter", help="Optional."),
    sources: list[DC] = Roles(min=1, max=6, each=Source, at_end=("keep", "zero")),
    tau: float = Param(0.1, unit="s", group=Group("Timing", folded=True)),
    steps: int | None = Param(None, min=1, max=9),
    mode: str = Param(
        "up", choices=["up", "down"], choice_labels={"up": {"en": "Up", "it": "Su"}}
    ),
    on: bool = Param(False, label={"en": "On", "it": "Acceso"}, remember="sample"),
    extra: float = Param(1.0, when=("mode", ["up"])),
    table: File = Param(suffixes=(".csv", ".txt"), max_kb=64),
):
    pass


@experiment(
    name="Plots",
    columns={"x": "V", "y": "A", "z": "", "g": "V"},
    plots=[
        ("x", "y"),
        Plot("x", ["y", "z"]),
        Plot("x", "y", by="g", log_y=True),
        Map("x", "g", "y", scale="symmetric", xs=[0, 1], ys=[0.5, 1.5]),
    ],
)
def plots(run):
    pass


@experiment(name="Laid out", layout=lambda form: Layout({"x": "V"}))
def laid_out(run):
    pass


@driver(name="Two kinds", channels={"ref": (Volt, DC), "aux1": DC}, simulated=True)
class Two(DC, Volt):
    def connect(self, address): ...
    def set_level(self, channel, value): ...
    def level(self, channel): ...
    def read(self, channel): ...


@analysis(name="Peak", columns={"peak": "A"}, plots=[("peak", "peak")])
def peak(run, runs=Runs(vg="V", id=("A", None)), cut: float = Param(1.0)):
    pass


def _again(spec):
    """The spec read back from its own data, through the generic reader."""
    return spec_from_data(spec.to_data())


def test_an_experiment_reads_back_equal_with_its_roles_columns_and_parameters():
    spec = everything.__nanoapp__.spec
    assert isinstance(spec, ExperimentSpec)
    assert ExperimentSpec.from_data(spec.to_data()) == spec
    assert all(isinstance(role, RoleSpec) for role in spec.roles)
    assert all(isinstance(column, ColumnSpec) for column in spec.columns)


def test_plots_and_a_layout_read_back_equal():
    for declared in (plots, laid_out):
        spec = declared.__nanoapp__.spec
        assert _again(spec) == spec


def test_a_driver_reads_back_equal_with_its_kinds_and_channels():
    spec = Two.__nanoapp__.spec
    assert isinstance(spec, DriverSpec)
    assert DriverSpec.from_data(spec.to_data()) == spec
    assert all(isinstance(kind, KindSpec) for kind in spec.kinds)
    assert all(isinstance(channel, ChannelSpec) for channel in spec.channels)


def test_an_analysis_reads_back_equal_with_its_runs():
    spec = peak.__nanoapp__.spec
    assert isinstance(spec, AnalysisSpec)
    assert AnalysisSpec.from_data(spec.to_data()) == spec
    assert isinstance(spec.runs, RunsSpec)
    assert RunsSpec.from_data(spec.runs.to_data()) == spec.runs


def test_a_kind_reads_back_equal():
    for kind in (DC, Volt, kinds.Raw, kinds.SourceMeter):
        spec = kind.spec()
        assert KindSpec.from_data(spec.to_data()) == spec


def test_a_role_and_a_column_read_back_equal():
    for role in everything.__nanoapp__.spec.roles:
        assert RoleSpec.from_data(role.to_data()) == role
    for column in everything.__nanoapp__.spec.columns:
        assert ColumnSpec.from_data(column.to_data()) == column


def test_every_kind_of_parameter_reads_back_equal():
    specs = everything.__nanoapp__.spec.parameters
    assert {spec.type for spec in specs} == {"float", "int", "bool", "str", "file"}
    for spec in specs:
        assert ParamSpec.from_data(spec.to_data()) == spec
    extra = next(spec for spec in specs if spec.name == "extra")
    assert extra.when == When("mode", ("up",))
