"""H2a: labels default to the readable name; the top-level names authors meet."""

import pytest

import nanoapp_sdk
from nanoapp_sdk import Column, Layout, Param, Runs, analysis, experiment, kinds
from nanoapp_sdk.declare.form import layout_parts


def _labels(function):
    return {p.name: p.label for p in function.__nanoapp__.spec.parameters}


def test_a_parameters_label_defaults_to_its_readable_name():
    @experiment(name="E", columns={"a": "V"})
    def exp(
        run,
        gate: kinds.SourceMeter,
        vg_start: float = Param(0, unit="V"),
        drain_v: float = Param(1, unit="V"),
        single: bool = Param(False),
        given: float = Param(1, label="Written"),
        both: float = Param(1, label={"en": "Both", "it": "Entrambi"}),
    ):
        pass

    assert _labels(exp) == {
        "vg_start": "Vg start",
        "drain_v": "Drain v",
        "single": "Single",
        "given": "Written",
        "both": {"en": "Both", "it": "Entrambi"},
    }


def test_an_analysis_parameters_label_defaults_too():
    @analysis(name="A", columns={"x": ""})
    def ana(run, runs=Runs(vg="V"), channel_length: float = Param(1e-6, unit="m")):
        pass

    assert _labels(ana) == {"channel_length": "Channel length"}


def test_a_columns_label_defaults_to_its_readable_name():
    @experiment(
        name="E",
        columns={
            "vg": "V",
            "drain_v": "V",
            "ids": Column("A", label={"en": "Current", "it": "Corrente"}),
            "ig": Column("A"),
        },
    )
    def exp(run):
        pass

    assert {c.name: c.label for c in exp.__nanoapp__.spec.columns} == {
        "vg": "Vg",
        "drain_v": "Drain v",
        "ids": {"en": "Current", "it": "Corrente"},
        "ig": "Ig",
    }


def test_an_analysis_columns_default_too_and_so_does_a_layout():
    @analysis(name="A", columns={"vth_fit": "V"})
    def ana(run, runs=Runs(vg="V")):
        pass

    assert {c.name: c.label for c in ana.__nanoapp__.spec.columns} == {
        "vth_fit": "Vth fit"
    }
    assert layout_parts(Layout({"gate_v": "V"}))[1] == {"gate_v": "Gate v"}
    assert Layout({"gate_v": "V"}).check().columns == {"gate_v": "V"}


def test_authors_import_column_and_input_run_from_the_top():
    from nanoapp_sdk import InputRun

    assert "InputRun" in nanoapp_sdk.__all__
    assert InputRun.__name__ == "InputRun"


def test_role_spec_and_layout_error_are_not_top_level_names():
    for name in ("RoleSpec", "LayoutError"):
        assert name not in nanoapp_sdk.__all__
        assert not hasattr(nanoapp_sdk, name)


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("vg_start", "Vg start"),
        ("x", "X"),
        ("R2", "R2"),
        ("dVth", "dVth"),
        ("gateV", "gateV"),
        ("d_Vth", "d Vth"),
        ("t__s", "T s"),
        ("_t_", "T"),
    ],
)
def test_readable_keeps_a_name_with_a_capital_and_collapses_underscores(name, text):
    from nanoapp_sdk._text import readable

    assert readable(name) == text
